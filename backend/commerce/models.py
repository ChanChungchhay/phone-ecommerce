from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models


class User(AbstractUser):
    class Role(models.TextChoices):
        OWNER = "OWNER", "Owner"
        MANAGER = "MANAGER", "Manager"
        CASHIER = "CASHIER", "Cashier"
        STOCK_KEEPER = "STOCK_KEEPER", "Stock keeper"
        CUSTOMER = "CUSTOMER", "Customer"

    email = models.EmailField(max_length=254, unique=True, null=True, blank=True)
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.CUSTOMER)
    permissions = models.JSONField(default=dict, blank=True)
    language = models.CharField(max_length=2, choices=[("en", "English"), ("km", "Khmer")], default="en")
    phone = models.CharField(max_length=30, blank=True)

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower() if self.email else None
        return super().save(*args, **kwargs)


class Address(models.Model):
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="addresses")
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=30)
    line1 = models.CharField(max_length=240)
    city = models.CharField(max_length=160)
    label = models.CharField(max_length=60, blank=True)


class Brand(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=100, unique=True)

    def __str__(self):
        return self.name


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    name_km = models.CharField(max_length=100, blank=True)
    slug = models.SlugField(max_length=100, unique=True)

    class Meta:
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class SpecDefinition(models.Model):
    """A specification the catalog may record, with bilingual labels. Product values are keyed by `key`.

    A value of null means "not stated" and is shown as such; a missing key means the spec was not entered.
    """

    class Kind(models.TextChoices):
        TEXT = "TEXT", "Text"
        NUMBER = "NUMBER", "Number"
        BOOLEAN = "BOOLEAN", "Yes or no"

    key = models.CharField(max_length=40, unique=True, validators=[RegexValidator(r"^[a-z][a-z0-9_]*$", "Use lowercase letters, digits and _.")])
    label = models.CharField(max_length=80)
    label_km = models.CharField(max_length=80, blank=True)
    kind = models.CharField(max_length=8, choices=Kind.choices, default=Kind.TEXT)
    unit = models.CharField(max_length=20, blank=True)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "key"]

    def __str__(self):
        return self.key


class Product(models.Model):
    title = models.CharField(max_length=180)
    title_km = models.CharField(max_length=180, blank=True)
    slug = models.SlugField(max_length=180, unique=True)
    brand = models.ForeignKey(Brand, on_delete=models.PROTECT, related_name="products")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    description = models.TextField(blank=True)
    description_km = models.TextField(blank=True)
    specifications = models.JSONField(default=dict, blank=True)
    images = models.JSONField(default=list, blank=True)
    compatible_products = models.ManyToManyField("self", symmetrical=False, blank=True)
    feature = models.CharField(max_length=60, blank=True)
    published = models.BooleanField(default=False, db_index=True)
    # Archived products keep their history (orders, stock) but are never shown or sold again until restored.
    archived_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(archived_at__isnull=True) | models.Q(published=False), name="product_archived_unpublished"),
        ]

    def __str__(self):
        return self.title


class Variant(models.Model):
    class Condition(models.TextChoices):
        NEW = "NEW", "New"
        USED = "USED", "Pre-owned"

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="variants")
    sku = models.CharField(max_length=80, unique=True)
    # Phase 11: the printed product barcode (EAN/UPC or the store's own), scanned at the POS. Null when none.
    barcode = models.CharField(max_length=64, unique=True, null=True, blank=True)
    name = models.CharField(max_length=160)
    storage = models.CharField(max_length=40, blank=True)
    ram = models.CharField(max_length=40, blank=True)
    color = models.CharField(max_length=60, blank=True)
    condition = models.CharField(max_length=8, choices=Condition.choices, default=Condition.NEW)
    price = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(0)])
    cost = models.DecimalField(max_digits=14, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    currency = models.CharField(max_length=3, default="USD")
    warranty_months = models.PositiveSmallIntegerField(default=0)
    warranty_terms = models.TextField(blank=True)
    track_serial = models.BooleanField(default=False)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(price__gte=0), name="variant_price_nonnegative"),
            models.CheckConstraint(condition=models.Q(cost__gte=0), name="variant_cost_nonnegative"),
            # One variant per configuration of a product (AT-BR06-1). Used phones are listed per unit (D-31), not per variant.
            models.UniqueConstraint(fields=["product", "condition", "storage", "ram", "color"], name="variant_attributes_unique"),
        ]

    def __str__(self):
        return self.sku


