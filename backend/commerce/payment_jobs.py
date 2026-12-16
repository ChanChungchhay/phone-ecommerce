"""Small database outbox. Lease a row, release locks, call the provider, then recheck the lease."""

from datetime import timedelta
from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from . import payments, services
from .gateways import GatewayError, PaymentRequest, PaymentResult, ProviderRejected, RefundRequest, gateway_for
from .models import PaymentAttempt, PaymentHandoff, PaymentJob, RefundRecord
from .stock import run_with_lock_retry

MAX_TRIES = 8
LEASE_SECONDS = 90


PROVIDERS = ("mock", "payway")


def enabled_providers():
    return [provider for provider in PROVIDERS if services.provider_enabled(provider)]


def due_jobs():
    return PaymentJob.objects.filter(
        state__in=["READY", "RUNNING"], due_at__lte=timezone.now(), attempt__provider__in=enabled_providers(),
    ).order_by("due_at", "pk")


def dispatch_order(order):
    # Only the first create/refund call is on the request path. A crash leaves the job durable.
    if not enabled_providers():
        return
    ids = due_jobs().filter(attempt__order=order, kind__in=["CREATE", "REFUND"], tries=0).values_list("pk", flat=True)
    for job_id in list(ids):
        run_job(job_id)
    order.refresh_from_db()


def verify_now(attempt_id, due_only=True):
    """Check one attempt's status at once (after a callback or "I have paid"). The provider call happens outside locks.

    A job another worker is running is left alone. due_only=False also brings forward a check scheduled for later.
    """
    jobs = PaymentJob.objects.filter(
        attempt_id=attempt_id, refund=None, kind="VERIFY", state="READY", attempt__provider__in=enabled_providers(),
    )
    if not due_only:
        jobs.filter(due_at__gt=timezone.now()).update(due_at=timezone.now())
    ids = list(jobs.filter(due_at__lte=timezone.now()).values_list("pk", flat=True))
    return sum(run_job(job_id) for job_id in ids)


