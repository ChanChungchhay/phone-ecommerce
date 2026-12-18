import calendar
import hashlib
import json
import secrets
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
from operations.receipts import issue_receipt
from operations.services import enqueue_order_event, record_cash, whole_riel

from .access import allowed
from .models import (
    AuditEvent, CartItem, DeviceUnit, Order, OrderLine, OrderStatusChange, PaymentAttempt,
    PaymentEvent, PaymentIntent, RefundRecord, ReturnRecord, WarrantyRecord,
)
from .pricing import delivery_zone, price_lines, require_expected_total, sellable_variants
from .stock import Conflict, apply_movement, lock_balances, sale_cost

__all__ = ["Conflict"]  # Conflict lives in commerce.stock; re-exported for existing imports.


ZERO = Decimal("0.00")
CENT = Decimal("0.01")
PAID_STATES = {"PAID", "PARTIALLY_REFUNDED"}
# A cancelled order that was paid owes the customer a refund (D-26); the refund workflow settles it.
REFUNDABLE_STATES = PAID_STATES | {"REFUND_DUE"}
UNCERTAIN_ATTEMPT_STATES = {"PENDING", "REVIEW"}
# D-26: customers cancel until staff start processing; staff cancel until dispatch or handover.
CUSTOMER_CANCELLABLE = {"PENDING", "CONFIRMED"}
STAFF_CANCELLABLE = {"PENDING", "CONFIRMED", "PROCESSING", "READY_FOR_PICKUP"}
NUMBER_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32: no I, L, O or U to misread.


def mock_payments_enabled():
    return (
        settings.DEBUG and settings.SMCS_ENVIRONMENT in {"development", "test"}
        and settings.SMCS_ENABLE_MOCK_PAYMENTS and settings.ENABLE_MOCK_PAYMENTS
    )


# KHQR_MOCK is the development simulator; KHQR is the configured provider (ABA PayWay, D-34). Same rules otherwise.
KHQR_METHODS = {"KHQR_MOCK", "KHQR"}
METHOD_PROVIDER = {"KHQR_MOCK": "mock", "KHQR": "payway"}


def provider_enabled(provider):
    if provider == "mock":
        return mock_payments_enabled()
    if provider == "payway":
        from .payway import enabled

        return enabled()
    return False


def khqr_method():
    """The KHQR choice shoppers see: the real provider when configured, otherwise the simulator in development."""
    if provider_enabled("payway"):
        return "KHQR"
    return "KHQR_MOCK" if mock_payments_enabled() else None


def _intent_merchant(payment_method):
    if payment_method == "KHQR_MOCK":
        return "SMCS-MOCK"
    return settings.SMCS_PAYWAY_MERCHANT_ID if payment_method == "KHQR" else ""


def _audit(actor, action, order, details=None):
    AuditEvent.objects.create(
        actor=actor, action=action, target=order.number, details=details or {},
    )


def _notice(order, event=None):
    enqueue_order_event(order, event or order.status)


def _actor_type(actor):
    if actor is None:
        return OrderStatusChange.Actor.SYSTEM
    return OrderStatusChange.Actor.CUSTOMER if actor.role == "CUSTOMER" else OrderStatusChange.Actor.STAFF


def _record_states(order, actor, reason="", initial=False):
    """Append one history row per state that changed since the order was loaded (state-machines.md)."""
    before = {} if initial else getattr(order, "saved_states", {})
    rows = [
        OrderStatusChange(
            order=order, field=field, from_status=before.get(field, ""), to_status=getattr(order, field),
            actor_type=_actor_type(actor), actor=actor, reason=reason[:240],
        )
        for field in Order.TRACKED_STATES
        if initial or (field in before and before[field] != getattr(order, field))
    ]
    OrderStatusChange.objects.bulk_create(rows)
    order.saved_states = {field: getattr(order, field) for field in Order.TRACKED_STATES}


def _save_order(order, *fields, actor=None, reason=""):
    order.save(update_fields=[*fields, "updated_at"])
    _record_states(order, actor, reason)


def _hold_over(order):
    return order.expires_at is not None and timezone.now() >= order.expires_at


def _hold_until(payment_method, now):
    """How long an unpaid order keeps its stock (D-21, D-22). None means until staff deliver or cancel it."""
    if payment_method in KHQR_METHODS:
        return now + timedelta(minutes=settings.SMCS_KHQR_HOLD_MINUTES)
    # Cash on delivery waits for delivery; pay-at-pickup starts its hold when the order is ready.
    return None


