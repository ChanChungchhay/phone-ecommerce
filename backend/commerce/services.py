import calendar
import hashlib
import json
from collections import Counter
from datetime import timedelta
from decimal import ROUND_DOWN, Decimal
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from operations.models import CashEntry
from operations.services import enqueue_order_event, record_cash

from .access import allowed
from .models import (
    AuditEvent, DeviceUnit, Order, OrderLine, PaymentAttempt,
    PaymentEvent, RefundRecord, ReturnRecord, Variant, WarrantyRecord,
)
from .stock import Conflict, apply_movement, lock_balances, sale_cost

__all__ = ["Conflict"]  # Conflict lives in commerce.stock; re-exported for existing imports.


ZERO = Decimal("0.00")
CENT = Decimal("0.01")
PAID_STATES = {"PAID", "PARTIALLY_REFUNDED"}
UNCERTAIN_ATTEMPT_STATES = {"PENDING", "REVIEW"}


def mock_payments_enabled():
    return settings.DEBUG and getattr(settings, "ENABLE_MOCK_PAYMENTS", False)


def _audit(actor, action, order, details=None):
    AuditEvent.objects.create(
        actor=actor, action=action, target=order.number, details=details or {},
    )


def _notice(order, event=None):
    enqueue_order_event(order, event or order.status)


def _save_order(order, *fields):
    order.save(update_fields=[*fields, "updated_at"])


def _request_hash(data):
    payload = {field: value for field, value in data.items() if field != "idempotency_key"}
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _locked_order(order_id):
    return Order.objects.select_for_update().get(pk=order_id)


def _locked_balances(variant_ids):
    return lock_balances(variant_ids)


def _move(balance, *, on_hand_change=0, reserved_change=0, quarantined_change=0, kind, count, order, actor, reason, cost_in=None):
    apply_movement(
        balance, on_hand=on_hand_change, reserved=reserved_change, quarantined=quarantined_change,
        kind=kind, quantity=count, reference=order.number, reason=reason, actor=actor, cost_in=cost_in,
    )


def _reserve_line(line, item, balance, explicit_units, actor):
    if balance.on_hand - balance.reserved < line.quantity:
        raise Conflict(f"Only {balance.on_hand - balance.reserved} units of {line.sku} are available.")
    requested_unit = item.get("unit_id")
    if requested_unit and not line.variant.track_serial:
        raise ValidationError({"items": f"{line.sku} is tracked by quantity."})
    if line.variant.track_serial:
        units = DeviceUnit.objects.select_for_update().filter(
            variant_id=line.variant_id, location_id=balance.location_id, status="AVAILABLE",
        )
        if requested_unit:
            units = units.filter(pk=requested_unit)
        else:
            units = units.exclude(pk__in=explicit_units)
        unit_ids = list(units.order_by("pk").values_list("pk", flat=True)[:line.quantity])
        if len(unit_ids) != line.quantity:
            raise Conflict(f"The requested device allocation for {line.sku} is unavailable.")
        updated = DeviceUnit.objects.filter(pk__in=unit_ids, status="AVAILABLE").update(
            status="RESERVED", reserved_line=line,
        )
        if updated != line.quantity:
            raise Conflict("A device was allocated while this order was being updated.")
        line.unit_cost = sale_cost(line.variant, units=DeviceUnit.objects.filter(pk__in=unit_ids))
        line.save(update_fields=["unit_cost"])
    _move(
        balance, reserved_change=line.quantity, kind="RESERVE", count=line.quantity,
        order=line.order, actor=actor, reason="Order accepted",
    )


def _pos_discount(actor, data, subtotal):
    discount = data.get("discount", ZERO)
    if discount == ZERO:
        return ZERO
    if not allowed(actor, "discount_pos"):
        raise PermissionDenied("This account is not authorized to discount POS sales.")
    if not data.get("discount_reason"):
        raise ValidationError({"discount_reason": "Record the reason for this discount."})
    rate = Decimal(str(getattr(settings, "SMCS_POS_DISCOUNT_RATE", "0.10")))
    cap = min(subtotal, (subtotal * rate).quantize(CENT, rounding=ROUND_DOWN))
    if not ZERO < discount <= cap:
        raise ValidationError({"discount": f"The discount must be within the approved limit of {cap}."})
    return discount


