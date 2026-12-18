"""Payment transitions. Provider I/O happens before taking order/attempt locks."""

import hashlib
import logging
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from . import services as orders
from .access import allowed
from .gateways import GatewayError, MockGateway, gateway_for
from .models import PaymentAttempt, PaymentEvent, PaymentException, PaymentHandoff, PaymentJob, RefundRecord
from .stock import Conflict

log = logging.getLogger("commerce.payments")

SCENARIOS = (
    "PENDING", "SUCCESS", "FAILED", "EXPIRED", "TIMEOUT", "LATE", "DOUBLE_CHARGE", "DUPLICATE",
    "MISMATCH_REFERENCE", "MISMATCH_AMOUNT", "MISMATCH_MERCHANT", "MISMATCH_CURRENCY",
)
REASONS = {
    "MISMATCH": "Receipt reference, merchant, currency or amount does not match.",
    "LATE": "Verified receipt after the attempt closed or the hold ended. A refund is required.",
    "DOUBLE_CHARGE": "Another receipt was already verified. Refund the extra charge.",
    "TIMEOUT": "The provider has not confirmed a final status.",
    "UNRESOLVED": "The payment needs manual review. Keep the stock reserved.",
    "REFUND_FAILED": "The provider declined this refund. Check the balance before requesting another refund.",
    "REFUND_UNKNOWN": "Refund outcome uncertain. Do not send a second refund.",
}


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def balances(order):
    """Include every verified receipt, even charges awaiting an exception refund."""
    amounts = {order.currency: [Decimal(0), Decimal(0)]}
    for attempt in order.payment_attempts.all():
        if attempt.verified_at:
            amounts.setdefault(attempt.currency, [Decimal(0), Decimal(0)])[0] += attempt.amount
    for refund in order.refunds.all():
        if refund.status == "COMPLETED":
            amounts.setdefault(refund.currency, [Decimal(0), Decimal(0)])[1] += refund.amount
    return [
        {"currency": currency, "captured": captured, "refunded": refunded, "net": captured - refunded}
        for currency, (captured, refunded) in sorted(amounts.items())
    ]


def _guard(actor):
    if not orders.mock_payments_enabled() or not allowed(actor, "manage_payments"):
        raise PermissionDenied()


def stage_attempt(order, key, retry_of=None):
    attempt = orders._payment_attempt(
        order, method=order.payment_method, provider=orders.METHOD_PROVIDER[order.payment_method],
        key=digest(key), retry_of=retry_of,
    )
    PaymentJob.objects.create(attempt=attempt, key=f"attempt:{attempt.pk}", kind="CREATE", due_at=timezone.now())
    return attempt


def _room_for_qr(order):
    """A new PayWay QR must stop taking money before the hold ends, so a retry needs a few minutes left."""
    if order.payment_method != "KHQR" or not order.expires_at:
        return True
    from .payway import MIN_LIFETIME_MINUTES, VERIFY_GRACE_MINUTES

    return order.expires_at - timezone.now() >= timedelta(minutes=MIN_LIFETIME_MINUTES + VERIFY_GRACE_MINUTES)


def may_retry(order, actor):
    return (
        order.payment_method in orders.KHQR_METHODS
        and orders.provider_enabled(orders.METHOD_PROVIDER[order.payment_method])
        and order.status == "PENDING" and order.payment_status in {"FAILED", "EXPIRED"}
        and not orders._hold_over(order) and _room_for_qr(order)
        and (actor.pk == order.customer_id or allowed(actor, "manage_payments")
             or (order.channel == "POS" and order.actor_id == actor.pk and allowed(actor, "create_pos")))
        and not any(a.status in orders.UNCERTAIN_ATTEMPT_STATES for a in order.payment_attempts.all())
    )


def retry(order_id, actor, data):
    from .payment_jobs import dispatch_order

    with transaction.atomic():
        order = orders._locked_order(order_id)
        if order.payment_method not in orders.KHQR_METHODS or not orders.provider_enabled(
            orders.METHOD_PROVIDER[order.payment_method],
        ):
            raise PermissionDenied()
        if not (actor.pk == order.customer_id or allowed(actor, "manage_payments")
                or (order.channel == "POS" and order.actor_id == actor.pk and allowed(actor, "create_pos"))):
            raise PermissionDenied()
        last = order.payment_attempts.order_by("-pk").first()
        if not last:
            raise Conflict("No payment to retry.")
        previous_id = data.get("attempt_id", last.pk)
        key = "retry:" + data.get("idempotency_key", str(previous_id))
        existing = order.payment_attempts.filter(idempotency_key=digest(key)).first()
        if existing:
            if previous_id != existing.retry_of_id:
                raise Conflict("This key was used for another attempt.")
            return order
        if not may_retry(order, actor) or previous_id != last.pk or last.status not in {"FAILED", "EXPIRED"}:
            raise Conflict("Only the latest final unpaid attempt can be retried during the hold.")
        attempt = stage_attempt(order, key, last)
        order.payment_status = "PENDING"
        orders._save_order(order, "payment_status", actor=actor, reason="Payment retried")
        orders._audit(actor, "payment.retry", order, {"attempt_id": attempt.pk})
    dispatch_order(order)
    return order


