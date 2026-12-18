import base64
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import generics, serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle, UserRateThrottle
from rest_framework.views import APIView

from .access import allowed
from .models import Order, OrderLine, PaymentAttempt, RefundRecord, ReturnRecord, WarrantyRecord
from .payments import SCENARIOS, balances, may_retry
from .stock import run_with_lock_retry
from .services import (
    CUSTOMER_CANCELLABLE, KHQR_METHODS, METHOD_PROVIDER, STAFF_CANCELLABLE, UNCERTAIN_ATTEMPT_STATES, Conflict, checkout,
    mock_payments_enabled, order_action, provider_enabled, record_mock_payment, resolve_mock_payment, retry_mock_payment,
)

# The payment choices a shopper has online. The bag quote uses the same list; the API schema names it once.
# KHQR is the configured provider (ABA PayWay, Phase 10); KHQR_MOCK the development simulator. The service
# refuses whichever one is not enabled.
ONLINE_PAYMENT_METHODS = ["KHQR", "KHQR_MOCK", "COD", "PICKUP"]


def _money(**kwargs):
    return serializers.DecimalField(max_digits=14, decimal_places=2, **kwargs)


class CartLineSerializer(serializers.Serializer):
    variant_id = serializers.IntegerField(min_value=1)
    quantity = serializers.IntegerField(min_value=1, max_value=500)
    unit_id = serializers.IntegerField(min_value=1, required=False)

    def validate(self, attrs):
        if "unit_id" in attrs and attrs["quantity"] != 1:
            raise serializers.ValidationError({"quantity": "Select quantity one for a specific device."})
        return attrs


class CheckoutSerializer(serializers.Serializer):
    items = CartLineSerializer(many=True, allow_empty=False, max_length=100)
    expected_total = _money(min_value=Decimal("0"))
    idempotency_key = serializers.CharField(max_length=120)
    name = serializers.CharField(max_length=120, required=False, allow_blank=True)
    phone = serializers.RegexField(regex=r"^\+?\d[\d ().-]+$", max_length=30, required=False, allow_blank=True)

    def validate_phone(self, value):
        if value and not 6 <= sum(character.isdecimal() for character in value) <= 15:
            raise serializers.ValidationError("Enter a valid contact phone number.")
        return value


class OnlineCheckoutSerializer(CheckoutSerializer):
    payment_method = serializers.ChoiceField(choices=ONLINE_PAYMENT_METHODS)
    fulfillment = serializers.ChoiceField(choices=["DELIVERY", "PICKUP"])
    address = serializers.CharField(max_length=500, required=False, allow_blank=True)
    zone = serializers.IntegerField(min_value=1, required=False, allow_null=True, help_text="Delivery area; required for delivery.")

    def validate(self, attrs):
        if not attrs.get("name") or not attrs.get("phone"):
            raise serializers.ValidationError("Enter a contact name and phone number.")
        if attrs["fulfillment"] == "DELIVERY":
            if not attrs.get("address", "").strip():
                raise serializers.ValidationError({"address": "Enter a delivery address."})
            if not attrs.get("zone"):
                raise serializers.ValidationError({"zone": "Choose a delivery area."})
            if attrs["payment_method"] == "PICKUP":
                raise serializers.ValidationError({"payment_method": "Pay at pickup requires store pickup."})
        elif attrs["payment_method"] == "COD":
            raise serializers.ValidationError({"payment_method": "Cash on delivery requires delivery."})
        return attrs


class POSCheckoutSerializer(CheckoutSerializer):
    # KHQR is the configured provider (ABA PayWay, Phase 10), KHQR_MOCK the simulator; the service refuses a disabled one.
    payment_method = serializers.ChoiceField(choices=["CASH", "KHQR", "KHQR_MOCK"])
    cash_received = _money(required=False, min_value=Decimal("0"))
    discount = _money(required=False, min_value=Decimal("0"))
    discount_reason = serializers.CharField(max_length=240, required=False)

    def validate(self, attrs):
        if attrs["payment_method"] == "CASH" and "cash_received" not in attrs:
            raise serializers.ValidationError({"cash_received": "Enter the amount tendered."})
        if attrs["payment_method"] in KHQR_METHODS and "cash_received" in attrs:
            raise serializers.ValidationError({"cash_received": "Cash tender applies only to cash sales."})
        attrs["fulfillment"] = "IN_STORE"
        return attrs