class Location(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=100)

    def __str__(self):
        return self.name


class Inventory(models.Model):
    variant = models.ForeignKey(Variant, on_delete=models.PROTECT, related_name="inventory")
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    on_hand = models.PositiveIntegerField(default=0)
    reserved = models.PositiveIntegerField(default=0)
    # Sellable stock is on_hand (reserved is part of it). quarantined is non-sellable custody of
    # quantity-tracked items; serialized custody is the status of each DeviceUnit. Change these
    # numbers only through commerce.stock.apply_movement.
    quarantined = models.PositiveIntegerField(default=0)
    low_stock_threshold = models.PositiveIntegerField(default=3)
    # D-18: moving weighted average purchase cost of quantity-tracked stock, in the variant's
    # currency. Null until the first receipt; the catalog cost is used until then.
    average_cost = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["variant", "location"], name="unique_variant_stock"),
            models.CheckConstraint(condition=models.Q(reserved__lte=models.F("on_hand")), name="reserved_within_stock"),
            models.CheckConstraint(
                condition=models.Q(average_cost__isnull=True) | models.Q(average_cost__gte=0), name="average_cost_nonnegative",
            ),
        ]

    @property
    def available(self):
        return self.on_hand - self.reserved


class Order(models.Model):
    class Channel(models.TextChoices):
        ONLINE = "ONLINE", "Online"
        POS = "POS", "Point of sale"

    number = models.CharField(max_length=48, unique=True)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="orders")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_orders")
    status = models.CharField(max_length=24, default="PENDING")
    payment_status = models.CharField(max_length=24, default="UNPAID")
    fulfillment_status = models.CharField(max_length=24, default="UNFULFILLED")
    fulfillment_method = models.CharField(max_length=16)
    payment_method = models.CharField(max_length=16)
    currency = models.CharField(max_length=3)
    exchange_rate = models.DecimalField(max_digits=15, decimal_places=6, null=True, blank=True)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2)
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    shipping = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=14, decimal_places=2)
    # D-15 is blocked: no tax is charged until the accountant confirms the rules, so this stays zero.
    tax = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    # Delivery snapshot (Phase 08): the zone chosen and its name at order time. The fee is `shipping`.
    delivery_zone = models.ForeignKey("DeliveryZone", on_delete=models.PROTECT, null=True, blank=True, related_name="orders")
    delivery_zone_name = models.CharField(max_length=80, blank=True)
    idempotency_key = models.CharField(max_length=120)
    request_hash = models.CharField(max_length=64)
    pickup_code = models.CharField(max_length=60, blank=True)
    contact = models.JSONField(default=dict, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    fulfilled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["actor", "channel", "idempotency_key"], name="unique_order_request"),
            models.CheckConstraint(condition=models.Q(total__gte=0), name="order_total_nonnegative"),
        ]
        indexes = [models.Index(fields=["channel", "created_at"]), models.Index(fields=["status", "expires_at"])]

    TRACKED_STATES = ("status", "payment_status", "fulfillment_status")

    @classmethod
    def from_db(cls, db, field_names, values):
        order = super().from_db(db, field_names, values)
        # The states as loaded, so a save can record what changed (OrderStatusChange).
        order.saved_states = {field: getattr(order, field) for field in cls.TRACKED_STATES if field in order.__dict__}
        return order