def _variants_and_price(items, channel, fulfillment, actor, data):
    variants = Variant.objects.select_related("product").filter(
        pk__in={item["variant_id"] for item in items}, active=True, product__archived_at__isnull=True,
    )
    if channel == "ONLINE":
        variants = variants.filter(product__published=True)
    by_id = {variant.pk: variant for variant in variants}
    if any(item["variant_id"] not in by_id for item in items):
        raise Conflict("At least one item is unavailable.")
    currencies = {variant.currency for variant in by_id.values()}
    if len(currencies) != 1:
        raise ValidationError({"items": "Use a single currency for each sale."})
    currency = currencies.pop()
    subtotal = sum((by_id[item["variant_id"]].price * item["quantity"] for item in items), ZERO)
    discount = _pos_discount(actor, data, subtotal) if channel == "POS" else ZERO
    shipping = ZERO
    if fulfillment == "DELIVERY":
        shipping = Decimal(str(getattr(settings, "SMCS_DELIVERY_FEES", {}).get(currency, "0.00")))
    total = subtotal + shipping - discount
    if data["expected_total"] != total:
        raise Conflict({
            "detail": "The order total changed. Confirm the current total and retry.",
            "total": str(total), "subtotal": str(subtotal), "shipping": str(shipping),
            "currency": currency, "discount": str(discount),
        })
    return by_id, currency, subtotal, shipping, discount, total


def _discount_share(discount, part, total):
    if not discount or not total:
        return ZERO
    return (discount * part / total).quantize(CENT, rounding=ROUND_DOWN)


def _payment_attempt(order, *, method, provider, status="PENDING", reason=""):
    return PaymentAttempt.objects.create(
        order=order, method=method, status=status, currency=order.currency, amount=order.total,
        provider=provider, provider_reference=f"{provider}-{uuid4().hex}", reason=reason,
        verified_at=timezone.now() if status == "PAID" else None,
    )


def _payment_event(attempt, reference, kind, amount, currency, payload):
    return PaymentEvent.objects.create(
        attempt=attempt, reference=reference, kind=kind, amount=amount, currency=currency,
        payload=payload,
    )


def _cash_payment(order, actor, cash_received, *, method):
    if cash_received < order.total:
        raise ValidationError({"cash_received": "Cash tender is below the amount due."})
    record_cash(actor, order.pk, order.total, order.currency)
    attempt = _payment_attempt(order, method=method, provider="cash", status="PAID")
    _payment_event(attempt, f"cash-{order.number}", "COLLECTION", order.total, order.currency, {
        "cash_received": str(cash_received), "change": str(cash_received - order.total),
    })
    order.payment_status = "PAID"


def _warranty(line, unit, start):
    months = unit.warranty_months if unit.warranty_months is not None else line.warranty_months
    if not months:
        return
    year, month_index = divmod(start.year * 12 + start.month - 1 + months, 12)
    month = month_index + 1
    end = start.replace(year=year, month=month, day=min(start.day, calendar.monthrange(year, month)[1]))
    WarrantyRecord.objects.create(
        unit=unit, line=line, starts_at=start, ends_at=end,
        terms=unit.warranty_terms or line.variant.warranty_terms,
    )


def _complete(order, actor):
    if order.payment_status not in PAID_STATES:
        raise Conflict("Record verified payment before handover.")
    lines = list(OrderLine.objects.filter(order=order).select_related("variant").order_by("variant_id", "pk"))
    balances = _locked_balances(line.variant_id for line in lines)
    fulfilled_at = timezone.now()
    for line in lines:
        units = ()
        if line.variant.track_serial:
            units = list(DeviceUnit.objects.select_for_update().filter(reserved_line=line, status="RESERVED").order_by("pk"))
            if len(units) != line.quantity:
                raise Conflict(f"The reserved device allocation for {line.sku} is incomplete.")
            for unit in units:
                unit.status = "SOLD"
                unit.sold_line = line
                unit.reserved_line = None
                unit.save(update_fields=["status", "sold_line", "reserved_line"])
                _warranty(line, unit, timezone.localdate(fulfilled_at))
        # D-18: the cost of goods sold is fixed when the sale is recognized.
        line.unit_cost = sale_cost(line.variant, balances[line.variant_id], units)
        line.save(update_fields=["unit_cost"])
        _move(
            balances[line.variant_id], on_hand_change=-line.quantity, reserved_change=-line.quantity,
            kind="SALE", count=line.quantity, order=order, actor=actor, reason="Order fulfilled",
        )
    order.status = "COMPLETED"
    order.fulfillment_status = "FULFILLED"
    order.fulfilled_at = fulfilled_at
    _save_order(order, "status", "payment_status", "fulfillment_status", "fulfilled_at")
    _audit(actor, "order.fulfill", order)
    _notice(order)