def issue(attempt, kind, identity):
    return PaymentException.objects.get_or_create(
        key=digest(f"{attempt.pk}:{kind}:{identity}"),
        defaults={"attempt": attempt, "kind": kind, "reason": REASONS[kind]},
    )[0]


def _close_issues(attempt, actor, evidence, kinds):
    attempt.exceptions.filter(status="OPEN", kind__in=kinds).update(
        status="RESOLVED", resolved_at=timezone.now(), resolved_by=actor, evidence=evidence,
    )


def _matches(order, attempt, result):
    intent = order.payment_intent
    return (
        result.reference == attempt.provider_reference and result.merchant == intent.merchant
        and result.amount == attempt.amount == intent.amount == order.total
        and result.currency == attempt.currency == intent.currency == order.currency
        and intent.reservation_reference == order.number and intent.method == attempt.method == order.payment_method
    )


def _review(order, attempt, kind, identity):
    issue(attempt, kind, identity)
    if attempt.status in {"PENDING", "REVIEW"} or kind in {"LATE", "DOUBLE_CHARGE"}:
        first = attempt.status != "REVIEW"
        attempt.status, attempt.reason = "REVIEW", REASONS[kind]
        attempt.save(update_fields=["status", "reason", "verified_at"])
        if first:
            orders._notice(order, "PAYMENT_REVIEW")


def _paid_within_hold(order, attempt):
    """A provider QR that stopped taking money before the hold ended was paid in time, even if checked later.

    The expiry job never releases stock while an attempt is uncertain, so the reservation is still in place.
    """
    handoff = PaymentHandoff.objects.filter(attempt=attempt).only("expires_at").first()
    return bool(handoff and order.expires_at and handoff.expires_at <= order.expires_at)


def _capture(order, attempt, actor, identity):
    # Track an extra receipt separately. It cannot complete another sale.
    attempt.verified_at = timezone.now()
    if order.payment_attempts.exclude(pk=attempt.pk).filter(verified_at__isnull=False).exclude(status="REFUNDED").exists():
        kind = "DOUBLE_CHARGE"
    elif (order.status != "PENDING" or attempt.status in {"FAILED", "EXPIRED"} or order.payment_status != "PENDING"
          or (orders._hold_over(order) and not _paid_within_hold(order, attempt))):
        kind = "LATE"
    else:
        attempt.status, attempt.reason = "PAID", ""
        attempt.save(update_fields=["status", "reason", "verified_at"])
        order.payment_status, order.status = "PAID", "CONFIRMED"
        orders._save_order(order, "status", "payment_status", actor=actor, reason="Provider receipt verified")
        orders.issue_receipt(order)
        orders._notice(order, "PAYMENT_PAID")
        return "SUCCESS"
    _review(order, attempt, kind, identity)
    return kind


def _unpaid(order, attempt, status, actor):
    attempt.status = status
    attempt.reason = "Provider returned a final unpaid status."
    attempt.save(update_fields=["status", "reason"])
    if order.status == "PENDING" and not order.payment_attempts.exclude(pk=attempt.pk).filter(
        status__in=orders.UNCERTAIN_ATTEMPT_STATES,
    ).exists():
        order.payment_status = status
        if orders._hold_over(order):
            orders._cancel(order, actor, "Verified unpaid after the hold ended")
        else:
            orders._save_order(order, "payment_status", actor=actor, reason=attempt.reason)
            orders._notice(order, f"PAYMENT_{status}")


