import hashlib
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import CashEntry, CashMovement, CashShift, OrderNotification, Register
from .notifications import enqueue_deliveries

ZERO = Decimal("0")


def _audit(actor, action, shift, details):
    from commerce.models import AuditEvent

    AuditEvent.objects.create(actor=actor, action=action, target=f"shift-{shift.pk}", details=details)


def whole_riel(amount, currency, field):
    """Riel has no coins below one riel in circulation; counts and tender are whole numbers (D-14)."""
    if currency == "KHR" and amount != amount.to_integral_value():
        raise ValidationError({field: "Count riel in whole riel, without decimals."})


def _till(register, currency):
    if isinstance(register, Register):
        return Register.objects.select_for_update().get(pk=register.pk)
    # Tests and scripts may name a till; the API only passes a configured register.
    till, _ = Register.objects.get_or_create(name=register, defaults={"currency": currency or "USD"})
    return Register.objects.select_for_update().get(pk=till.pk)


@transaction.atomic
def open_shift(actor, register, currency=None, opening_float=ZERO):
    """D-08: one open shift per cashier and per register, counted in the register's currency."""
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    till = _till(register, currency)
    if not till.active:
        raise ValidationError({"register": "This register is switched off."})
    if currency and currency != till.currency:
        raise ValidationError({"currency": f"{till.name} counts cash in {till.currency}."})
    whole_riel(opening_float, till.currency, "opening_float")
    if CashShift.objects.filter(cashier=actor, closed_at__isnull=True).exists():
        raise ValidationError({"detail": "You already have an open cash shift."})
    if CashShift.objects.filter(till=till, closed_at__isnull=True).exists():
        raise ValidationError({"register": f"{till.name} already has an open shift. Close it first."})
    shift = CashShift.objects.create(
        cashier=actor, till=till, register=till.name, currency=till.currency, opening_float=opening_float,
    )
    _audit(actor, "cash.shift_open", shift, {"register": till.name, "currency": till.currency,
                                             "opening_float": str(opening_float)})
    return shift


def totals(shift):
    """What the drawer should hold now: float, plus cash sales and paid-in, minus cash refunds and paid-out."""
    entries = dict(shift.entries.values("kind").annotate(total=Sum("amount")).values_list("kind", "total"))
    moves = dict(shift.movements.values("kind").annotate(total=Sum("amount")).values_list("kind", "total"))
    result = {
        "sales": entries.get(CashEntry.Kind.SALE) or ZERO,
        "refunds": entries.get(CashEntry.Kind.REFUND) or ZERO,
        "paid_in": moves.get(CashMovement.Kind.PAID_IN) or ZERO,
        "paid_out": moves.get(CashMovement.Kind.PAID_OUT) or ZERO,
        "sale_count": shift.entries.filter(kind=CashEntry.Kind.SALE).count(),
    }
    result["expected"] = (shift.opening_float + result["sales"] - result["refunds"]
                          + result["paid_in"] - result["paid_out"])
    return result


def owner_limit(currency):
    """The D-08 owner-review limit in the shift's currency, or None when riel has no rate to convert it."""
    limit = settings.SMCS_CASH_OWNER_REVIEW_USD
    if currency == "USD":
        return limit
    from commerce.models import ExchangeRate

    rate = ExchangeRate.objects.filter(effective_from__lte=timezone.now()).order_by("-effective_from", "-id").first()
    return (limit * rate.rate).quantize(Decimal("1")) if rate else None


def review_level(difference, currency):
    if difference == 0:
        return CashShift.Review.NONE
    limit = owner_limit(currency)
    # Without a rate the riel limit is unknown, so the owner sees it.
    if limit is None or abs(difference) > limit:
        return CashShift.Review.OWNER
    return CashShift.Review.MANAGER


@transaction.atomic
def close_shift(actor, closing_count):
    shift = CashShift.objects.select_for_update().filter(cashier=actor, closed_at__isnull=True).first()
    if shift is None:
        raise ValidationError({"detail": "Open a cash shift first."})
    whole_riel(closing_count, shift.currency, "closing_count")
    shift.expected_count = totals(shift)["expected"]
    shift.closing_count = closing_count
    shift.closed_at = timezone.now()
    difference = closing_count - shift.expected_count
    shift.review_level = review_level(difference, shift.currency)
    shift.save(update_fields=["expected_count", "closing_count", "closed_at", "review_level"])
    _audit(actor, "cash.shift_close", shift, {
        "expected": str(shift.expected_count), "counted": str(closing_count), "difference": str(difference),
        "review": shift.review_level or "none",
    })
    return shift


@transaction.atomic
def review_shift(actor, shift_id, note):
    """A manager clears a count difference; above the D-08 limit only the owner (or a delegate) can."""
    from commerce.access import allowed

    shift = CashShift.objects.select_for_update().filter(
        pk=shift_id, closed_at__isnull=False, reviewed_at__isnull=True,
    ).first()
    if shift is None:
        return None
    if shift.review_level == CashShift.Review.OWNER and not allowed(actor, "review_cash_escalations"):
        raise PermissionDenied("This difference is above the manager limit. The owner reviews it.")
    shift.reviewed_at, shift.reviewed_by, shift.review_note = timezone.now(), actor, note
    shift.save(update_fields=["reviewed_at", "reviewed_by", "review_note"])
    _audit(actor, "cash.shift_review", shift, {"level": shift.review_level or "none"})
    return shift


@transaction.atomic
def record_movement(actor, kind, amount, reason, key):
    """Paid-in or paid-out on the cashier's own open shift. Returns (movement, created)."""
    shift = CashShift.objects.select_for_update().filter(cashier=actor, closed_at__isnull=True).first()
    if shift is None:
        raise ValidationError({"detail": "Open a cash shift first."})
    whole_riel(amount, shift.currency, "amount")
    digest = hashlib.sha256(key.encode()).hexdigest()
    existing = shift.movements.filter(key=digest).first()
    if existing is not None:
        if (existing.kind, existing.amount, existing.reason) != (kind, amount, reason):
            raise ValidationError({"idempotency_key": "This key was already used for a different cash movement."})
        return existing, False
    if kind == CashMovement.Kind.PAID_OUT and amount > totals(shift)["expected"]:
        raise ValidationError({"amount": "The drawer does not hold that much cash."})
    movement = CashMovement.objects.create(shift=shift, kind=kind, amount=amount, reason=reason, key=digest)
    _audit(actor, "cash." + kind.lower(), shift, {"amount": str(amount), "currency": shift.currency, "reason": reason})
    return movement, True


@transaction.atomic
def record_cash(actor, order_id, amount, currency, *, kind=CashEntry.Kind.SALE, reference=""):
    shift = CashShift.objects.select_for_update().filter(cashier=actor, closed_at__isnull=True).first()
    if shift is None or shift.currency != currency:
        raise ValidationError({"detail": f"Open a {currency} cash shift before taking or returning cash."})
    if amount == 0:
        return None
    entry, _ = CashEntry.objects.get_or_create(
        order_id=order_id, kind=kind, reference=reference,
        defaults={"shift": shift, "amount": amount},
    )
    if entry.amount != amount:
        raise ValidationError({"detail": "This cash entry already exists with a different amount."})
    return entry


@transaction.atomic
def enqueue_order_event(order, status):
    if order.customer_id and status != "PAYMENT_REVIEW":
        OrderNotification.objects.get_or_create(
            recipient_id=order.customer_id, order_id=order.pk, status=status,
        )
    enqueue_deliveries(order, status)
