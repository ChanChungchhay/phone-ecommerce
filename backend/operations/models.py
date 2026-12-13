from django.conf import settings
from django.db import models


class CashShift(models.Model):
    cashier = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cash_shifts")
    register = models.CharField(max_length=80)
    currency = models.CharField(max_length=3)
    opening_float = models.DecimalField(max_digits=14, decimal_places=2)
    opened_at = models.DateTimeField(auto_now_add=True)
    closing_count = models.DecimalField(max_digits=14, decimal_places=2, null=True)
    expected_count = models.DecimalField(max_digits=14, decimal_places=2, null=True)
    closed_at = models.DateTimeField(null=True)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="reviewed_shifts")
    reviewed_at = models.DateTimeField(null=True)
    review_note = models.CharField(max_length=240, blank=True)

    class Meta:
        indexes = [models.Index(fields=["cashier", "closed_at"])]
        constraints = [models.CheckConstraint(condition=models.Q(opening_float__gte=0), name="shift_opening_nonnegative")]


class CashEntry(models.Model):
    class Kind(models.TextChoices):
        SALE = "SALE"
        REFUND = "REFUND"

    shift = models.ForeignKey(CashShift, on_delete=models.PROTECT, related_name="entries")
    order = models.ForeignKey("commerce.Order", on_delete=models.PROTECT, related_name="cash_entries")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    reference = models.CharField(max_length=100, blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["order", "kind", "reference"], name="unique_cash_order_event"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="cash_entry_amount_positive"),
        ]


class OrderNotification(models.Model):
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="order_notifications")
    order = models.ForeignKey("commerce.Order", on_delete=models.PROTECT, related_name="notifications")
    status = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)
    read_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["recipient", "order", "status"], name="unique_order_status_notice"),
        ]


class OrderEmailPreference(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="order_email_preference")
    destination_key = models.CharField(max_length=64)
    updated_at = models.DateTimeField(auto_now=True)


class NotificationDelivery(models.Model):
    class Channel(models.TextChoices):
        EMAIL = "EMAIL"
        TELEGRAM = "TELEGRAM"

    class State(models.TextChoices):
        PENDING = "PENDING"
        CLAIMED = "CLAIMED"
        SENDING = "SENDING"
        RETRY = "RETRY"
        DELIVERED = "DELIVERED"
        REVIEW = "REVIEW"
        FAILED = "FAILED"
        SUPPRESSED = "SUPPRESSED"

    order = models.ForeignKey("commerce.Order", on_delete=models.PROTECT, related_name="notification_deliveries")
    event = models.CharField(max_length=40)
    channel = models.CharField(max_length=12, choices=Channel.choices)
    destination_key = models.CharField(max_length=64)
    state = models.CharField(max_length=12, choices=State.choices, default=State.PENDING)
    attempts = models.PositiveSmallIntegerField(default=0)
    available_at = models.DateTimeField()
    claimed_at = models.DateTimeField(null=True)
    completed_at = models.DateTimeField(null=True)
    last_result = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["order", "event", "channel"], name="unique_notification_delivery"),
        ]
        indexes = [models.Index(fields=["state", "available_at"])]


class CourierRemittance(models.Model):
    order = models.OneToOneField("commerce.Order", on_delete=models.PROTECT, related_name="courier_remittance")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reference = models.CharField(max_length=120)
    currency = models.CharField(max_length=3)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    expected_amount = models.DecimalField(max_digits=14, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="remittance_amount_positive")]