class OrderLine(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="lines")
    variant = models.ForeignKey(Variant, on_delete=models.PROTECT, related_name="order_lines")
    name = models.CharField(max_length=240)
    sku = models.CharField(max_length=80)
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=14, decimal_places=2)
    unit_cost = models.DecimalField(max_digits=14, decimal_places=2)
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    warranty_months = models.PositiveSmallIntegerField(default=0)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(quantity__gt=0), name="order_line_positive_qty")]


class DeviceUnit(models.Model):
    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        RESERVED = "RESERVED", "Reserved"
        SOLD = "SOLD", "Sold"
        QUARANTINED = "QUARANTINED", "Quarantined"
        DAMAGED = "DAMAGED", "Damaged"
        MISSING = "MISSING", "Missing"

    variant = models.ForeignKey(Variant, on_delete=models.PROTECT, related_name="units")
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    serial_number = models.CharField(max_length=100, unique=True)
    imeis = models.JSONField(default=list, blank=True)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.AVAILABLE)
    condition_grade = models.CharField(max_length=30, blank=True)
    battery_health = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(100)])
    inspection = models.JSONField(default=dict, blank=True)
    history = models.TextField(blank=True)
    images = models.JSONField(default=list, blank=True)
    warranty_months = models.PositiveSmallIntegerField(null=True, blank=True)
    warranty_terms = models.TextField(blank=True)
    # D-18: what this device cost on its purchase receipt. Null for devices recorded before
    # Phase 06 or without a receipt; the catalog cost is used for those.
    unit_cost = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0)])
    reserved_line = models.ForeignKey(OrderLine, on_delete=models.PROTECT, null=True, blank=True, related_name="reserved_units")
    sold_line = models.ForeignKey(OrderLine, on_delete=models.PROTECT, null=True, blank=True, related_name="sold_units")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["variant", "location", "status"])]


class DeviceIdentifier(models.Model):
    unit = models.ForeignKey(DeviceUnit, on_delete=models.PROTECT, related_name="identifiers")
    kind = models.CharField(max_length=12)
    value = models.CharField(max_length=100, unique=True)


class AppendOnlyError(RuntimeError):
    """Raised when code tries to change or delete an append-only row (stock movements, exchange rates)."""


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise AppendOnlyError(f"{self.model.__name__} rows are append-only.")

    def delete(self):
        raise AppendOnlyError(f"{self.model.__name__} rows are append-only.")


class StockMovement(models.Model):
    """One immutable line of the stock ledger, written by commerce.stock.apply_movement."""

    objects = AppendOnlyQuerySet.as_manager()

    variant = models.ForeignKey(Variant, on_delete=models.PROTECT, related_name="movements")
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    kind = models.CharField(max_length=30)
    quantity = models.IntegerField()
    before_on_hand = models.PositiveIntegerField()
    after_on_hand = models.PositiveIntegerField()
    before_reserved = models.PositiveIntegerField()
    after_reserved = models.PositiveIntegerField()
    # Null on movements written before Phase 06, which did not record custody.
    before_quarantined = models.PositiveIntegerField(null=True, blank=True)
    after_quarantined = models.PositiveIntegerField(null=True, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    reference = models.CharField(max_length=120)
    reason = models.CharField(max_length=240)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["variant", "location", "id"], name="movement_balance_idx")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AppendOnlyError("Stock movements are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError("Stock movements are append-only.")


class PaymentSnapshot(models.Model):
    """Keep the original obligation, events and statement evidence intact."""

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AppendOnlyError(f"{type(self).__name__} rows are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError(f"{type(self).__name__} rows are append-only.")


class PaymentIntent(PaymentSnapshot):
    """One checkout obligation. Attempts share the order and its original stock reservation."""

    order = models.OneToOneField(Order, on_delete=models.PROTECT, related_name="payment_intent")
    reservation_reference = models.CharField(max_length=48, unique=True)
    method = models.CharField(max_length=16)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3)
    merchant = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class PaymentAttempt(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="payment_attempts")
    method = models.CharField(max_length=16)
    status = models.CharField(max_length=24, default="PENDING")
    currency = models.CharField(max_length=3)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    provider = models.CharField(max_length=32)
    provider_reference = models.CharField(max_length=120, null=True, blank=True)
    idempotency_key = models.CharField(max_length=64, null=True, blank=True)
    retry_of = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True)
    reason = models.CharField(max_length=240, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider", "provider_reference"], name="unique_provider_payment"),
            models.UniqueConstraint(fields=["order", "idempotency_key"], name="unique_attempt_request"),
        ]