@transaction.atomic
def checkout(*, actor, data, channel):
    fingerprint = _request_hash(data)
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    existing = Order.objects.filter(actor=actor, channel=channel, idempotency_key=data["idempotency_key"]).first()
    if existing is not None:
        if existing.request_hash != fingerprint:
            raise Conflict("This idempotency key belongs to a different checkout request.")
        return existing, False

    items = data["items"]
    explicit_units = [item["unit_id"] for item in items if item.get("unit_id")]
    if len(explicit_units) != len(set(explicit_units)):
        raise ValidationError({"items": "A serialized device may occur only once in a sale."})
    fulfillment = data["fulfillment"]
    payment_method = data["payment_method"]
    if payment_method == "KHQR_MOCK" and not mock_payments_enabled():
        raise ValidationError({"payment_method": "Simulated payment is disabled."})
    balances = _locked_balances(item["variant_id"] for item in items)
    variants, currency, subtotal, shipping, discount, total = _variants_and_price(items, channel, fulfillment, actor, data)
    if max(subtotal, total) > Decimal("999999999999.99"):
        raise ValidationError({"items": "The total exceeds the maximum order amount."})
    quantities = Counter()
    for item in items:
        quantities[item["variant_id"]] += item["quantity"]
    for variant_id, quantity in quantities.items():
        balance = balances.get(variant_id)
        available = balance.on_hand - balance.reserved if balance else 0
        if quantity > available:
            raise Conflict(f"Only {available} units of {variants[variant_id].sku} are available.")

    now = timezone.now()
    hold = timedelta(hours=getattr(settings, "SMCS_ORDER_HOLD_HOURS", 48))
    status = "CONFIRMED"
    payment_status = "UNPAID"
    if payment_method == "KHQR_MOCK":
        hold = timedelta(minutes=getattr(settings, "SMCS_KHQR_HOLD_MINUTES", 15))
        status, payment_status = "PENDING", "PENDING"
    order = Order.objects.create(
        channel=channel, customer=actor if channel == "ONLINE" else None, actor=actor,
        status=status, payment_status=payment_status, fulfillment_status="UNFULFILLED",
        fulfillment_method=fulfillment, payment_method=payment_method, currency=currency,
        subtotal=subtotal, discount=discount, shipping=shipping, total=total,
        number=f"SMCS-{uuid4().hex[:16].upper()}",
        pickup_code=uuid4().hex[:10].upper() if fulfillment == "PICKUP" else "",
        contact={field: data.get(field, "") for field in ("name", "phone", "address")},
        expires_at=now + hold, idempotency_key=data["idempotency_key"], request_hash=fingerprint,
    )
    line_total = allocated_discount = ZERO
    for item in sorted(items, key=lambda item: item["variant_id"]):
        variant = variants[item["variant_id"]]
        line_total += variant.price * item["quantity"]
        cumulative_discount = _discount_share(discount, line_total, subtotal)
        line = OrderLine.objects.create(
            order=order, variant=variant, name=f"{variant.product.title} · {variant.name}"[:240],
            sku=variant.sku, quantity=item["quantity"], unit_price=variant.price,
            unit_cost=sale_cost(variant, balances[variant.pk]),
            discount=cumulative_discount - allocated_discount, warranty_months=variant.warranty_months,
        )
        allocated_discount = cumulative_discount
        _reserve_line(line, item, balances[variant.pk], explicit_units, actor)
    _audit(actor, "order.create", order, {"channel": channel})
    if discount:
        _audit(actor, "order.discount", order, {"amount": str(discount), "reason": data["discount_reason"]})
    if payment_method == "CASH":
        _cash_payment(order, actor, data["cash_received"], method="CASH")
        _complete(order, actor)
    elif payment_method == "KHQR_MOCK":
        _payment_attempt(order, method=payment_method, provider="mock")
        _notice(order)
    else:
        _notice(order)
    return order, True


