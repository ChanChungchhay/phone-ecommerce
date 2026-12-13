import http.client
import json
import re
import smtplib
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMessage, get_connection
from django.core.validators import validate_email
from django.db.models import F
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import NotificationDelivery, OrderEmailPreference


Channel = NotificationDelivery.Channel
State = NotificationDelivery.State
MAX_ATTEMPTS = 5
CLAIM_TIMEOUT = timedelta(minutes=5)
MAX_RETRY_DELAY = 60 * 60
NETWORK_TIMEOUT = 5
CUSTOMER_EVENTS = {
    "PENDING": ("Your order was received.", "យើងបានទទួលការបញ្ជាទិញរបស់អ្នក។"),
    "CONFIRMED": ("Your order was confirmed.", "ការបញ្ជាទិញរបស់អ្នកត្រូវបានបញ្ជាក់។"),
    "PROCESSING": ("We started preparing your order.", "យើងបានចាប់ផ្តើមរៀបចំការបញ្ជាទិញរបស់អ្នក។"),
    "SHIPPED": ("Your order has shipped.", "ការបញ្ជាទិញរបស់អ្នកត្រូវបានដឹកចេញហើយ។"),
    "READY_FOR_PICKUP": ("Your order was marked ready for pickup.", "ការបញ្ជាទិញរបស់អ្នកត្រូវបានសម្គាល់ថារួចរាល់សម្រាប់ការមកទទួល។"),
    "COMPLETED": ("Your order was completed.", "ការបញ្ជាទិញរបស់អ្នកបានបញ្ចប់។"),
    "CANCELLED": ("Your order was cancelled.", "ការបញ្ជាទិញរបស់អ្នកត្រូវបានបោះបង់។"),
    "RETURNED": ("Your shipment was returned to the store.", "ការដឹកជញ្ជូនរបស់អ្នកត្រូវបានបញ្ជូនត្រឡប់ទៅហាង។"),
    "PAYMENT_PAID": ("Payment for your order was recorded.", "ការទូទាត់សម្រាប់ការបញ្ជាទិញរបស់អ្នកត្រូវបានកត់ត្រា។"),
    "PAYMENT_FAILED": ("Payment for your order was unsuccessful.", "ការទូទាត់សម្រាប់ការបញ្ជាទិញរបស់អ្នកមិនបានជោគជ័យ។"),
    "PAYMENT_EXPIRED": ("The payment attempt for your order expired.", "ការព្យាយាមទូទាត់សម្រាប់ការបញ្ជាទិញរបស់អ្នកបានផុតកំណត់។"),
    "PAYMENT_PARTIALLY_REFUNDED": ("A partial refund was recorded for your order.", "ការសងប្រាក់មួយផ្នែកសម្រាប់ការបញ្ជាទិញរបស់អ្នកត្រូវបានកត់ត្រា។"),
    "PAYMENT_REFUNDED": ("A full refund was recorded for your order.", "ការសងប្រាក់ពេញលេញសម្រាប់ការបញ្ជាទិញរបស់អ្នកត្រូវបានកត់ត្រា។"),
}
STAFF_EVENTS = {
    "PENDING": "A new order was submitted.",
    "CONFIRMED": "A new order was confirmed.",
    "READY_FOR_PICKUP": "An order was marked ready for pickup.",
    "RETURNED": "A shipment was returned to the store.",
    "PAYMENT_REVIEW": "A payment exception was flagged for review.",
}


def destination_key(channel, destination):
    return salted_hmac(f"smcs.notification.destination.{channel}", destination, algorithm="sha256").hexdigest()


def order_email(user):
    if user is None or not user.is_active or not user.email:
        return None
    email = user.email.strip().lower()
    try:
        validate_email(email)
    except ValidationError:
        return None
    return email


def _staff_chat():
    if not settings.SMCS_TELEGRAM_NOTIFICATIONS_ENABLED:
        return None
    token = settings.SMCS_TELEGRAM_BOT_TOKEN
    chat = settings.SMCS_TELEGRAM_CHAT_ID
    if not re.fullmatch(r"\d+:[A-Za-z0-9_-]{16,}", token) or not re.fullmatch(r"-?[1-9]\d{0,19}", chat):
        return None
    return chat


