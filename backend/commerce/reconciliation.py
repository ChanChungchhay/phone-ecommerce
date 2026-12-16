"""Match verified receipts to statements. Recording evidence never changes a payment or stock."""

import re
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Exists, OuterRef, Q, Sum
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from operations.models import CashShift, CourierRemittance

from .access import allowed
from .models import AuditEvent, Order, PaymentAttempt, PaymentException, RefundRecord, SettlementRecord
from .payments import digest
from .stock import Conflict


def require_payments(user):
    if not allowed(user, "manage_payments"):
        raise PermissionDenied()


def validate_statement_reference(value):
    # A short statement identifier is visible to staff. Receipts, account numbers and credentials are not.
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,119}", value) or re.search(r"(?:\d[.-]?){12}", value):
        raise ValidationError("Use a short statement reference without card or account numbers.")


def day_window(day):
    start = timezone.make_aware(datetime.combine(day, time.min))
    return start, start + timedelta(days=1)


def payment_rows(day, scope, search):
    """Open reviews and pending attempts stay findable across midnight."""
    start, end = day_window(day)
    unresolved = PaymentException.objects.filter(attempt_id=OuterRef("pk"), status="OPEN")
    attempts = PaymentAttempt.objects.select_related("order").annotate(has_exception=Exists(unresolved))
    if scope == "open":
        attempts = attempts.filter(has_exception=True)
    elif scope == "pending":
        attempts = attempts.filter(status__in=["PENDING", "REVIEW", "UNKNOWN", "PENDING_REVIEW"])
    elif scope == "day":
        refunds = RefundRecord.objects.filter(attempt_id=OuterRef("pk")).annotate(
            recorded_at=Coalesce("completed_at", "created_at"),
        ).filter(recorded_at__gte=start, recorded_at__lt=end)
        settlements = SettlementRecord.objects.filter(attempt_id=OuterRef("pk"), business_date=day)
        attempts = attempts.filter(
            Q(created_at__gte=start, created_at__lt=end) | Q(verified_at__gte=start, verified_at__lt=end)
            | Exists(refunds) | Exists(settlements)
        )
    if search:
        attempts = attempts.filter(Q(order__number__icontains=search) | Q(provider_reference__icontains=search))
    return attempts.order_by("-has_exception", "-pk")


def _rail(method):
    return {"COD": "COD", "CASH": "CASH", "PICKUP": "CASH"}.get(method, "GATEWAY")


def daily_preview(day):
    """Compare money posted on a business day. Timing differences remain visible.

    Closing counts include the opening float, so compare them with the expected
    closing balance separately. Never offset one currency or register with another.
    """
    start, end = day_window(day)
    buckets = defaultdict(lambda: dict.fromkeys(["captured", "refunded", "received", "returned"], Decimal("0")))
    payments = PaymentAttempt.objects.filter(verified_at__gte=start, verified_at__lt=end)
    for row in payments.values("method", "currency").annotate(total=Sum("amount")):
        buckets[_rail(row["method"]), row["currency"]]["captured"] += row["total"]
    refunds = RefundRecord.objects.filter(status="COMPLETED").annotate(
        recorded_at=Coalesce("completed_at", "created_at"),
    ).filter(recorded_at__gte=start, recorded_at__lt=end)
    for row in refunds.values("attempt__method", "currency").annotate(total=Sum("amount")):
        buckets[_rail(row["attempt__method"]), row["currency"]]["refunded"] += row["total"]

    records = SettlementRecord.objects.filter(business_date=day)
    for row in records.values("attempt__method", "currency", "kind").annotate(total=Sum("amount")):
        column = "returned" if row["kind"] == "REFUND" else "received"
        buckets[_rail(row["attempt__method"]), row["currency"]][column] += row["total"]
    # Phase 08 remittances predate the statement ledger. Count each order only once.
    mirrored = SettlementRecord.objects.filter(kind="REMITTANCE", attempt__order_id=OuterRef("order_id"))
    legacy = CourierRemittance.objects.filter(created_at__gte=start, created_at__lt=end).exclude(Exists(mirrored))
    for row in legacy.values("currency").annotate(total=Sum("amount")):
        buckets["COD", row["currency"]]["received"] += row["total"]

    rows = []
    for (rail, currency), values in sorted(buckets.items()):
        net = values["captured"] - values["refunded"]
        actual = values["received"] - values["returned"] if rail != "CASH" else None
        rows.append({"rail": rail, "currency": currency, "captured": values["captured"],
                     "refunded": values["refunded"], "net": net, "recorded": actual,
                     "difference": None if actual is None else actual - net})
    shifts = CashShift.objects.filter(closed_at__gte=start, closed_at__lt=end).order_by("closed_at", "pk")
    return rows, shifts


def _lock_attempt(attempt_id):
    order_id = get_object_or_404(PaymentAttempt.objects.only("order_id"), pk=attempt_id).order_id
    Order.objects.select_for_update().get(pk=order_id)
    return PaymentAttempt.objects.select_for_update().get(pk=attempt_id)