def _release(order, actor, reason):
    lines = list(OrderLine.objects.filter(order=order).select_related("variant").order_by("variant_id", "pk"))
    balances = _locked_balances(line.variant_id for line in lines)
    for line in lines:
        if line.variant.track_serial:
            units_released = DeviceUnit.objects.filter(reserved_line=line, status="RESERVED").update(
                status="AVAILABLE", reserved_line=None,
            )
            if units_released != line.quantity:
                raise Conflict(f"The reserved device allocation for {line.sku} is incomplete.")
        _move(
            balances[line.variant_id], reserved_change=-line.quantity, kind="RELEASE", count=line.quantity,
            order=order, actor=actor, reason=reason,
        )


def _cancel(order, actor, reason):
    if order.status == "CANCELLED":
        return
    if order.status in {"COMPLETED", "SHIPPED", "RETURNED"}:
        raise Conflict("Use the returns workflow for an order that has shipped or been handed over.")
    if order.payment_status in PAID_STATES:
        raise Conflict("Complete the approved refund before cancelling this paid order.")
    if PaymentAttempt.objects.filter(order=order, status__in=UNCERTAIN_ATTEMPT_STATES).exists():
        raise Conflict("Resolve the outstanding payment attempt before releasing stock.")
    _release(order, actor, reason)
    order.status = "CANCELLED"
    order.fulfillment_status = "CANCELLED"
    _save_order(order, "status", "fulfillment_status", "payment_status")
    _audit(actor, "order.cancel", order, {"reason": reason})
    _notice(order)


def _advance(order, actor, target):
    if order.channel == "POS":
        raise Conflict("Complete a paid POS order through in-store handover.")
    if order.status == target:
        return
    if order.status == "CONFIRMED":
        status = "PROCESSING"
    elif order.status == "PROCESSING" and order.fulfillment_method == "DELIVERY":
        status = "SHIPPED"
    elif order.status == "PROCESSING" and order.fulfillment_method == "PICKUP":
        status = "READY_FOR_PICKUP"
    else:
        raise Conflict("The order cannot advance from its current state.")
    if target != status:
        raise Conflict(f"The order must advance to {status} first.")
    if status == "SHIPPED":
        # A dispatched reservation is no longer expected in a physical count.
        _locked_balances(order.lines.filter(variant__track_serial=True).values_list("variant_id", flat=True))
    order.status = status
    order.fulfillment_status = status
    _save_order(order, "status", "fulfillment_status")
    _audit(actor, "order.advance", order, {"status": status})
    _notice(order)


def _verify_handover(order, data):
    if order.fulfillment_method == "PICKUP":
        if order.status != "READY_FOR_PICKUP":
            raise Conflict("The order must be ready before collection.")
        if order.pickup_code != data.get("pickup_code", "").upper():
            raise ValidationError({"pickup_code": "Enter the authorized pickup reference."})
    elif order.fulfillment_method == "DELIVERY":
        if order.status != "SHIPPED":
            raise Conflict("The order must be shipped before handover.")
        if ReturnRecord.objects.filter(order=order, status="ACCEPTED").exists():
            raise Conflict("Account for the remaining returned shipment before closing this order.")
    elif order.fulfillment_method == "IN_STORE" and order.status != "CONFIRMED":
        raise Conflict("The POS order is awaiting payment verification.")


def _collect(order, actor, data):
    if order.payment_method not in {"PICKUP", "COD"}:
        raise Conflict("This order does not accept collection payments.")
    if order.payment_status in PAID_STATES:
        return
    if order.payment_status != "UNPAID":
        raise Conflict("This order cannot accept a collection payment.")
    _verify_handover(order, data)
    if order.payment_method == "PICKUP":
        if "cash_received" not in data:
            raise ValidationError({"cash_received": "Enter the amount tendered."})
        _cash_payment(order, actor, data["cash_received"], method="PICKUP")
    else:
        if not data.get("evidence"):
            raise ValidationError({"evidence": "Enter a documented COD collection reference."})
        attempt = _payment_attempt(order, method="COD", provider="courier", status="PAID")
        _payment_event(attempt, f"cod-{order.number}", "COLLECTION", order.total, order.currency, {
            "evidence": data["evidence"],
        })
        order.payment_status = "PAID"
    _save_order(order, "payment_status")
    _audit(actor, "payment.collect", order, {"method": order.payment_method})
    _notice(order, "PAYMENT_PAID")