def _email_destination(user):
    if not settings.SMCS_EMAIL_NOTIFICATIONS_ENABLED:
        return None
    email = order_email(user)
    if email and OrderEmailPreference.objects.filter(user=user, destination_key=destination_key(Channel.EMAIL, email)).exists():
        return email
    return None


def enqueue_deliveries(order, event):
    destinations = {}
    if event in CUSTOMER_EVENTS and order.customer_id and settings.SMCS_EMAIL_NOTIFICATIONS_ENABLED:
        destinations[Channel.EMAIL] = _email_destination(order.customer)
    if event in STAFF_EVENTS and (order.channel == "ONLINE" or event == "PAYMENT_REVIEW"):
        destinations[Channel.TELEGRAM] = _staff_chat()
    for channel, destination in destinations.items():
        if destination:
            NotificationDelivery.objects.get_or_create(
                order=order, event=event, channel=channel,
                defaults={"destination_key": destination_key(channel, destination), "available_at": timezone.now()},
            )


@dataclass(frozen=True)
class DeliveryResult:
    state: str
    code: str
    retry_after: int = 0


def _smtp_rejection(code):
    if isinstance(code, int) and 400 <= code < 500:
        return DeliveryResult(State.RETRY, "smtp_temporary_rejection")
    return DeliveryResult(State.FAILED, "smtp_rejected")


def send_email(destination, event, language):
    connection = get_connection(fail_silently=False)
    local = language == "km"
    subject = "ព័ត៌មានថ្មីអំពីការបញ្ជាទិញ SMCS" if local else "Your SMCS order update"
    body = CUSTOMER_EVENTS[event][int(local)]
    instruction = "ចូលគណនី SMCS ដើម្បីមើលស្ថានភាពបច្ចុប្បន្ន។" if local else "Sign in to SMCS to view the current status."
    message = EmailMessage(subject, f"{body}\n\n{instruction}", to=[destination], connection=connection)
    try:
        try:
            connection.open()
        except smtplib.SMTPResponseException as error:
            return _smtp_rejection(error.smtp_code)
        except (OSError, smtplib.SMTPException):
            return DeliveryResult(State.RETRY, "smtp_connection_unavailable")

        try:
            if message.send() == 1:
                return DeliveryResult(State.DELIVERED, "smtp_accepted")
            return DeliveryResult(State.REVIEW, "smtp_unconfirmed")
        except smtplib.SMTPRecipientsRefused as error:
            code, _ = error.recipients.get(destination, (None, b""))
            return _smtp_rejection(code)
        except smtplib.SMTPResponseException as error:
            return _smtp_rejection(error.smtp_code)
        except (OSError, smtplib.SMTPException):
            return DeliveryResult(State.REVIEW, "smtp_outcome_unknown")
    finally:
        try:
            connection.close()
        except (OSError, smtplib.SMTPException):
            pass


def send_telegram(destination, event):
    connection = http.client.HTTPSConnection("api.telegram.org", timeout=NETWORK_TIMEOUT)
    try:
        try:
            connection.connect()
        except OSError:
            return DeliveryResult(State.RETRY, "telegram_connection_unavailable")
        body = json.dumps({
            "chat_id": int(destination), "text": f"SMCS. {STAFF_EVENTS[event]} Sign in to SMCS for details.",
            "protect_content": True,
        })
        token = settings.SMCS_TELEGRAM_BOT_TOKEN
        try:
            connection.request("POST", f"/bot{token}/sendMessage", body=body, headers={"Content-Type": "application/json"})
            response = connection.getresponse()
            payload = json.loads(response.read(65536))
        except (OSError, http.client.HTTPException, ValueError):
            return DeliveryResult(State.REVIEW, "telegram_outcome_unknown")
        if not isinstance(payload, dict):
            return DeliveryResult(State.REVIEW, "telegram_unconfirmed")
        result = payload.get("result")
        if response.status == 200 and payload.get("ok") is True and isinstance(result, dict) and isinstance(result.get("message_id"), int):
            return DeliveryResult(State.DELIVERED, "telegram_accepted")
        if response.status == 429 and payload.get("ok") is False:
            parameters = payload.get("parameters")
            seconds = parameters.get("retry_after", 0) if isinstance(parameters, dict) else 0
            if not isinstance(seconds, int) or not 0 <= seconds <= MAX_RETRY_DELAY:
                return DeliveryResult(State.REVIEW, "telegram_retry_interval_unknown")
            return DeliveryResult(State.RETRY, "telegram_rate_limited", retry_after=seconds)
        if 400 <= response.status < 500 and payload.get("ok") is False:
            return DeliveryResult(State.FAILED, "telegram_rejected")
        return DeliveryResult(State.REVIEW, "telegram_unconfirmed")
    finally:
        connection.close()