def _lifetime(order):
    """Minutes the provider QR may take money: it closes a little before the hold ends (D-21, Q-08)."""
    from .payway import MIN_LIFETIME_MINUTES, VERIFY_GRACE_MINUTES

    if not order.expires_at:
        return None
    remaining = int((order.expires_at - timezone.now()).total_seconds() // 60) - VERIFY_GRACE_MINUTES
    return max(MIN_LIFETIME_MINUTES, remaining)


def _call(job, gateway):
    """Returns (status result or None, customer handoff or None). Never called inside a transaction."""
    attempt = job.attempt
    reference = attempt.provider_reference
    expected = (attempt.amount, attempt.currency)
    if job.kind == "REFUND":
        refund = job.refund
        request = RefundRequest(reference, refund.amount, refund.currency, refund.provider_reference)
        if not gateway.capabilities.refunds:
            return None, None
        result = gateway.refund(request, fail=True) if job.simulate_failure else gateway.refund(request)
        if (result.reference, result.amount, result.currency, result.refund_id) != (
            reference, refund.amount, refund.currency, refund.provider_reference,
        ):
            return None, None
        return result, None
    created = None
    if job.kind == "CREATE":
        # The idempotent reference is stored before sending. A timeout switches to a
        # query of this exact reference, never a new charge.
        order = attempt.order
        request = PaymentRequest(reference, attempt.amount, attempt.currency, order.payment_intent.merchant,
                                 lifetime_minutes=_lifetime(order))
        try:
            created = gateway.create_payment(request)
        except ProviderRejected as refusal:
            # The provider created nothing, so nothing can be paid: a final unpaid result the customer may retry.
            return PaymentResult(reference, attempt.amount, attempt.currency, order.payment_intent.merchant, "FAILED",
                                 payments.digest(f"refused:{reference}:{refusal.code}")), None
    elif gateway.capabilities.closes and attempt.status in services.UNCERTAIN_ATTEMPT_STATES and services._hold_over(attempt.order):
        try:
            gateway.close_payment(reference)  # The hold has ended: stop the QR taking money, then read the final state.
        except (GatewayError, TimeoutError, ConnectionError):
            pass
    try:
        return gateway.verify_status(reference, expected=expected), created.handoff if created else None
    except (GatewayError, TimeoutError, ConnectionError):
        if created is not None:
            return created, created.handoff  # The provider just confirmed a pending QR; check again on the next run.
        raise


def run_job(job_id):
    if not enabled_providers():
        return False
    lease = uuid4().hex
    # No join here. MySQL can split a joined update into a select and a later
    # update, allowing two workers to acquire the same lease.
    claimed = PaymentJob.objects.filter(
        pk=job_id, state__in=["READY", "RUNNING"], due_at__lte=timezone.now(),
    ).update(
        state="RUNNING", lease=lease, due_at=timezone.now() + timedelta(seconds=LEASE_SECONDS),
    )
    if not claimed:
        return False
    job = PaymentJob.objects.select_related("attempt__order__payment_intent", "refund").filter(
        pk=job_id, lease=lease, state="RUNNING",
    ).first()
    if not job:
        return False
    if job.attempt.provider not in enabled_providers():
        PaymentJob.objects.filter(pk=job_id, lease=lease).update(state="REVIEW", lease="")
        return False
    try:
        result, handoff = _call(job, gateway_for(job.attempt.provider))
    except (GatewayError, TimeoutError, ConnectionError):
        result, handoff = None, None
    run_with_lock_retry(lambda: _finish(job, lease, result, handoff))
    return True


@transaction.atomic
def _finish(snapshot, lease, result, handoff=None):
    order = services._locked_order(snapshot.attempt.order_id)
    attempt = PaymentAttempt.objects.select_for_update().get(pk=snapshot.attempt_id)
    if handoff:
        # Keep the QR even if a callback already finished this job: the customer may still need it.
        PaymentHandoff.objects.get_or_create(attempt=attempt, defaults=handoff)
    job = PaymentJob.objects.select_for_update().filter(pk=snapshot.pk, lease=lease, state="RUNNING").first()
    if not job:
        return  # A callback already finalized it, or a newer worker owns this lease.
    job.tries += 1
    job.lease = ""
    job.state = "DONE"
    delay = min(300, 15 * 2 ** min(job.tries - 1, 5))
    job.due_at = timezone.now() + timedelta(seconds=delay)
    exhausted = job.tries >= MAX_TRIES
    if job.kind == "REFUND":
        refund = RefundRecord.objects.select_for_update().get(pk=job.refund_id)
        if result and result.status in {"SUCCESS", "FAILED"}:
            payments.finish_refund(order, attempt, refund, result.status)
        else:
            payments.issue(attempt, "REFUND_UNKNOWN", refund.pk)
            services._audit(None, "payment.refund_uncertain", order, {"refund_id": refund.pk, "try": job.tries})
            job.state = "REVIEW" if exhausted else "READY"
    elif not attempt.verified_at and attempt.status in services.UNCERTAIN_ATTEMPT_STATES:
        job.kind = "VERIFY"
        pending = result and result.status == "PENDING" and payments._matches(order, attempt, result)
        if pending and not services._hold_over(order) and attempt.status == "PENDING":
            # A healthy pending payment gets checked until expiry, irrespective of the configured hold length.
            job.state = "READY"
            if order.expires_at:
                job.due_at = min(order.expires_at, job.due_at)
        else:
            payments.apply_result(order, attempt, result, event_id=f"check-{job.pk}-{lease}", exhausted=exhausted)
            if not attempt.verified_at and attempt.status in services.UNCERTAIN_ATTEMPT_STATES:
                job.state = "REVIEW" if exhausted else "READY"
    job.save(update_fields=["state", "kind", "tries", "due_at", "lease"])


def resume(job_id):
    """Operator recovery after verifying connectivity. Reuse the exact reference and refund key."""
    if not enabled_providers():
        return False
    with transaction.atomic():
        current = PaymentJob.objects.filter(pk=job_id, state="REVIEW", attempt__provider__in=enabled_providers()).first()
        if not current:
            return False
        order = services._locked_order(current.attempt.order_id)
        if not PaymentJob.objects.filter(pk=job_id, state="REVIEW").update(
            state="READY", due_at=timezone.now(), tries=0, lease="",
        ):
            return False
        services._audit(None, "payment.job_resumed", order, {"job_id": job_id, "attempt_id": current.attempt_id})
    run_job(job_id)
    return True


def drain(limit):
    ids = list(due_jobs().values_list("pk", flat=True)[:limit])
    return sum(run_job(pk) for pk in ids)