def _return(order, actor, data):
    existing = ReturnRecord.objects.filter(order=order, reference=data["reference"]).first()
    if existing:
        if (existing.line_id, existing.quantity, existing.unit_id, existing.disposition, existing.reason) != (
            data["line_id"], data["quantity"], data.get("unit_id"), data["disposition"], data["reason"],
        ):
            raise Conflict("This reference belongs to a different return request.")
        return
    if order.status not in {"COMPLETED", "SHIPPED"}:
        raise Conflict("Returns require a completed sale or a shipped order.")
    try:
        line = OrderLine.objects.select_related("variant").get(pk=data["line_id"], order=order)
    except OrderLine.DoesNotExist:
        raise ValidationError({"line_id": "Select a line from this order."})
    quantity = data["quantity"]
    accepted = data["disposition"] != "REJECTED"
    restock = data["disposition"] == "RESTOCK"
    shipped_return = order.status == "SHIPPED"
    returned = ReturnRecord.objects.filter(line=line, status="ACCEPTED")
    already_accepted = returned.aggregate(total=Sum("quantity"))["total"] or 0
    if accepted and already_accepted + quantity > line.quantity:
        raise Conflict("The return exceeds the sold quantity still eligible for return.")
    balance = _locked_balances([line.variant_id])[line.variant_id] if accepted else None
    unit = None
    if line.variant.track_serial:
        source = {"reserved_line": line} if shipped_return else {"sold_line": line}
        unit = DeviceUnit.objects.select_for_update().filter(pk=data.get("unit_id"), **source).first()
        if quantity != 1 or unit is None:
            raise ValidationError({"unit_id": "Select a matching allocated device and quantity one."})
        expected_status = "RESERVED" if shipped_return else "SOLD"
        if accepted and (unit.status != expected_status or returned.filter(unit=unit).exists()):
            raise Conflict("This device has already been returned.")
        if accepted:
            unit.status = "AVAILABLE" if restock else "QUARANTINED"
            if restock:
                unit.sold_line = None
            unit.reserved_line = None
            unit.save(update_fields=["status", "sold_line", "reserved_line"])
    elif data.get("unit_id"):
        raise ValidationError({"unit_id": "This line is tracked by quantity."})
    record = ReturnRecord.objects.create(
        order=order, line=line, status="ACCEPTED" if accepted else "REJECTED", quantity=quantity,
        reason=data["reason"], disposition=data["disposition"], actor=actor, unit=unit,
        reference=data["reference"],
    )
    if accepted:
        on_hand_change = quantity if restock else 0
        if shipped_return:
            on_hand_change = 0 if restock else -quantity
        quantity_tracked = not line.variant.track_serial
        _move(
            balance, on_hand_change=on_hand_change, reserved_change=-quantity if shipped_return else 0,
            # Quantity-tracked custody is a counter; a serialized device carries its own status.
            quarantined_change=quantity if quantity_tracked and not restock else 0,
            kind="RETURN" if restock else "RETURN_QUARANTINE", count=quantity,
            order=order, actor=actor, reason=data["reason"],
            # A restocked item re-enters the moving average at the cost it was sold at (D-18).
            cost_in=line.unit_cost if quantity_tracked and restock and not shipped_return else None,
        )
        if shipped_return:
            expected_count = OrderLine.objects.filter(order=order).aggregate(total=Sum("quantity"))["total"]
            returned_count = ReturnRecord.objects.filter(order=order, status="ACCEPTED").aggregate(total=Sum("quantity"))["total"]
            if returned_count == expected_count:
                order.status = "RETURNED"
                order.fulfillment_status = "RETURNED"
                _save_order(order, "status", "fulfillment_status")
                _notice(order)
    _audit(actor, "order.return", order, {
        "return_id": record.pk, "disposition": record.disposition, "order_status": order.status,
    })


