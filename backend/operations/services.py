from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import CashEntry, CashShift, OrderNotification
from .notifications import enqueue_deliveries


@transaction.atomic
def open_shift(actor, register, currency, opening_float):
    get_user_model().objects.select_for_update().get(pk=actor.pk)
    if CashShift.objects.filter(cashier=actor, closed_at__isnull=True).exists():
        raise ValidationError({"detail": "You already have an open cash shift."})
    return CashShift.objects.create(
        cashier=actor, register=register, currency=currency, opening_float=opening_float,
    )


@transaction.atomic
def close_shift(actor, closing_count):
    shift = CashShift.objects.select_for_update().filter(cashier=actor, closed_at__isnull=True).first()
    if shift is None:
        raise ValidationError({"detail": "Open a cash shift first."})
    totals = dict(shift.entries.values("kind").annotate(total=Sum("amount")).values_list("kind", "total"))
    shift.expected_count = (
        shift.opening_float + totals.get(CashEntry.Kind.SALE, Decimal("0"))
        - totals.get(CashEntry.Kind.REFUND, Decimal("0"))
    )
    shift.closing_count = closing_count
    shift.closed_at = timezone.now()
    shift.save(update_fields=["expected_count", "closing_count", "closed_at"])
    return shift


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