class ActionSerializer(serializers.Serializer):
    mock_refund_failure = serializers.BooleanField(required=False)
    action = serializers.ChoiceField(choices=["advance", "fulfill", "cancel", "collect", "return", "refund"])
    target_status = serializers.ChoiceField(choices=["PROCESSING", "SHIPPED", "READY_FOR_PICKUP"], required=False)
    pickup_code = serializers.CharField(max_length=60, required=False)
    cash_received = _money(required=False, min_value=Decimal("0"))
    evidence = serializers.CharField(max_length=120, required=False)
    reason = serializers.CharField(max_length=240, required=False)
    reference = serializers.CharField(max_length=120, required=False)
    line_id = serializers.IntegerField(min_value=1, required=False)
    quantity = serializers.IntegerField(min_value=1, max_value=500, required=False)
    unit_id = serializers.IntegerField(min_value=1, required=False)
    disposition = serializers.ChoiceField(choices=["RESTOCK", "QUARANTINE", "REJECTED"], required=False)
    return_id = serializers.IntegerField(min_value=1, required=False)
    amount = _money(required=False, min_value=Decimal("0.01"))

    def validate(self, attrs):
        required = {
            "advance": ("target_status",),
            "return": ("line_id", "quantity", "reason", "disposition", "reference"),
            "refund": ("amount", "reference"),
        }.get(attrs["action"], ())
        errors = {name: "This field is required for this action." for name in required if name not in attrs}
        if errors:
            raise serializers.ValidationError(errors)
        return attrs


class MockPaymentSerializer(serializers.Serializer):
    order_id = serializers.IntegerField(min_value=1)
    attempt_id = serializers.IntegerField(min_value=1, required=False)
    outcome = serializers.ChoiceField(choices=SCENARIOS)
    event_reference = serializers.CharField(max_length=120, required=False)

    def validate(self, attrs):
        if set(self.initial_data) - self.fields.keys():
            raise serializers.ValidationError("Only a simulation scenario can be submitted.")
        return attrs


class RetrySerializer(serializers.Serializer):
    attempt_id = serializers.IntegerField(min_value=1)
    idempotency_key = serializers.CharField(max_length=120)


class MockResolutionSerializer(serializers.Serializer):
    mock_refund_failure = serializers.BooleanField(required=False)
    order_id = serializers.IntegerField(min_value=1)
    attempt_id = serializers.IntegerField(min_value=1)
    resolution = serializers.ChoiceField(choices=["UNPAID", "REFUNDED"])
    reference = serializers.CharField(max_length=120)
    evidence = serializers.CharField(max_length=120)


class WarrantySerializer(serializers.ModelSerializer):
    class Meta:
        model = WarrantyRecord
        fields = ["id", "starts_at", "ends_at", "terms"]


class AllocatedUnitSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    serial = serializers.CharField(source="serial_number")
    status = serializers.CharField()


class LineSerializer(serializers.ModelSerializer):
    warranty = WarrantySerializer(source="warranties", many=True)
    warranty_end = serializers.SerializerMethodField()
    subtotal = serializers.SerializerMethodField()
    variant_id = serializers.IntegerField()
    units = serializers.SerializerMethodField()

    class Meta:
        model = OrderLine
        fields = [
            "id", "variant_id", "name", "sku", "quantity", "unit_price", "subtotal", "discount",
            "warranty_months", "warranty", "warranty_end", "units",
        ]

    def get_subtotal(self, line) -> str:
        return str(line.unit_price * line.quantity - line.discount)

    def get_warranty_end(self, line) -> date | None:
        end_dates = {warranty.ends_at for warranty in line.warranties.all()}
        return end_dates.pop() if len(end_dates) == 1 else None

    @extend_schema_field(AllocatedUnitSerializer(many=True))
    def get_units(self, line) -> list[dict]:
        request = self.context.get("request")
        if not request or not (allowed(request.user, "manage_returns") or allowed(request.user, "create_pos")):
            return []
        units = [*line.reserved_units.all(), *line.sold_units.all()]
        return AllocatedUnitSerializer(units, many=True).data