def _refund(order, actor, data):
    existing = RefundRecord.objects.filter(order=order, reference=data["reference"]).first()
    if existing:
        if existing.amount != data["amount"] or existing.return_record_id != data.get("return_id"):
            raise Conflict("This reference belongs to a different refund request.")
        return
    if order.payment_status not in PAID_STATES:
        raise Conflict("Refunds require a verified payment with a remaining balance.")
    returned = None
    delivered_or_returned = order.status in {"COMPLETED", "RETURNED"}
    if delivered_or_returned:
        returned = ReturnRecord.objects.filter(pk=data.get("return_id"), order=order, status="ACCEPTED").first()
        if returned is None:
            raise ValidationError({"return_id": "Select an accepted return from this order."})
        refunded_for_return = RefundRecord.objects.filter(return_record=returned, status="COMPLETED").aggregate(
            total=Sum("amount"),
        )["total"] or ZERO
        prior_qty = ReturnRecord.objects.filter(line=returned.line, status="ACCEPTED", pk__lt=returned.pk).aggregate(
            total=Sum("quantity"),
        )["total"] or 0
        line = returned.line
        refund_discount = _discount_share(line.discount, prior_qty + returned.quantity, line.quantity) - _discount_share(
            line.discount, prior_qty, line.quantity,
        )
        max_return_refund = line.unit_price * returned.quantity - refund_discount
        if refunded_for_return + data["amount"] > max_return_refund:
            raise Conflict("The refund exceeds the eligible returned merchandise amount.")
    elif order.status in {"SHIPPED", "CANCELLED"}:
        raise Conflict("This order is ineligible for this refund workflow.")
    elif data.get("return_id"):
        raise ValidationError({"return_id": "A pre-fulfillment refund cannot reference a return."})
    attempt = PaymentAttempt.objects.filter(order=order, status="PAID").order_by("verified_at", "pk").first()
    if attempt is None:
        raise Conflict("The verified payment receipt is missing.")
    already_refunded = RefundRecord.objects.filter(attempt=attempt, status="COMPLETED").aggregate(
        total=Sum("amount"),
    )["total"] or ZERO
    cumulative = already_refunded + data["amount"]
    if cumulative > attempt.amount:
        raise Conflict("The refund exceeds the remaining received amount.")
    if not delivered_or_returned and cumulative != attempt.amount:
        raise Conflict("Use a full refund to resolve a pre-fulfillment cancellation.")
    if attempt.provider == "cash":
        record_cash(
            actor, order.pk, data["amount"], order.currency, kind=CashEntry.Kind.REFUND,
            reference=data["reference"],
        )
    elif not data.get("evidence"):
        raise ValidationError({"evidence": "Enter the approved provider or manual refund evidence reference."})
    refund = RefundRecord.objects.create(
        order=order, attempt=attempt, return_record=returned, amount=data["amount"], currency=order.currency,
        status="COMPLETED", reference=data["reference"], actor=actor,
    )
    order.payment_status = "REFUNDED" if cumulative == attempt.amount else "PARTIALLY_REFUNDED"
    _save_order(order, "payment_status")
    _audit(actor, "payment.refund", order, {"refund_id": refund.pk, "evidence": data.get("evidence", "")})
    _notice(order, f"PAYMENT_{order.payment_status}")


@transaction.atomic
def order_action(*, order_id, actor, action, data):
    order = _locked_order(order_id)
    if action == "advance":
        _advance(order, actor, data["target_status"])
    elif action == "fulfill" and order.status != "COMPLETED":
        _verify_handover(order, data)
        _complete(order, actor)
    elif action == "collect":
        _collect(order, actor, data)
    elif action == "cancel":
        _cancel(order, actor, data.get("reason") or "Order cancelled")
    elif action == "return":
        _return(order, actor, data)
    elif action == "refund":
        _refund(order, actor, data)
    return order


