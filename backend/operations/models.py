from django.conf import settings
from django.db import models


class Register(models.Model):
    """A till (D-05, D-08). One shift may be open on it at a time, counted in the register's own currency."""

    name = models.CharField(max_length=80, unique=True)
    currency = models.CharField(max_length=3, choices=[("USD", "USD"), ("KHR", "KHR")])
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name", "id"]

    def __str__(self):
        return self.name


class CashShift(models.Model):
    class Review(models.TextChoices):
        NONE = "", "No difference"
        MANAGER = "MANAGER", "Manager review"
        OWNER = "OWNER", "Owner review"

    cashier = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="cash_shifts")
    # Null only for shifts opened before registers existed (Phase 11); `register` keeps the name as opened.
    till = models.ForeignKey(Register, on_delete=models.PROTECT, null=True, blank=True, related_name="shifts")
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
    # Set when the shift closes (D-08): any count difference needs a manager, above the limit the owner.
    review_level = models.CharField(max_length=8, choices=Review.choices, blank=True, default="")

    class Meta:
        indexes = [models.Index(fields=["cashier", "closed_at"]), models.Index(fields=["till", "closed_at"])]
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


class CashMovement(models.Model):
    """Cash put into or taken out of the drawer outside a sale or refund, with a reason (D-08)."""

    class Kind(models.TextChoices):
        PAID_IN = "PAID_IN", "Paid in"
        PAID_OUT = "PAID_OUT", "Paid out"

    shift = models.ForeignKey(CashShift, on_delete=models.PROTECT, related_name="movements")
    kind = models.CharField(max_length=8, choices=Kind.choices)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    reason = models.CharField(max_length=240)
    # SHA-256 of the client's idempotency key, so a resent request records the movement once.
    key = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["shift", "key"], name="unique_cash_movement_key"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="cash_movement_amount_positive"),
        ]


class StoreProfile(models.Model):
    """Business details printed on receipts. D-16 (legal content) is blocked, so only what the owner enters is shown."""

    name = models.CharField(max_length=120, blank=True)
    address = models.CharField(max_length=300, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    receipt_note = models.CharField(max_length=300, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")

    @classmethod
    def current(cls):
        return cls.objects.filter(pk=1).first() or cls(pk=1)


class DocumentSequence(models.Model):
    """The last number issued per document type. Locked while a number is taken, so numbers never repeat or skip."""

    kind = models.CharField(max_length=20, primary_key=True)
    last_number = models.PositiveBigIntegerField(default=0)


class Receipt(models.Model):
    """One sequential receipt per paid order (D-16 default), issued when payment is verified. Reprints only read it.

    The store details are copied when the receipt is issued, so a later address change never alters a reprint.
    """

    order = models.OneToOneField("commerce.Order", on_delete=models.PROTECT, related_name="receipt")
    number = models.CharField(max_length=20, unique=True)
    issued_at = models.DateTimeField()
    store_name = models.CharField(max_length=120, blank=True)
    store_address = models.CharField(max_length=300, blank=True)
    store_phone = models.CharField(max_length=40, blank=True)
    store_note = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-issued_at", "-id"]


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