def _order_number(now):
    """SMCS-YYMMDD-XXXXXX: short enough to read over the phone, random so numbers reveal no sales volume."""
    for _ in range(5):
        number = f"SMCS-{timezone.localtime(now):%y%m%d}-{''.join(secrets.choice(NUMBER_ALPHABET) for _ in range(6))}"
        if not Order.objects.filter(number=number).exists():
            return number
    raise Conflict("No order number could be allocated. Retry the same request.")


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
    cap = pos_discount_cap(actor, subtotal)
    if not ZERO < discount <= cap:
        raise ValidationError({"discount": f"The discount must be within the approved limit of {cap}."})
    return discount


def pos_discount_cap(actor, subtotal):
    """D-07: cashiers none, managers up to the configured share of the sale, the owner (or a delegate) any amount."""
    if not allowed(actor, "discount_pos"):
        return ZERO
    if allowed(actor, "discount_pos_unlimited"):
        return subtotal
    rate = Decimal(str(getattr(settings, "SMCS_POS_DISCOUNT_RATE", "0.10")))
    return min(subtotal, (subtotal * rate).quantize(CENT, rounding=ROUND_DOWN))


def _variants_and_price(items, channel, fulfillment, actor, data, zone=None):
    by_id = sellable_variants((item["variant_id"] for item in items), channel)
    if any(item["variant_id"] not in by_id for item in items):
        raise Conflict("At least one item is unavailable.")
    lines = [(by_id[item["variant_id"]], item["quantity"]) for item in items]
    quote = price_lines(lines, fulfillment=fulfillment, zone=zone)
    if channel == "POS":
        quote = price_lines(lines, fulfillment=fulfillment, discount=_pos_discount(actor, data, quote.subtotal))
    require_expected_total(quote, data["expected_total"])
    return by_id, quote


def _discount_share(discount, part, total):
    if not discount or not total:
        return ZERO
    return (discount * part / total).quantize(CENT, rounding=ROUND_DOWN)


def _payment_attempt(order, *, method, provider, status="PENDING", reason="", key=None, retry_of=None):
    return PaymentAttempt.objects.create(
        order=order, method=method, status=status, currency=order.currency, amount=order.total,
        provider=provider, provider_reference=_provider_reference(provider), reason=reason,
        idempotency_key=key, retry_of=retry_of,
        verified_at=timezone.now() if status == "PAID" else None,
    )


def _provider_reference(provider):
    if provider == "payway":
        from .payway import new_reference

        return new_reference()  # PayWay allows at most 20 characters.
    return f"{provider}-{uuid4().hex}"


def _payment_event(attempt, reference, kind, amount, currency, payload):
    return PaymentEvent.objects.create(
        attempt=attempt, reference=reference, kind=kind, amount=amount, currency=currency,
        payload=payload,
    )


def _cash_payment(order, actor, cash_received, *, method):
    whole_riel(cash_received, order.currency, "cash_received")
    if cash_received < order.total:
        raise ValidationError({"cash_received": "Cash tender is below the amount due."})
    record_cash(actor, order.pk, order.total, order.currency)
    attempt = _payment_attempt(order, method=method, provider="cash", status="PAID")
    _payment_event(attempt, f"cash-{order.number}", "COLLECTION", order.total, order.currency, {
        "cash_received": str(cash_received), "change": str(cash_received - order.total),
    })
    order.payment_status = "PAID"
    issue_receipt(order)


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
    if order.payment_status not in PAID_STATES or order.refunds.filter(status="PENDING").exists():
        raise Conflict("Resolve payment and any pending refund before handover.")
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
    _save_order(order, "status", "payment_status", "fulfillment_status", "fulfilled_at", actor=actor)
    _audit(actor, "order.fulfill", order)
    _notice(order)


def checkout(*, actor, data, channel):
    from .payment_jobs import dispatch_order

    order, created = _reserve_checkout(actor=actor, data=data, channel=channel)
    if created and order.payment_method in KHQR_METHODS:
        dispatch_order(order)
    return order, created