@transaction.atomic
def record_mock_payment(*, order_id, actor, data):
    if not mock_payments_enabled():
        raise ValidationError({"detail": "Simulated payment is disabled."})
    order = _locked_order(order_id)
    attempt_query = PaymentAttempt.objects.select_for_update().filter(order=order, provider="mock")
    if data.get("attempt_id"):
        attempt_query = attempt_query.filter(pk=data["attempt_id"])
    attempt = attempt_query.order_by("-pk").first()
    if attempt is None:
        raise ValidationError({"order_id": "No simulated payment attempt exists for this order."})
    amount = data.get("amount", attempt.amount)
    currency = data.get("currency", attempt.currency)
    result = data["outcome"]
    provider_reference = data.get("provider_reference", attempt.provider_reference)
    merchant = data.get("merchant", "SMCS-MOCK")
    fingerprint = _request_hash({
        "outcome": result, "amount": amount, "currency": currency,
        "provider_reference": provider_reference, "merchant": merchant,
    })
    reference = data.get("event_reference") or f"mock-{attempt.pk}-{fingerprint}"
    previous = PaymentEvent.objects.filter(attempt=attempt, reference=reference).first()
    if previous:
        if previous.payload.get("fingerprint") not in {None, fingerprint}:
            raise Conflict("This event reference belongs to a different payment result.")
        return order
    same_receipt = (
        amount == attempt.amount and currency == attempt.currency
        and provider_reference == attempt.provider_reference and merchant == "SMCS-MOCK"
    )
    if not same_receipt:
        kind = "MISMATCH"
        if attempt.status not in {"PAID", "REFUNDED"}:
            attempt.status = "REVIEW"
            attempt.reason = "Receipt reference, merchant, currency or amount does not match."
            attempt.save(update_fields=["status", "reason"])
    elif attempt.status in {"PAID", "REFUNDED"}:
        kind = "DUPLICATE"
    elif result == "SUCCESS" and (
        order.status == "CANCELLED" or timezone.now() >= order.expires_at
        or order.payment_status in PAID_STATES or attempt.status in {"FAILED", "EXPIRED"}
    ):
        kind = "LATE"
        attempt.status = "REVIEW"
        attempt.reason = "Receipt cannot be applied automatically. Reconcile before releasing the reservation."
        attempt.save(update_fields=["status", "reason"])
    elif result == "SUCCESS":
        kind = "SUCCESS"
        attempt.status = "PAID"
        attempt.verified_at = timezone.now()
        attempt.reason = ""
        attempt.save(update_fields=["status", "verified_at", "reason"])
        order.payment_status = "PAID"
        order.status = "CONFIRMED"
        _save_order(order, "status", "payment_status")
        _notice(order, "PAYMENT_PAID")
    elif result == "TIMEOUT":
        kind = "TIMEOUT"
        if attempt.status in UNCERTAIN_ATTEMPT_STATES:
            attempt.status = "REVIEW"
            attempt.reason = "Payment outcome is uncertain."
            attempt.save(update_fields=["status", "reason"])
    else:
        kind = result
        captured_late = PaymentEvent.objects.filter(attempt=attempt, kind="LATE").exists()
        if attempt.status in UNCERTAIN_ATTEMPT_STATES and not captured_late:
            attempt.status = result
            attempt.reason = "Simulated provider returned a final unpaid status."
            attempt.save(update_fields=["status", "reason"])
            if order.status != "CANCELLED":
                order.payment_status = result
                _save_order(order, "payment_status")
                if result != "EXPIRED" or timezone.now() < order.expires_at:
                    _notice(order, f"PAYMENT_{result}")
    _payment_event(attempt, reference, kind, amount, currency, {"simulated": True, "fingerprint": fingerprint})
    if attempt.status == "REVIEW" and kind in {"LATE", "MISMATCH", "TIMEOUT"}:
        _notice(order, "PAYMENT_REVIEW")
    if order.payment_status == "EXPIRED" and order.status != "CANCELLED" and timezone.now() >= order.expires_at:
        _cancel(order, actor, "Payment attempt expired with a verified unpaid result")
    _audit(actor, "payment.mock", order, {
        "attempt_id": attempt.pk, "result": kind, "attempt_status": attempt.status,
    })
    return order


@transaction.atomic
def retry_mock_payment(*, order_id, actor):
    if not mock_payments_enabled():
        raise ValidationError({"detail": "Simulated payment is disabled."})
    order = _locked_order(order_id)
    if order.payment_method != "KHQR_MOCK" or order.status != "PENDING":
        raise Conflict("This order cannot start another simulated payment attempt.")
    if timezone.now() >= order.expires_at:
        raise Conflict("The reservation expired. Ask staff to reconcile the order.")
    current = PaymentAttempt.objects.filter(order=order, status__in=UNCERTAIN_ATTEMPT_STATES).order_by("-pk").first()
    if current is not None:
        return order
    if order.payment_status not in {"FAILED", "EXPIRED"}:
        raise Conflict("The previous payment attempt must finish before retrying.")
    _payment_attempt(order, method="KHQR_MOCK", provider="mock")
    order.payment_status = "PENDING"
    _save_order(order, "payment_status")
    _audit(actor, "payment.retry", order)
    return order