def apply_result(order, attempt, result, *, event_id, actor=None, notification=None, exhausted=False, scenario=""):
    """Caller holds the order, then the attempt. A signed notification alone never authorizes capture."""
    previous = PaymentEvent.objects.filter(attempt=attempt, reference=event_id).first()
    if previous:
        if scenario and previous.payload.get("scenario") not in {None, scenario}:
            raise Conflict("This event identifier was already used for a different simulation.")
        return previous.kind
    status = result.status if result else "UNKNOWN"
    contradiction = notification and notification.status == "SUCCESS" and status in {"EXPIRED", "FAILED"}
    if contradiction or any(item and not _matches(order, attempt, item) for item in (notification, result)):
        kind = "MISMATCH"
        _review(order, attempt, kind, event_id)
    elif attempt.verified_at or attempt.status in {"PAID", "REFUNDED"}:
        kind = "DUPLICATE"
    elif status == "SUCCESS":
        kind = _capture(order, attempt, actor, event_id)
    elif attempt.status in {"FAILED", "EXPIRED"}:
        kind = "STALE"
    elif status in {"FAILED", "EXPIRED"}:
        kind = status
        _unpaid(order, attempt, status, actor)
    elif exhausted or (status == "PENDING" and orders._hold_over(order)):
        kind = "UNRESOLVED"
        _review(order, attempt, kind, "hold")
    elif status == "PENDING":
        kind = "PENDING"
    else:
        kind = "TIMEOUT"
        _review(order, attempt, kind, "uncertain")
    if kind in {"SUCCESS", "FAILED", "EXPIRED", "LATE", "DOUBLE_CHARGE"}:
        _close_issues(attempt, actor, digest(event_id), ["TIMEOUT", "UNRESOLVED", "MISMATCH"])
    payload = {"simulated": attempt.provider == "mock", "verified_status": status, "provider": attempt.provider}
    if scenario:
        payload["scenario"] = scenario
    orders._payment_event(attempt, event_id, kind, result.amount if result else None,
                          result.currency if result else "", payload)
    orders._audit(actor, "payment.mock" if attempt.provider == "mock" else "payment.verify", order, {
        "attempt_id": attempt.pk, "result": kind, "attempt_status": attempt.status,
    })
    return kind


def ingest_event(attempt_id, envelope, *, actor=None, scenario=""):
    target = PaymentAttempt.objects.get(pk=attempt_id)
    gateway = gateway_for(target.provider)
    notification = gateway.authenticate_event(envelope)
    try:
        receipt = gateway.verify_status(target.provider_reference, expected=(target.amount, target.currency))
    except (GatewayError, TimeoutError, ConnectionError):
        receipt = None
    with transaction.atomic():
        order = orders._locked_order(target.order_id)
        attempt = PaymentAttempt.objects.select_for_update().get(pk=attempt_id)
        apply_result(order, attempt, receipt, event_id=notification.event_id, actor=actor,
                     notification=notification, scenario=scenario)
        jobs = PaymentJob.objects.filter(attempt=attempt, refund=None)
        if attempt.verified_at or attempt.status in {"FAILED", "EXPIRED"}:
            jobs.update(state="DONE", lease="")
        elif attempt.status == "REVIEW":
            jobs.filter(state="READY").update(kind="VERIFY", due_at=timezone.now() + timedelta(seconds=15))
        return order


def simulate(order_id, actor, data):
    from .payment_jobs import dispatch_order

    _guard(actor)
    scenario = data["outcome"]
    if scenario not in SCENARIOS:
        raise ValidationError({"outcome": "Select an available simulation."})
    with transaction.atomic():
        order = orders._locked_order(order_id)
        attempts = order.payment_attempts.filter(provider="mock")
        if data.get("attempt_id"):
            attempts = attempts.filter(pk=data["attempt_id"])
        elif scenario == "DOUBLE_CHARGE":
            attempts = attempts.filter(status="PAID")
        attempt = attempts.order_by("-pk").first()
        if not attempt:
            raise ValidationError({"attempt_id": "Select a simulated payment on this order."})
        event_id = digest(f"{attempt.pk}:" + (data.get("event_reference") or scenario))
        if scenario == "DOUBLE_CHARGE":
            if attempt.status != "PAID":
                raise Conflict("A double-charge simulation requires a verified first charge.")
            key = "extra:" + event_id
            attempt = order.payment_attempts.filter(idempotency_key=digest(key)).first() or stage_attempt(order, key)
        previous = attempt.events.filter(reference=event_id).first()
        if previous:
            if previous.payload.get("scenario") != scenario:
                raise Conflict("This event identifier belongs to another simulation.")
            return order
    dispatch_order(order)
    gateway = MockGateway()
    try:
        if scenario == "LATE" and attempt.status in {"PENDING", "REVIEW"} and not orders._hold_over(order):
            # First close the original attempt, then deliver success on the same reference.
            expired = gateway.simulate(attempt.provider_reference, "EXPIRED", event_id=digest(event_id + ":expiry"))
            ingest_event(attempt.pk, expired, actor=actor, scenario="EXPIRED")
        envelope = gateway.simulate(
            attempt.provider_reference, "SUCCESS" if scenario == "DOUBLE_CHARGE" else scenario, event_id=event_id,
        )
        return ingest_event(attempt.pk, envelope, actor=actor, scenario="" if scenario == "DUPLICATE" else scenario)
    except GatewayError as error:
        raise Conflict("Simulation unavailable. Check the original attempt before retrying.") from error