class AttemptSerializer(serializers.ModelSerializer):
    cash_received = serializers.SerializerMethodField()
    change = serializers.SerializerMethodField()

    class Meta:
        model = PaymentAttempt
        fields = [
            "id", "method", "status", "amount", "currency", "provider", "provider_reference",
            "reason", "verified_at", "cash_received", "change",
        ]

    def _cash_detail(self, attempt, key):
        for event in attempt.events.all():
            if event.kind == "COLLECTION":
                return event.payload.get(key)
        return None

    def get_cash_received(self, attempt) -> str | None:
        return self._cash_detail(attempt, "cash_received")

    def get_change(self, attempt) -> str | None:
        return self._cash_detail(attempt, "change")


class ReturnSerializer(serializers.ModelSerializer):
    line_id = serializers.IntegerField()
    unit_id = serializers.IntegerField(allow_null=True)

    class Meta:
        model = ReturnRecord
        fields = ["id", "line_id", "unit_id", "quantity", "status", "reason", "disposition", "reference", "created_at"]


class RefundSerializer(serializers.ModelSerializer):
    return_id = serializers.IntegerField(source="return_record_id", allow_null=True)

    class Meta:
        model = RefundRecord
        fields = ["id", "return_id", "amount", "currency", "status", "reference", "created_at"]


class PaymentBalanceSerializer(serializers.Serializer):
    currency = serializers.CharField()
    captured = serializers.DecimalField(max_digits=28, decimal_places=2)
    refunded = serializers.DecimalField(max_digits=28, decimal_places=2)
    net = serializers.DecimalField(max_digits=28, decimal_places=2)


class PaymentHandoffSerializer(serializers.Serializer):
    attempt_id = serializers.IntegerField()
    has_qr_image = serializers.BooleanField(help_text="Fetch the image from orders/{id}/payments/qr/.")
    deeplink = serializers.CharField(help_text="Opens ABA Mobile on the same phone; empty when the provider sent none.")
    expires_at = serializers.DateTimeField(help_text="When the provider stops accepting payment for this QR.")
    sandbox = serializers.BooleanField(help_text="A sandbox QR moves no real money.")


def _pending_handoff(order):
    """The open provider QR the customer can still pay, if any. Never shown for review or after a result."""
    if order.status != "PENDING" or order.payment_status != "PENDING":
        return None
    pending = [a for a in order.payment_attempts.all() if a.status == "PENDING" and a.provider != "mock"]
    if not pending:
        return None
    attempt = max(pending, key=lambda a: a.pk)
    return getattr(attempt, "handoff", None)