@transaction.atomic
def acknowledge_exception(actor, exception_id, evidence):
    require_payments(actor)
    attempt_id = get_object_or_404(PaymentException.objects.only("attempt_id"), pk=exception_id).attempt_id
    attempt = _lock_attempt(attempt_id)
    issue = PaymentException.objects.select_for_update().get(pk=exception_id)
    proof = digest(evidence)
    if issue.status == "RESOLVED":
        if issue.evidence != proof or issue.resolved_by_id != actor.pk:
            raise Conflict("This exception was already reviewed.")
        return issue
    if attempt.status in {"PENDING", "REVIEW", "UNKNOWN", "PENDING_REVIEW"} or issue.kind in {"LATE", "DOUBLE_CHARGE", "REFUND_UNKNOWN"}:
        raise Conflict("Reconcile the payment first. A review note cannot resolve uncertain funds.")
    issue.status, issue.resolved_at, issue.resolved_by, issue.evidence = "RESOLVED", timezone.now(), actor, proof
    issue.save(update_fields=["status", "resolved_at", "resolved_by", "evidence"])
    AuditEvent.objects.create(actor=actor, action="payment.exception_review", target=f"PaymentAttempt:{attempt.pk}",
                              details={"exception_id": issue.pk, "kind": issue.kind})
    return issue


@transaction.atomic
def record_settlement(actor, attempt_id, data):
    """One bank line per capture or completed refund. Hold the order before the attempt."""
    require_payments(actor)
    attempt = _lock_attempt(attempt_id)
    if attempt.method in {"CASH", "PICKUP"}:
        raise ValidationError({"detail": "Use cash shift counts to reconcile this payment."})
    if not attempt.verified_at or attempt.status not in {"PAID", "REFUNDED", "PARTIALLY_REFUNDED"}:
        raise Conflict("Only verified payments can be reconciled.")
    if data["currency"] != attempt.currency:
        raise ValidationError({"currency": "The statement currency must match the payment."})
    if attempt.currency == "KHR" and data["amount"] % 1:
        raise ValidationError({"amount": "Riel amounts must be whole numbers."})
    kind = "REMITTANCE" if attempt.method == "COD" else "SETTLEMENT"
    refund = None
    if data.get("refund_id"):
        refund = get_object_or_404(RefundRecord.objects.select_for_update(), attempt=attempt, pk=data["refund_id"],
                                   status="COMPLETED", currency=attempt.currency)
        kind = "REFUND"
    expected = refund.amount if refund else attempt.amount
    reference, proof = data["reference"], digest(data["evidence"])
    fields = {"attempt": attempt, "kind": kind, "refund": refund}
    existing = SettlementRecord.objects.filter(**fields).first()
    if existing and existing.reference != reference:
        raise Conflict("This statement line already has a different reference.")
    recorded_on = data.get("business_date") or timezone.localdate()
    if recorded_on > timezone.localdate():
        raise ValidationError({"business_date": "A statement cannot be dated in the future."})
    record, created = SettlementRecord.objects.get_or_create(
        reference=reference,
        defaults={**fields, "amount": data["amount"], "currency": attempt.currency, "actor": actor,
                  "evidence": proof, "business_date": recorded_on},
    )
    if not created:
        if (record.attempt_id != attempt.pk or record.refund_id != data.get("refund_id")
                or record.kind != kind or record.amount != data["amount"] or record.evidence != proof
                or record.reference != reference or (data.get("business_date") and recorded_on != record.business_date)):
            raise Conflict("This statement reference was already used for different details.")
        return record, False
    if kind == "REMITTANCE":
        remittance, new = CourierRemittance.objects.get_or_create(
            order_id=attempt.order_id, defaults={"actor": actor, "reference": reference, "amount": record.amount,
                                                "expected_amount": expected, "currency": attempt.currency},
        )
        if not new:
            raise Conflict("A courier remittance is already recorded for this order.")
        AuditEvent.objects.create(actor=actor, action="payment.courier_remittance", target=f"Order:{attempt.order_id}",
                                  details={"remittance_id": remittance.pk})
    if record.amount != expected:
        PaymentException.objects.create(
            attempt=attempt, key=digest(f"settlement:{record.pk}"), kind="SETTLEMENT_MISMATCH",
            reason="The statement amount differs from the verified amount.",
        )
    AuditEvent.objects.create(actor=actor, action="payment.settlement", target=f"PaymentAttempt:{attempt.pk}",
                              details={"settlement_id": record.pk, "kind": kind, "variance": record.amount != expected})
    return record, True


@transaction.atomic
def record_remittance(actor, data):
    """Keep the existing COD endpoint and the payment detail on the same ledger."""
    require_payments(actor)
    order = get_object_or_404(Order.objects.select_for_update(), pk=data["order_id"], payment_method="COD")
    previous = CourierRemittance.objects.filter(order=order).first()
    if previous:
        if previous.reference != data["reference"] or previous.amount != data["amount"]:
            raise ValidationError({"detail": "This COD order already has a different remittance on record."})
        return previous, False
    attempt = PaymentAttempt.objects.filter(order=order, method="COD", verified_at__isnull=False).first()
    if attempt is None:
        raise ValidationError({"detail": "Record documented customer collection first."})
    record_settlement(actor, attempt.pk, {**data, "currency": attempt.currency, "evidence": data["reference"]})
    return CourierRemittance.objects.get(order=order), True