def stage_refund(order, attempt, actor, data, returned=None):
    if not orders.mock_payments_enabled() or not allowed(actor, "refund_orders"):
        raise PermissionDenied()
    refund = RefundRecord.objects.create(
        order=order, attempt=attempt, actor=actor, amount=data["amount"], currency=attempt.currency,
        return_record=returned, status="PENDING", reference=data["reference"], evidence=digest(data["evidence"]),
        provider_reference="refund-" + digest(f"{attempt.pk}:" + data["reference"]),
    )
    PaymentJob.objects.create(
        attempt=attempt, key=f"refund:{refund.pk}", kind="REFUND", due_at=timezone.now(), refund=refund,
        simulate_failure=data.get("mock_refund_failure", False),
    )
    orders._audit(actor, "payment.refund_requested", order, {"attempt_id": attempt.pk, "refund_id": refund.pk})
    return refund


def _finish_review(order, attempt, actor, resolution, reference, evidence):
    refunded = resolution == "REFUNDED"
    attempt.status = "REFUNDED" if refunded else "FAILED"
    attempt.reason = "Payment exception resolved."
    attempt.save(update_fields=["status", "reason"])
    _close_issues(attempt, actor, evidence, ["TIMEOUT", "UNRESOLVED", "MISMATCH", "LATE", "DOUBLE_CHARGE"])
    orders._payment_event(attempt, reference, f"RESOLVED_{resolution}", attempt.amount, attempt.currency,
                          {"simulated": attempt.provider == "mock", "resolution": resolution, "evidence_hash": evidence})
    PaymentJob.objects.filter(attempt=attempt, refund=None).update(state="DONE", lease="")
    if order.status == "PENDING" and not order.payment_attempts.exclude(pk=attempt.pk).filter(
        status__in=orders.UNCERTAIN_ATTEMPT_STATES,
    ).exists():
        order.payment_status = "REFUNDED" if refunded else "FAILED"
        if refunded or orders._hold_over(order):
            orders._cancel(order, actor, "Payment exception resolved")
        else:
            orders._save_order(order, "payment_status", actor=actor, reason=attempt.reason)
    orders._audit(actor, "payment.resolve_mock" if attempt.provider == "mock" else "payment.resolve", order, {
        "attempt_id": attempt.pk, "resolution": resolution,
    })


def _resolver(order_id, attempt_id, actor):
    """The simulator needs payment staff in development. A real provider payment needs the owner (Phase 10)."""
    target = PaymentAttempt.objects.filter(pk=attempt_id, order_id=order_id, provider__in=["mock", "payway"]).first()
    provider = target.provider if target else "mock"
    if provider == "mock":
        _guard(actor)
    elif not allowed(actor, "resolve_provider_payments"):
        raise PermissionDenied("Settling a KHQR payment by hand needs the owner's approval.")
    return target, provider