class OrderSerializer(serializers.ModelSerializer):
    items = LineSerializer(source="lines", many=True)
    payments = AttemptSerializer(source="payment_attempts", many=True)
    returns = ReturnSerializer(many=True)
    refunds = RefundSerializer(many=True)
    pickup_code = serializers.SerializerMethodField()
    receipt_number = serializers.SerializerMethodField()
    can_cancel = serializers.SerializerMethodField()
    server_time = serializers.SerializerMethodField()
    mock_enabled = serializers.SerializerMethodField()
    can_retry_payment = serializers.SerializerMethodField()
    payment_balances = serializers.SerializerMethodField()
    payment_handoff = serializers.SerializerMethodField()
    khqr_enabled = serializers.SerializerMethodField()
    payment_sandbox = serializers.SerializerMethodField()
    amount_due = serializers.SerializerMethodField()

    def get_amount_due(self, order) -> str:
        """What is still to be collected before handover, in the order currency (Phase 11 pickup and POS)."""
        if order.status == "CANCELLED" or order.payment_status in {"PAID", "PARTIALLY_REFUNDED", "REFUNDED", "REFUND_DUE"}:
            return "0.00"
        captured = sum(attempt.amount for attempt in order.payment_attempts.all()
                       if attempt.verified_at and attempt.status == "PAID" and attempt.currency == order.currency)
        return format(max(order.total - captured, Decimal("0")), ".2f")

    @extend_schema_field(PaymentBalanceSerializer(many=True))
    def get_payment_balances(self, order):
        return PaymentBalanceSerializer(balances(order), many=True).data

    def get_server_time(self, order) -> str:
        return timezone.now().isoformat()

    def get_mock_enabled(self, order) -> bool:
        return mock_payments_enabled()

    def get_can_retry_payment(self, order) -> bool:
        request = self.context.get("request")
        return bool(request and may_retry(order, request.user))

    @extend_schema_field(PaymentHandoffSerializer(allow_null=True))
    def get_payment_handoff(self, order):
        handoff = _pending_handoff(order)
        if handoff is None:
            return None
        return PaymentHandoffSerializer({
            "attempt_id": handoff.attempt_id, "has_qr_image": bool(handoff.qr_image), "deeplink": handoff.deeplink,
            "expires_at": handoff.expires_at, "sandbox": settings.SMCS_PAYWAY_ENVIRONMENT != "production",
        }).data

    def get_payment_sandbox(self, order) -> bool:
        """A KHQR order taken while PayWay runs against its sandbox: no real money moved."""
        return order.payment_method == "KHQR" and settings.SMCS_PAYWAY_ENVIRONMENT != "production"

    def get_khqr_enabled(self, order) -> bool:
        """Whether this order's KHQR method can take payments now (simulator or provider)."""
        return order.payment_method in KHQR_METHODS and provider_enabled(METHOD_PROVIDER[order.payment_method])

    class Meta:
        model = Order
        fields = [
            "id", "number", "channel", "status", "payment_status", "fulfillment_status", "payment_method",
            "fulfillment_method", "currency", "subtotal", "discount", "shipping", "tax", "total", "delivery_zone_name",
            "pickup_code", "receipt_number", "contact", "expires_at", "fulfilled_at", "created_at", "updated_at", "items",
            "payments", "payment_balances", "returns", "refunds", "can_cancel", "server_time", "mock_enabled", "can_retry_payment",
            "payment_handoff", "khqr_enabled", "payment_sandbox", "amount_due",
        ]

    def get_can_cancel(self, order) -> bool:
        """Whether the person asking may cancel now (D-26). The service checks again when they do."""
        request = self.context.get("request")
        if request is None or order.channel != "ONLINE":
            return False
        if any(attempt.status in UNCERTAIN_ATTEMPT_STATES for attempt in order.payment_attempts.all()):
            return False  # A payment is still being decided; it must resolve before stock can be released.
        if allowed(request.user, "view_orders") and allowed(request.user, "cancel_orders"):
            return order.status in STAFF_CANCELLABLE
        return order.customer_id == request.user.pk and order.status in CUSTOMER_CANCELLABLE

    def get_pickup_code(self, order) -> str:
        request = self.context.get("request")
        return order.pickup_code if request and request.user.pk == order.customer_id else ""

    def get_receipt_number(self, order) -> str:
        receipt = order_receipt(order)
        return receipt.number if receipt else ""


def order_receipt(order):
    """The sequential receipt issued when the order's payment was verified (Phase 11), or None."""
    try:
        return order.receipt
    except ObjectDoesNotExist:
        return None


def _order_rows():
    return Order.objects.select_related("receipt", "actor").prefetch_related(
        "lines__warranties", "lines__reserved_units", "lines__sold_units", "payment_attempts__events",
        "payment_attempts__handoff", "returns", "refunds",
    )


def _my_orders(user):
    orders = _order_rows()
    if not user.is_authenticated:
        return orders.none()
    if allowed(user, "view_orders"):
        return orders
    visible = Q(customer=user)
    if allowed(user, "create_pos"):
        visible |= Q(actor=user, channel="POS")
    if allowed(user, "fulfill_orders"):
        visible |= Q(channel="ONLINE", fulfillment_method="PICKUP")
    return orders.filter(visible)


def _run_transaction(action):
    # Lock timeouts and deadlocks are replayed a few times, then reported as a 409 (Phase 06).
    return run_with_lock_retry(action)