@transaction.atomic
def resolve_mock_payment(*, order_id, actor, data):
    if not mock_payments_enabled():
        raise ValidationError({"detail": "Simulated payment is disabled."})
    order = _locked_order(order_id)
    attempt = PaymentAttempt.objects.filter(pk=data["attempt_id"], order=order, provider="mock").first()
    if attempt is None:
        raise ValidationError({"attempt_id": "Select a simulated payment attempt from this order."})
    reference = f"resolution-{hashlib.sha256(data['reference'].encode()).hexdigest()}"
    event = PaymentEvent.objects.filter(attempt=attempt, reference=reference).first()
    if event:
        if event.payload.get("resolution") != data["resolution"] or event.payload.get("evidence") != data["evidence"]:
            raise Conflict("This reference belongs to a different payment resolution.")
        return order
    if attempt.status != "REVIEW":
        raise Conflict("This attempt has no unresolved payment exception.")
    late_receipt = PaymentEvent.objects.filter(attempt=attempt, kind="LATE").order_by("pk").first()
    refund_required = late_receipt is not None
    if refund_required != (data["resolution"] == "REFUNDED"):
        if refund_required:
            raise Conflict("The verified late receipt requires a documented refund.")
        raise Conflict("An unpaid exception has no verified receipt to refund.")
    order_attempts = PaymentAttempt.objects.filter(order=order).exclude(pk=attempt.pk)
    if refund_required:
        RefundRecord.objects.create(
            order=order, attempt=attempt, amount=attempt.amount, currency=attempt.currency,
            status="COMPLETED", reference=reference, actor=actor,
        )
        attempt.status = "REFUNDED"
        attempt.verified_at = late_receipt.created_at
    else:
        attempt.status = "FAILED"
    attempt.reason = "Resolved by authorized payment review."
    attempt.save(update_fields=["status", "verified_at", "reason"])
    _payment_event(
        attempt, reference, f"RESOLVED_{data['resolution']}", attempt.amount, attempt.currency,
        {"simulated": True, "resolution": data["resolution"], "evidence": data["evidence"]},
    )
    if (
        order.status != "CANCELLED" and order.payment_status not in PAID_STATES
        and order.payment_status != "REFUNDED" and not order_attempts.filter(status__in=UNCERTAIN_ATTEMPT_STATES).exists()
    ):
        order.payment_status = "REFUNDED" if refund_required else "FAILED"
        if refund_required or timezone.now() >= order.expires_at:
            _cancel(order, actor, "Payment exception resolved after reservation")
        else:
            _save_order(order, "payment_status")
    _audit(actor, "payment.resolve_mock", order, {"attempt_id": attempt.pk, "resolution": data["resolution"]})
    if order.payment_status == "REFUNDED" and refund_required:
        _notice(order, "PAYMENT_REFUNDED")
    return order


def expired_holds_awaiting_payment():
    """Expired holds the expiry job must not release: a payment attempt is still uncertain.

    These stay reserved until payment review resolves the attempt (resolve_mock_payment
    today, the provider resolver from Phase 09), which then cancels and releases safely.
    """
    return Order.objects.filter(
        expires_at__lte=timezone.now(), status__in=["PENDING", "CONFIRMED", "PROCESSING", "READY_FOR_PICKUP"],
        payment_attempts__status__in=UNCERTAIN_ATTEMPT_STATES,
    ).distinct().count()


def expire_due_orders(limit=500):
    cutoff = timezone.now()
    expirable_statuses = {"PENDING", "CONFIRMED", "PROCESSING", "READY_FOR_PICKUP"}
    expirable_payments = {"UNPAID", "FAILED", "EXPIRED", "REFUNDED"}
    due = Order.objects.filter(
        expires_at__lte=cutoff, status__in=expirable_statuses, payment_status__in=expirable_payments,
    ).exclude(payment_attempts__status__in=UNCERTAIN_ATTEMPT_STATES)
    order_ids = list(due.order_by("expires_at", "pk").values_list("pk", flat=True)[:limit])
    expired = 0
    for order_id in order_ids:
        with transaction.atomic():
            order = _locked_order(order_id)
            if (
                order.status not in expirable_statuses or order.payment_status not in expirable_payments
                or order.expires_at is None or order.expires_at > cutoff
            ):
                continue
            if PaymentAttempt.objects.filter(order=order, status__in=UNCERTAIN_ATTEMPT_STATES).exists():
                continue
            if order.payment_status != "REFUNDED":
                order.payment_status = "EXPIRED"
            _cancel(order, None, "Unpaid stock reservation expired")
            expired += 1
    return expired