def resolve(order_id, actor, data):
    from .payment_jobs import dispatch_order

    target, provider = _resolver(order_id, data["attempt_id"], actor)
    reference = "resolution-" + digest(data["reference"])
    evidence = digest(data["evidence"])
    # Consult the original reference before a manual unpaid resolution. An unprocessed
    # successful callback must not be silently overridden by a staff note.
    if data["resolution"] == "UNPAID" and target and target.status == "REVIEW":
        try:
            gateway = gateway_for(target.provider)
            if gateway.capabilities.closes:
                gateway.close_payment(target.provider_reference)  # Stop the QR from taking money first.
            result = gateway.verify_status(target.provider_reference, expected=(target.amount, target.currency))
        except (GatewayError, TimeoutError, ConnectionError):
            result = None
        if result and result.status == "SUCCESS":
            raise Conflict("The provider reports a charge. Verify the receipt before resolving this review.")
    with transaction.atomic():
        order = orders._locked_order(order_id)
        attempt = order.payment_attempts.select_for_update().filter(pk=data["attempt_id"], provider=provider).first()
        if not attempt:
            raise ValidationError({"attempt_id": "Select an attempt on this order."})
        if data["resolution"] == "REFUNDED" and not allowed(actor, "refund_orders"):
            raise PermissionDenied()
        previous = attempt.events.filter(reference=reference).first()
        if previous:
            if previous.payload.get("evidence_hash") != evidence or previous.payload["resolution"] != data["resolution"]:
                raise Conflict("Resolution reference already used.")
            return order
        if attempt.status != "REVIEW":
            raise Conflict("Only open payment reviews can be resolved.")
        if bool(attempt.verified_at) != (data["resolution"] == "REFUNDED"):
            raise Conflict("Refund verified receipts only. An unpaid review requires independent evidence.")
        if not attempt.verified_at:
            _finish_review(order, attempt, actor, "UNPAID", reference, evidence)
            return order
        existing = order.refunds.filter(reference=reference).first()
        if existing:
            if existing.attempt_id != attempt.pk or existing.evidence != evidence:
                raise Conflict("Resolution reference already used.")
            return order
        if attempt.refunds.filter(status__in=["PENDING", "COMPLETED"]).exists():
            raise Conflict("A refund is already pending or completed.")
        if provider != "mock":
            # PayWay refunds are manual (owner decision, Phase 10): the owner records the bank refund and its evidence.
            refund = RefundRecord.objects.create(
                order=order, attempt=attempt, actor=actor, amount=attempt.amount, currency=attempt.currency,
                status="COMPLETED", reference=reference, evidence=evidence, completed_at=timezone.now(),
            )
            _finish_review(order, attempt, actor, "REFUNDED", reference, evidence)
            orders._audit(actor, "payment.refund", order, {"refund_id": refund.pk, "evidence_hash": evidence, "manual": True})
            return order
        stage_refund(order, attempt, actor, {**data, "amount": attempt.amount, "reference": reference})
    dispatch_order(order)
    return order


def finish_refund(order, attempt, refund, status):
    if refund.status != "PENDING":
        return
    _close_issues(attempt, refund.actor, refund.evidence, ["REFUND_UNKNOWN"])
    if status == "FAILED":
        refund.status = "FAILED"
        refund.save(update_fields=["status"])
        issue(attempt, "REFUND_FAILED", refund.pk)
        orders._audit(refund.actor, "payment.refund_failed", order, {"refund_id": refund.pk})
        return
    refund.status, refund.completed_at = "COMPLETED", timezone.now()
    refund.save(update_fields=["status", "completed_at"])
    if attempt.status == "REVIEW":
        _finish_review(order, attempt, refund.actor, "REFUNDED", refund.reference, refund.evidence)
    else:
        total = attempt.refunds.filter(status="COMPLETED").aggregate(total=Sum("amount"))["total"] or Decimal(0)
        order.payment_status = "REFUNDED" if total == attempt.amount else "PARTIALLY_REFUNDED"
        orders._save_order(order, "payment_status", actor=refund.actor, reason=f"Verified refund {refund.pk}")
        orders._notice(order, f"PAYMENT_{order.payment_status}")
    orders._audit(refund.actor, "payment.refund", order, {"refund_id": refund.pk, "evidence_hash": refund.evidence})


def notify_payway(raw, signature):
    """A PayWay callback: record it once, then check the status. Returns False when no attempt matches.

    The callback never changes a payment by itself (ADR-0005). A replayed body is recorded once and does nothing else.
    """
    from django.conf import settings

    from .payment_jobs import verify_now
    from .payway import read_callback

    reference = read_callback(raw, signature, settings.SMCS_PAYWAY_CALLBACK_SECRET)
    target = PaymentAttempt.objects.filter(provider="payway", provider_reference=reference).only("pk", "order_id").first()
    if target is None:
        log.warning("payway callback for an unknown tran_id")
        return False
    with transaction.atomic():
        orders._locked_order(target.order_id)
        attempt = PaymentAttempt.objects.select_for_update().get(pk=target.pk)
        _, created = PaymentEvent.objects.get_or_create(
            attempt=attempt, reference="callback-" + hashlib.sha256(raw).hexdigest(),
            defaults={"kind": "NOTIFIED", "payload": {"provider": "payway", "signed": bool(settings.SMCS_PAYWAY_CALLBACK_SECRET)}},
        )
        if not created:
            return True
        PaymentJob.objects.filter(attempt=attempt, refund=None, state="READY").update(kind="VERIFY", due_at=timezone.now())
    verify_now(target.pk)
    return True