class PaymentEvent(PaymentSnapshot):
    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.PROTECT, related_name="events")
    reference = models.CharField(max_length=120)
    kind = models.CharField(max_length=24)
    amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["attempt", "reference"], name="unique_payment_event")]


class ReturnRecord(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="returns")
    line = models.ForeignKey(OrderLine, on_delete=models.PROTECT, related_name="returns")
    quantity = models.PositiveIntegerField()
    status = models.CharField(max_length=24)
    reason = models.CharField(max_length=240)
    disposition = models.CharField(max_length=24)
    reference = models.CharField(max_length=120)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    unit = models.ForeignKey(DeviceUnit, on_delete=models.PROTECT, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["order", "reference"], name="unique_return_request")]


class RefundRecord(models.Model):
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="refunds")
    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.PROTECT, related_name="refunds")
    return_record = models.ForeignKey(ReturnRecord, on_delete=models.PROTECT, null=True, blank=True, related_name="refunds")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=24)
    reference = models.CharField(max_length=120)
    provider_reference = models.CharField(max_length=120, unique=True, null=True, blank=True)
    evidence = models.CharField(max_length=64, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["order", "reference"], name="unique_refund_request"),
            models.CheckConstraint(condition=models.Q(amount__gt=0), name="refund_amount_positive"),
        ]


class PaymentException(models.Model):
    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.PROTECT, related_name="exceptions")
    key = models.CharField(max_length=64, unique=True)
    kind = models.CharField(max_length=32)
    reason = models.CharField(max_length=240)
    status = models.CharField(max_length=12, default="OPEN", db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True)
    evidence = models.CharField(max_length=64, blank=True)


class SettlementRecord(PaymentSnapshot):
    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.PROTECT, related_name="settlements")
    refund = models.ForeignKey(RefundRecord, on_delete=models.PROTECT, null=True, blank=True, related_name="settlements")
    kind = models.CharField(max_length=16)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3)
    reference = models.CharField(max_length=120, unique=True)
    evidence = models.CharField(max_length=64)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    business_date = models.DateField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(amount__gt=0), name="settlement_positive")]


class PaymentJob(models.Model):
    """Transactional outbox. The same row advances from create to verification."""

    attempt = models.ForeignKey(PaymentAttempt, on_delete=models.PROTECT, related_name="jobs")
    refund = models.OneToOneField(RefundRecord, on_delete=models.PROTECT, null=True, blank=True, related_name="job")
    key = models.CharField(max_length=80, unique=True)
    kind = models.CharField(max_length=12)
    state = models.CharField(max_length=12, default="READY")
    tries = models.PositiveIntegerField(default=0)
    due_at = models.DateTimeField()
    lease = models.CharField(max_length=32, blank=True)
    simulate_failure = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["state", "due_at"])]


class PaymentHandoff(models.Model):
    """What the customer needs to pay one provider attempt (Phase 10). Never proof of payment.

    The QR image is served on its own route so order polling does not resend it.
    """

    attempt = models.OneToOneField(PaymentAttempt, on_delete=models.PROTECT, related_name="handoff")
    qr_string = models.TextField()
    qr_image = models.TextField(blank=True, help_text="Base64 PNG from the provider; empty when it sent none.")
    deeplink = models.CharField(max_length=2048, blank=True)
    expires_at = models.DateTimeField(help_text="When the provider stops accepting payment for this QR.")
    created_at = models.DateTimeField(auto_now_add=True)