@transaction.atomic
def _reserve_checkout(*, actor, data, channel):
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
    if payment_method == "KHQR" and not provider_enabled("payway"):
        raise ValidationError({"payment_method": "KHQR payment is not available right now."})
    zone = delivery_zone(fulfillment, data.get("zone"), payment_method)
    balances = _locked_balances(item["variant_id"] for item in items)
    variants, quote = _variants_and_price(items, channel, fulfillment, actor, data, zone)
    discount = quote.discount
    quantities = Counter()
    for item in items:
        quantities[item["variant_id"]] += item["quantity"]
    for variant_id, quantity in quantities.items():
        balance = balances.get(variant_id)
        available = balance.on_hand - balance.reserved if balance else 0
        if quantity > available:
            raise Conflict(f"Only {available} units of {variants[variant_id].sku} are available.")

    now = timezone.now()
    status = "CONFIRMED"
    payment_status = "UNPAID"
    if payment_method in KHQR_METHODS:
        status, payment_status = "PENDING", "PENDING"
    order = Order.objects.create(
        channel=channel, customer=actor if channel == "ONLINE" else None, actor=actor,
        status=status, payment_status=payment_status, fulfillment_status="UNFULFILLED",
        fulfillment_method=fulfillment, payment_method=payment_method, currency=quote.currency,
        subtotal=quote.subtotal, discount=discount, shipping=quote.shipping, tax=quote.tax, total=quote.total,
        delivery_zone=zone, delivery_zone_name=zone.name if zone else "",
        number=_order_number(now),
        pickup_code=uuid4().hex[:10].upper() if fulfillment == "PICKUP" else "",
        contact={
            "name": data.get("name", ""), "phone": data.get("phone", ""),
            "address": data.get("address", "") if fulfillment == "DELIVERY" else "",
        },
        expires_at=_hold_until(payment_method, now), idempotency_key=data["idempotency_key"], request_hash=fingerprint,
    )
    PaymentIntent.objects.create(
        order=order, reservation_reference=order.number, method=payment_method,
        amount=order.total, currency=order.currency, merchant=_intent_merchant(payment_method),
    )
    _record_states(order, actor, "Order placed", initial=True)
    subtotal = quote.subtotal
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
    if channel == "ONLINE":
        # The bag empties only for what this order took, and only once the order exists (BR-13).
        ordered = {(item["variant_id"], item.get("unit_id") or 0) for item in items}
        stale = [line.pk for line in CartItem.objects.filter(cart__user=actor) if (line.variant_id, line.slot) in ordered]
        CartItem.objects.filter(pk__in=stale).delete()
    if discount:
        _audit(actor, "order.discount", order, {"amount": str(discount), "reason": data["discount_reason"]})
    if payment_method == "CASH":
        _cash_payment(order, actor, data["cash_received"], method="CASH")
        _complete(order, actor)
    elif payment_method in KHQR_METHODS:
        from .payments import stage_attempt

        stage_attempt(order, "initial")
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


def _cancel(order, actor, reason, by_customer=False):
    if order.status == "CANCELLED":
        return
    if order.status in {"COMPLETED", "SHIPPED", "RETURNED"}:
        raise Conflict("Use the returns workflow for an order that has shipped or been handed over.")
    if by_customer and order.status not in CUSTOMER_CANCELLABLE:
        raise Conflict("The store has started preparing this order. Contact the store to cancel it.")
    if order.status not in STAFF_CANCELLABLE:
        raise Conflict("This order cannot be cancelled from its current state.")
    if PaymentAttempt.objects.filter(order=order, status__in=UNCERTAIN_ATTEMPT_STATES).exists():
        raise Conflict("Resolve the outstanding payment attempt before releasing stock.")
    _release(order, actor, reason)
    if order.payment_status in PAID_STATES:
        # D-26: a paid cancellation always creates a refund requirement; stock is released now.
        order.payment_status = "REFUND_DUE"
    order.status = "CANCELLED"
    order.fulfillment_status = "CANCELLED"
    _save_order(order, "status", "fulfillment_status", "payment_status", actor=actor, reason=reason)
    _audit(actor, "order.cancel", order, {"reason": reason, "refund_due": order.payment_status == "REFUND_DUE"})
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
    fields = ["status", "fulfillment_status"]
    if status == "READY_FOR_PICKUP" and order.payment_method == "PICKUP" and order.payment_status not in PAID_STATES:
        # D-22: an unpaid pickup is held for a set time after it is ready, then released.
        order.expires_at = timezone.now() + timedelta(hours=settings.SMCS_PICKUP_HOLD_HOURS)
        fields.append("expires_at")
    _save_order(order, *fields, actor=actor)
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
            "evidence_hash": hashlib.sha256(data["evidence"].encode()).hexdigest(),
        })
        order.payment_status = "PAID"
        issue_receipt(order)
    _save_order(order, "payment_status", actor=actor)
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
                _save_order(order, "status", "fulfillment_status", actor=actor, reason=data["reason"])
                _notice(order)
    _audit(actor, "order.return", order, {
        "return_id": record.pk, "disposition": record.disposition, "order_status": order.status,
    })