class OrderListCreate(generics.ListCreateAPIView):
    serializer_class = OrderSerializer

    def get_queryset(self):
        orders = _my_orders(self.request.user)
        channel = self.request.query_params.get("channel")
        if channel:
            orders = orders.filter(channel=channel)
        return orders

    @extend_schema(request=OnlineCheckoutSerializer, responses={201: OrderSerializer, 200: OrderSerializer})
    def post(self, request, *args, **kwargs):
        incoming = OnlineCheckoutSerializer(data=request.data)
        incoming.is_valid(raise_exception=True)
        order, created = _run_transaction(lambda: checkout(actor=request.user, data=incoming.validated_data, channel="ONLINE"))
        return Response(self.get_serializer(order).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class OrderDetail(generics.RetrieveAPIView):
    serializer_class = OrderSerializer

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def get_queryset(self):
        return _my_orders(self.request.user)


def masked_serial(serial):
    """Receipts are customer documents: never the full serial or IMEI, only enough to match the device."""
    return "•••• " + serial[-4:] if len(serial) > 4 else "••••"


class ReceiptStoreSerializer(serializers.Serializer):
    name = serializers.CharField(allow_blank=True)
    address = serializers.CharField(allow_blank=True)
    phone = serializers.CharField(allow_blank=True)
    receipt_note = serializers.CharField(allow_blank=True)


class ReceiptLineSerializer(serializers.Serializer):
    name = serializers.CharField()
    sku = serializers.CharField()
    quantity = serializers.IntegerField()
    unit_price = _money()
    discount = _money()
    total = _money()
    warranty_months = serializers.IntegerField()
    warranty_ends = serializers.DateField(allow_null=True)
    devices = serializers.ListField(child=serializers.CharField(), help_text="Masked serial numbers.")


class ReceiptPaymentSerializer(serializers.Serializer):
    method = serializers.CharField()
    amount = _money()
    currency = serializers.CharField()
    verified_at = serializers.DateTimeField()
    cash_received = _money(allow_null=True)
    change = _money(allow_null=True)
    reference = serializers.CharField(allow_blank=True)


class ReceiptRefundSerializer(serializers.Serializer):
    amount = _money()
    currency = serializers.CharField()
    created_at = serializers.DateTimeField()


class ReceiptSerializer(serializers.Serializer):
    """BR-19 receipt. D-16 is blocked: titled "Receipt", store details only as the owner entered them."""

    number = serializers.CharField()
    issued_at = serializers.DateTimeField()
    order_id = serializers.IntegerField()
    order_number = serializers.CharField()
    channel = serializers.CharField()
    status = serializers.CharField()
    fulfillment_method = serializers.CharField()
    currency = serializers.CharField()
    subtotal = _money()
    discount = _money()
    shipping = _money()
    tax = _money()
    total = _money()
    customer_name = serializers.CharField(allow_blank=True)
    served_by = serializers.CharField(allow_blank=True)
    store = ReceiptStoreSerializer()
    lines = ReceiptLineSerializer(many=True)
    payments = ReceiptPaymentSerializer(many=True)
    refunds = ReceiptRefundSerializer(many=True)


def receipt_document(order, receipt):
    lines = []
    for line in order.lines.all():
        ends = {warranty.ends_at for warranty in line.warranties.all()}
        devices = [masked_serial(unit.serial_number) for unit in [*line.sold_units.all(), *line.reserved_units.all()]]
        lines.append({
            "name": line.name, "sku": line.sku, "quantity": line.quantity, "unit_price": line.unit_price,
            "discount": line.discount, "total": line.unit_price * line.quantity - line.discount,
            "warranty_months": line.warranty_months, "warranty_ends": ends.pop() if len(ends) == 1 else None,
            "devices": devices,
        })
    payments = []
    for attempt in order.payment_attempts.all():
        if not attempt.verified_at or attempt.status != "PAID":
            continue
        detail = next((event.payload for event in attempt.events.all() if event.kind == "COLLECTION"), {})
        payments.append({
            "method": attempt.method, "amount": attempt.amount, "currency": attempt.currency,
            "verified_at": attempt.verified_at, "cash_received": detail.get("cash_received"),
            "change": detail.get("change"),
            "reference": attempt.provider_reference if attempt.provider not in {"cash", "courier"} else "",
        })
    staff = order.actor if order.channel == "POS" else None
    return ReceiptSerializer({
        "number": receipt.number, "issued_at": receipt.issued_at, "order_id": order.pk, "order_number": order.number,
        "channel": order.channel, "status": order.status, "fulfillment_method": order.fulfillment_method,
        "currency": order.currency, "subtotal": order.subtotal, "discount": order.discount, "shipping": order.shipping,
        "tax": order.tax, "total": order.total, "customer_name": (order.contact or {}).get("name", ""),
        "served_by": (staff.first_name or "Store staff") if staff else "",
        # As issued: a later change to the store details never alters a reprint.
        "store": {"name": receipt.store_name, "address": receipt.store_address, "phone": receipt.store_phone,
                  "receipt_note": receipt.store_note},
        "lines": lines, "payments": payments,
        "refunds": [{"amount": refund.amount, "currency": refund.currency, "created_at": refund.created_at}
                    for refund in order.refunds.all() if refund.status == "COMPLETED"],
    }).data


class OrderReceipt(generics.GenericAPIView):
    """Read-only: printing or reprinting never changes the order, its payment or the receipt (Phase 11)."""

    serializer_class = ReceiptSerializer

    def get_queryset(self):
        return _my_orders(self.request.user)

    @extend_schema(responses=ReceiptSerializer)
    def get(self, request, pk):
        order = get_object_or_404(self.get_queryset(), pk=pk)
        receipt = order_receipt(order)
        if receipt is None:
            raise Conflict("A receipt requires verified payment.")
        response = Response(receipt_document(order, receipt))
        response["Cache-Control"] = "private, no-store"
        return response


class POSCheckout(generics.GenericAPIView):
    serializer_class = OrderSerializer

    @extend_schema(request=POSCheckoutSerializer, responses={201: OrderSerializer, 200: OrderSerializer})
    def post(self, request):
        if not allowed(request.user, "create_pos"):
            raise PermissionDenied()
        incoming = POSCheckoutSerializer(data=request.data)
        incoming.is_valid(raise_exception=True)
        order, created = _run_transaction(lambda: checkout(actor=request.user, data=incoming.validated_data, channel="POS"))
        return Response(self.get_serializer(order).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class OrderActions(generics.GenericAPIView):
    serializer_class = OrderSerializer

    @extend_schema(request=ActionSerializer, responses=OrderSerializer)
    def post(self, request, pk):
        order = get_object_or_404(_my_orders(request.user), pk=pk)
        incoming = ActionSerializer(data=request.data)
        incoming.is_valid(raise_exception=True)
        data = incoming.validated_data
        action = data["action"]
        if action == "refund":
            permitted = allowed(request.user, "manage_returns") and allowed(request.user, "refund_orders")
        elif action == "return":
            permitted = allowed(request.user, "manage_returns")
        elif action == "cancel":
            permitted = order.customer_id == request.user.pk or (
                allowed(request.user, "view_orders") and allowed(request.user, "cancel_orders")
            )
        else:
            permitted = allowed(request.user, "fulfill_orders")
        if not permitted:
            raise PermissionDenied()
        updated = _run_transaction(lambda: order_action(order_id=order.pk, actor=request.user, action=action, data=data))
        return Response(self.get_serializer(updated).data)


class MockPaymentConfirm(generics.GenericAPIView):
    serializer_class = OrderSerializer

    @extend_schema(request=MockPaymentSerializer, responses=OrderSerializer, summary="Simulate a provider event (development staff only)")
    def post(self, request):
        if not mock_payments_enabled():
            raise PermissionDenied("Simulated payment is disabled.")
        incoming = MockPaymentSerializer(data=request.data)
        incoming.is_valid(raise_exception=True)
        data = incoming.validated_data
        order = get_object_or_404(_my_orders(request.user), pk=data["order_id"])
        if not allowed(request.user, "manage_payments"):
            raise PermissionDenied()
        updated = _run_transaction(lambda: record_mock_payment(order_id=order.pk, actor=request.user, data=data))
        return Response(self.get_serializer(updated).data)


def _payer_or_staff(user, order):
    return allowed(user, "manage_payments") or order.customer_id == user.pk or (
        order.channel == "POS" and order.actor_id == user.pk and allowed(user, "create_pos")
    )


def _khqr_live(order):
    return order.payment_method in KHQR_METHODS and provider_enabled(METHOD_PROVIDER[order.payment_method])


class PaymentRetry(generics.GenericAPIView):
    """A new KHQR attempt after a final unpaid one, during the hold. Simulator or provider, whichever is enabled."""

    serializer_class = OrderSerializer

    @extend_schema(request=RetrySerializer, responses=OrderSerializer)
    def post(self, request, pk):
        order = get_object_or_404(_my_orders(request.user), pk=pk)
        if not _khqr_live(order):
            raise PermissionDenied("KHQR payment is not available right now.")
        if not _payer_or_staff(request.user, order):
            raise PermissionDenied()
        incoming = RetrySerializer(data=request.data)
        incoming.is_valid(raise_exception=True)
        updated = _run_transaction(lambda: retry_mock_payment(
            order_id=order.pk, actor=request.user, data=incoming.validated_data,
        ))
        return Response(self.get_serializer(updated).data)


MockPaymentRetry = PaymentRetry  # Phase 09 name.


class PaymentCheckThrottle(UserRateThrottle):
    scope = "payment_check"


class PaymentCheck(generics.GenericAPIView):
    """Ask the provider for the status now ("I have paid"). Bounded per account; the answer comes from the provider."""

    serializer_class = OrderSerializer
    throttle_classes = [PaymentCheckThrottle]

    @extend_schema(request=None, responses=OrderSerializer)
    def post(self, request, pk):
        from .payment_jobs import verify_now

        order = get_object_or_404(_my_orders(request.user), pk=pk)
        if not _khqr_live(order) or not _payer_or_staff(request.user, order):
            raise PermissionDenied()
        pending = order.payment_attempts.filter(status="PENDING", verified_at__isnull=True).order_by("-pk").first()
        if pending:
            verify_now(pending.pk, due_only=False)
        return Response(self.get_serializer(get_object_or_404(_my_orders(request.user), pk=pk)).data)


class PaymentQRImage(APIView):
    """The provider's QR image for the open attempt. Private to the order's customer and payment staff."""

    @extend_schema(responses={(200, "image/png"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        order = get_object_or_404(_my_orders(request.user), pk=pk)
        if not _payer_or_staff(request.user, order):
            raise PermissionDenied()
        handoff = _pending_handoff(order)
        if handoff is None or not handoff.qr_image:
            raise Http404()
        response = HttpResponse(base64.b64decode(handoff.qr_image), content_type="image/png")
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class PaymentResolve(generics.GenericAPIView):
    """Close a payment review with independent evidence. Provider (KHQR) attempts need the owner's capability."""

    serializer_class = OrderSerializer

    @extend_schema(request=MockResolutionSerializer, responses=OrderSerializer)
    def post(self, request):
        if not (allowed(request.user, "resolve_provider_payments")
                or (mock_payments_enabled() and allowed(request.user, "manage_payments"))):
            raise PermissionDenied()
        incoming = MockResolutionSerializer(data=request.data)
        incoming.is_valid(raise_exception=True)
        order = get_object_or_404(_my_orders(request.user), pk=incoming.validated_data["order_id"])
        updated = _run_transaction(lambda: resolve_mock_payment(
            order_id=order.pk, actor=request.user, data=incoming.validated_data,
        ))
        return Response(self.get_serializer(updated).data)


class MockPaymentResolve(generics.GenericAPIView):
    serializer_class = OrderSerializer

    @extend_schema(request=MockResolutionSerializer, responses=OrderSerializer)
    def post(self, request):
        if not mock_payments_enabled() or not allowed(request.user, "manage_payments"):
            raise PermissionDenied()
        incoming = MockResolutionSerializer(data=request.data)
        incoming.is_valid(raise_exception=True)
        order = get_object_or_404(_my_orders(request.user), pk=incoming.validated_data["order_id"])
        updated = _run_transaction(lambda: resolve_mock_payment(
            order_id=order.pk, actor=request.user, data=incoming.validated_data,
        ))
        return Response(self.get_serializer(updated).data)


class PayWayCallbackThrottle(AnonRateThrottle):
    scope = "payment_callback"


class PayWayCallback(APIView):
    """ABA PayWay payment notification. It only triggers a status check; it never marks an order paid.

    No session or CSRF: PayWay is not a browser user. Optional HMAC header (SMCS_PAYWAY_CALLBACK_SECRET).
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [PayWayCallbackThrottle]
    parser_classes = []

    @extend_schema(request=None, responses={200: None, 400: None, 401: None, 404: None}, auth=[])
    def post(self, request):
        from .gateways import InvalidEvent
        from .payments import notify_payway
        from .payway import MAX_CALLBACK_BYTES, SIGNATURE_HEADER

        if not provider_enabled("payway"):
            raise Http404()
        try:
            length = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = MAX_CALLBACK_BYTES + 1
        if length > MAX_CALLBACK_BYTES:
            return Response({"detail": "Too large."}, status=status.HTTP_400_BAD_REQUEST)
        raw = request._request.body
        try:
            notify_payway(raw, request.headers.get(SIGNATURE_HEADER, ""))
        except InvalidEvent as error:
            unsigned = "signature" in str(error)
            return Response({"detail": "Not accepted."},
                            status=status.HTTP_401_UNAUTHORIZED if unsigned else status.HTTP_400_BAD_REQUEST)
        # The same reply for known and unknown references, so the endpoint reveals nothing.
        return Response({"received": True})