class MockTransaction(models.Model):
    """Isolated simulated provider ledger. Never use an order or attempt as provider truth."""

    reference = models.CharField(max_length=120, unique=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3)
    merchant = models.CharField(max_length=64)
    status = models.CharField(max_length=24)
    event_id = models.CharField(max_length=64)
    refunds = models.JSONField(default=dict, blank=True)
    events = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class WarrantyRecord(models.Model):
    unit = models.ForeignKey(DeviceUnit, on_delete=models.PROTECT, related_name="warranties")
    line = models.ForeignKey(OrderLine, on_delete=models.PROTECT, related_name="warranties")
    starts_at = models.DateField()
    ends_at = models.DateField()
    terms = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["unit", "line"], name="unique_device_sale_warranty")]


class AuditEvent(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True)
    action = models.CharField(max_length=90)
    target = models.CharField(max_length=160)
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["action", "created_at"]), models.Index(fields=["target", "created_at"])]


class Supplier(models.Model):
    name = models.CharField(max_length=120, unique=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class PurchaseOrder(models.Model):
    number = models.CharField(max_length=48, unique=True)
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchase_orders")
    location = models.ForeignKey(Location, on_delete=models.PROTECT)
    status = models.CharField(max_length=24, default="OPEN")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class PurchaseLine(models.Model):
    purchase = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="lines")
    variant = models.ForeignKey(Variant, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    received = models.PositiveIntegerField(default=0)
    unit_cost = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["purchase", "variant"], name="unique_purchase_variant"),
            models.CheckConstraint(condition=models.Q(received__lte=models.F("quantity")), name="purchase_receipt_within_quantity"),
        ]


class PurchaseReceipt(models.Model):
    purchase = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="receipts")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reference = models.CharField(max_length=100)
    signature = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["purchase", "reference"], name="unique_purchase_receipt")]


class ReceiptLine(models.Model):
    receipt = models.ForeignKey(PurchaseReceipt, on_delete=models.PROTECT, related_name="lines")
    purchase_line = models.ForeignKey(PurchaseLine, on_delete=models.PROTECT)
    accepted = models.PositiveIntegerField()
    rejected = models.PositiveIntegerField()
    units = models.ManyToManyField(DeviceUnit, blank=True)


class StockAdjustment(models.Model):
    inventory = models.ForeignKey(Inventory, on_delete=models.PROTECT, related_name="adjustments")
    observed_available = models.PositiveIntegerField()
    counted_available = models.PositiveIntegerField()
    reason = models.CharField(max_length=240)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="stock_requests")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="approved_stock_requests")
    status = models.CharField(max_length=16, default="PENDING")
    # Client reference that makes a repeated request return the first one instead of a copy.
    reference = models.CharField(max_length=120)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["inventory", "requested_by", "reference"], name="unique_stock_adjustment_request"),
        ]


class StockAction(models.Model):
    """A custody move outside a sale or receipt: quarantine, restock or write-off."""

    class Kind(models.TextChoices):
        QUARANTINE = "QUARANTINE", "Move to quarantine"
        RESTOCK = "RESTOCK", "Return to sellable stock"
        WRITE_OFF = "WRITE_OFF", "Write off"

    inventory = models.ForeignKey(Inventory, on_delete=models.PROTECT, related_name="actions")
    unit = models.ForeignKey(DeviceUnit, on_delete=models.PROTECT, null=True, blank=True, related_name="stock_actions")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    quantity = models.PositiveIntegerField()
    reason = models.CharField(max_length=240)
    reference = models.CharField(max_length=120)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="stock_actions")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["inventory", "reference"], name="unique_stock_action_reference"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="stock_action_positive_quantity"),
        ]


class SerializedStockCount(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Rejected"

    inventory = models.ForeignKey(Inventory, on_delete=models.PROTECT, related_name="serialized_counts")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="serialized_count_requests")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="reviewed_serialized_counts")
    reference = models.CharField(max_length=120)
    snapshot_token = models.CharField(max_length=64)
    snapshot = models.JSONField()
    observed_unit_ids = models.JSONField()
    reason = models.CharField(max_length=240)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["inventory", "requested_by", "reference"], name="unique_serial_count_request"),
        ]