def _refund(order, actor, data):
    from .payments import digest, stage_refund

    if not (allowed(actor, "refund_orders") and allowed(actor, "manage_returns")):
        raise PermissionDenied()
    evidence = digest(data["evidence"]) if data.get("evidence") else ""
    existing = RefundRecord.objects.filter(order=order, reference=data["reference"]).first()
    if existing:
        if (existing.amount != data["amount"] or existing.return_record_id != data.get("return_id")
                or existing.evidence != evidence):
            raise Conflict("This reference belongs to a different refund request.")
        return
    if order.refunds.filter(status="PENDING").exists():
        raise Conflict("A refund is still being verified. Reconcile it before making another request.")
    if order.payment_status not in REFUNDABLE_STATES:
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
    elif order.status != "CANCELLED" or order.payment_status != "REFUND_DUE":
        raise Conflict("Cancel an unfulfilled order before requesting a refund.")
    elif data.get("return_id"):
        raise ValidationError({"return_id": "A pre-fulfillment refund cannot reference a return."})
    attempt = PaymentAttempt.objects.filter(order=order, status="PAID", verified_at__isnull=False).order_by("verified_at", "pk").first()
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
    if order.currency == "KHR" and data["amount"] % 1:
        raise ValidationError({"amount": "Enter a whole riel amount."})
    if attempt.provider == "cash":
        record_cash(
            actor, order.pk, data["amount"], order.currency, kind=CashEntry.Kind.REFUND,
            reference=data["reference"],
        )
    elif not data.get("evidence"):
        raise ValidationError({"evidence": "Enter the approved provider or manual refund evidence reference."})
    if attempt.provider == "payway" and not allowed(actor, "resolve_provider_payments"):
        # PayWay refunds are manual for now (owner decision, Phase 10): the owner approves each one with bank evidence.
        raise PermissionDenied("A KHQR refund made outside PayWay needs the owner's approval.")
    if attempt.provider == "mock":
        stage_refund(order, attempt, actor, data, returned)
        return
    refund = RefundRecord.objects.create(
        order=order, attempt=attempt, return_record=returned, amount=data["amount"], currency=order.currency,
        status="COMPLETED", reference=data["reference"], actor=actor, completed_at=timezone.now(), evidence=evidence,
    )
    order.payment_status = "REFUNDED" if cumulative == attempt.amount else "PARTIALLY_REFUNDED"
    _save_order(order, "payment_status", actor=actor, reason=f"Refund {refund.pk}")
    _audit(actor, "payment.refund", order, {"refund_id": refund.pk, "evidence_hash": evidence})
    _notice(order, f"PAYMENT_{order.payment_status}")


def order_action(*, order_id, actor, action, data):
    from .payment_jobs import dispatch_order

    order = _apply_action(order_id=order_id, actor=actor, action=action, data=data)
    if action == "refund" and order.payment_method in KHQR_METHODS:
        dispatch_order(order)
    return order


@transaction.atomic
def _apply_action(*, order_id, actor, action, data):
    order = _locked_order(order_id)
    if action == "advance":
        _advance(order, actor, data["target_status"])
    elif action == "fulfill" and order.status != "COMPLETED":
        _verify_handover(order, data)
        _complete(order, actor)
    elif action == "collect":
        _collect(order, actor, data)
    elif action == "cancel":
        by_customer = not allowed(actor, "cancel_orders")
        _cancel(order, actor, data.get("reason") or ("Cancelled by the customer" if by_customer else "Order cancelled"), by_customer)
    elif action == "return":
        _return(order, actor, data)
    elif action == "refund":
        _refund(order, actor, data)
    return order


# Keep the checkout service entry points while the gateway runs outside the stock transaction.
def record_mock_payment(*, order_id, actor, data):
    from .payments import simulate

    return simulate(order_id, actor, data)


def retry_mock_payment(*, order_id, actor, data=None):
    from .payments import retry

    return retry(order_id, actor, data or {})


def resolve_mock_payment(*, order_id, actor, data):
    from .payments import resolve

    return resolve(order_id, actor, data)


def expired_holds_awaiting_payment():
    """Expired holds the expiry job must not release: a payment attempt is still uncertain.

    These stay reserved until a verified final result or an audited resolution.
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