def _delivery_destination(job):
    if job.channel == Channel.EMAIL:
        destination = _email_destination(job.order.customer)
    else:
        destination = _staff_chat()
    if destination and job.destination_key == destination_key(job.channel, destination):
        return destination
    return None


def _deliver(job, destination):
    if job.channel == Channel.EMAIL:
        return send_email(destination, job.event, job.order.customer.language)
    return send_telegram(destination, job.event)


def _job_claim(job):
    return NotificationDelivery.objects.filter(pk=job.pk, state=job.state, claimed_at=job.claimed_at)


def _finish(job, result):
    now = timezone.now()
    state = result.state
    updates = {"state": state, "last_result": result.code, "claimed_at": None, "completed_at": now}
    if state == State.RETRY:
        if job.attempts >= MAX_ATTEMPTS:
            state = State.FAILED
            updates.update(state=state, last_result="retry_limit_reached")
        else:
            delay = max(30 * 2 ** (job.attempts - 1), result.retry_after)
            updates.update(available_at=now + timedelta(seconds=delay), completed_at=None)
    return state if _job_claim(job).update(**updates) else None


def deliver_queued_notifications(limit=50):
    now = timezone.now()
    counts = Counter()
    stale = NotificationDelivery.objects.filter(claimed_at__lte=now - CLAIM_TIMEOUT)
    stale.filter(state=State.CLAIMED).update(
        state=State.RETRY, claimed_at=None, available_at=now, last_result="unstarted_claim_recovered",
    )
    counts[State.REVIEW] = stale.filter(state=State.SENDING).update(
        state=State.REVIEW, claimed_at=None, completed_at=now, last_result="worker_outcome_unknown",
    )
    waiting = NotificationDelivery.objects.filter(state__in=[State.PENDING, State.RETRY], available_at__lte=now)
    candidates = list(waiting.order_by("available_at", "pk").values_list("pk", flat=True)[:limit])
    for job_id in candidates:
        claim_time = timezone.now()
        claimed = waiting.filter(pk=job_id).update(state=State.CLAIMED, claimed_at=claim_time)
        if not claimed:
            continue
        job = NotificationDelivery.objects.select_related("order__customer").filter(
            pk=job_id, state=State.CLAIMED, claimed_at=claim_time,
        ).first()
        if job is None:
            continue
        destination = _delivery_destination(job)
        if destination:
            started_at = timezone.now()
            if not _job_claim(job).update(state=State.SENDING, claimed_at=started_at, attempts=F("attempts") + 1):
                continue
            job.state = State.SENDING
            job.claimed_at = started_at
            job.attempts += 1
            try:
                result = _deliver(job, destination)
            except Exception:
                result = DeliveryResult(State.REVIEW, "unexpected_transport_outcome")
        else:
            result = DeliveryResult(State.SUPPRESSED, "destination_or_consent_changed")
        if result.code == "telegram_rate_limited" and result.retry_after:
            cooldown = timezone.now() + timedelta(seconds=result.retry_after)
            NotificationDelivery.objects.filter(
                channel=job.channel, destination_key=job.destination_key,
                state__in=[State.PENDING, State.RETRY], available_at__lt=cooldown,
            ).update(available_at=cooldown)
        finished = _finish(job, result)
        if finished:
            counts[finished] += 1
    return counts