class ExchangeRate(models.Model):
    """Owner-entered riel per US dollar (D-12), used only for labelled display estimates.

    Rows are never changed or deleted: a new rate is a new row, so the history shows which rate a
    customer saw at any moment. The current rate is the latest one whose effective time has passed.
    """

    objects = AppendOnlyQuerySet.as_manager()

    rate = models.DecimalField(max_digits=12, decimal_places=4)
    effective_from = models.DateTimeField(db_index=True)
    note = models.CharField(max_length=240, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-effective_from", "-id"]
        constraints = [models.CheckConstraint(condition=models.Q(rate__gt=0), name="exchange_rate_positive")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AppendOnlyError("ExchangeRate rows are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError("ExchangeRate rows are append-only.")


class WishlistItem(models.Model):
    """A product a signed-in person saved. Visitors keep their list in the browser until they sign in."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="wishlist_items")
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [models.UniqueConstraint(fields=["user", "product"], name="unique_wishlist_product")]


class DeliveryZone(models.Model):
    """Where the store delivers and what it charges (D-23, D-24). Orders keep their own fee snapshot.

    A zone has a fee in each currency, so an order in riel is never charged a converted dollar fee
    (D-10, D-12). `demo_fee` marks the placeholder fees until the owner enters real ones.
    """

    code = models.SlugField(max_length=32, unique=True)
    name = models.CharField(max_length=80, unique=True)
    name_km = models.CharField(max_length=80, blank=True)
    fee_usd = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(0)])
    fee_khr = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(0)])
    cod_allowed = models.BooleanField(default=False)
    active = models.BooleanField(default=True)
    demo_fee = models.BooleanField(default=False)
    position = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(fee_usd__gte=0, fee_khr__gte=0), name="delivery_fee_nonnegative"),
        ]

    def fee(self, currency):
        return self.fee_khr if currency == "KHR" else self.fee_usd

    def __str__(self):
        return self.name


class Cart(models.Model):
    """A signed-in shopper's bag. It never reserves stock; checkout does (BR-13, AT-BR13-1)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cart")
    updated_at = models.DateTimeField(auto_now=True)


class CartItem(models.Model):
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items")
    variant = models.ForeignKey(Variant, on_delete=models.CASCADE, related_name="+")
    # A chosen pre-owned device, or none for "any device of this variant".
    unit = models.ForeignKey("DeviceUnit", on_delete=models.CASCADE, null=True, blank=True, related_name="+")
    # The unit's id, or 0. MySQL has no partial unique indexes, so uniqueness uses this column.
    slot = models.PositiveIntegerField(default=0)
    quantity = models.PositiveSmallIntegerField()
    # The price the shopper saw when adding, so the bag can say when it changed.
    price_seen = models.DecimalField(max_digits=14, decimal_places=2)
    currency_seen = models.CharField(max_length=3)
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["added_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["cart", "variant", "slot"], name="unique_cart_line"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="cart_quantity_positive"),
        ]


class OrderStatusChange(models.Model):
    """One change of an order's status, payment status or fulfillment status. Append-only (state-machines.md)."""

    class Actor(models.TextChoices):
        CUSTOMER = "CUSTOMER", "Customer"
        STAFF = "STAFF", "Staff"
        SYSTEM = "SYSTEM", "System"

    objects = AppendOnlyQuerySet.as_manager()

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="status_changes")
    field = models.CharField(max_length=20)
    from_status = models.CharField(max_length=24, blank=True)
    to_status = models.CharField(max_length=24)
    actor_type = models.CharField(max_length=8, choices=Actor.choices)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    reason = models.CharField(max_length=240, blank=True)
    occurred_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["occurred_at", "id"]
        indexes = [models.Index(fields=["order", "occurred_at"], name="order_history_idx")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise AppendOnlyError("OrderStatusChange rows are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise AppendOnlyError("OrderStatusChange rows are append-only.")
