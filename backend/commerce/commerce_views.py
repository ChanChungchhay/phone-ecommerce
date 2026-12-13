from datetime import date
from decimal import Decimal

from django.db import OperationalError
from django.db.models import Q
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import generics, serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .access import allowed
from .models import Order, OrderLine, PaymentAttempt, RefundRecord, ReturnRecord, WarrantyRecord
from .services import (
    Conflict, checkout, mock_payments_enabled, order_action, record_mock_payment, resolve_mock_payment, retry_mock_payment,
)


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
    payment_method = serializers.ChoiceField(choices=["KHQR_MOCK", "COD", "PICKUP"])
    fulfillment = serializers.ChoiceField(choices=["DELIVERY", "PICKUP"])
    address = serializers.CharField(max_length=500, required=False, allow_blank=True)

    def validate(self, attrs):
        if not attrs.get("name") or not attrs.get("phone"):
            raise serializers.ValidationError("Enter a contact name and phone number.")
        if attrs["fulfillment"] == "DELIVERY":
            if not attrs.get("address"):
                raise serializers.ValidationError({"address": "Enter a delivery address."})
            if attrs["payment_method"] == "PICKUP":
                raise serializers.ValidationError({"payment_method": "Pay at pickup requires store pickup."})
        elif attrs["payment_method"] == "COD":
            raise serializers.ValidationError({"payment_method": "Cash on delivery requires delivery."})
        return attrs


class POSCheckoutSerializer(CheckoutSerializer):
    payment_method = serializers.ChoiceField(choices=["CASH", "KHQR_MOCK"])
    cash_received = _money(required=False, min_value=Decimal("0"))
    discount = _money(required=False, min_value=Decimal("0"))
    discount_reason = serializers.CharField(max_length=240, required=False)

    def validate(self, attrs):
        if attrs["payment_method"] == "CASH" and "cash_received" not in attrs:
            raise serializers.ValidationError({"cash_received": "Enter the amount tendered."})
        if attrs["payment_method"] == "KHQR_MOCK" and "cash_received" in attrs:
            raise serializers.ValidationError({"cash_received": "Cash tender applies only to cash sales."})
        attrs["fulfillment"] = "IN_STORE"
        return attrs


class ActionSerializer(serializers.Serializer):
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
    outcome = serializers.ChoiceField(choices=["SUCCESS", "FAILED", "TIMEOUT", "EXPIRED"])
    event_reference = serializers.CharField(max_length=120, required=False)
    provider_reference = serializers.CharField(max_length=120, required=False)
    merchant = serializers.CharField(max_length=60, required=False)
    amount = _money(required=False, min_value=Decimal("0"))
    currency = serializers.RegexField(regex=r"^[A-Z]{3}$", required=False)


class MockResolutionSerializer(serializers.Serializer):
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


def _verified_receipt(order):
    return any(attempt.status == "PAID" and attempt.verified_at for attempt in order.payment_attempts.all())


class OrderSerializer(serializers.ModelSerializer):
    items = LineSerializer(source="lines", many=True)
    payments = AttemptSerializer(source="payment_attempts", many=True)
    returns = ReturnSerializer(many=True)
    refunds = RefundSerializer(many=True)
    pickup_code = serializers.SerializerMethodField()
    receipt_number = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            "id", "number", "channel", "status", "payment_status", "fulfillment_status", "payment_method",
            "fulfillment_method", "currency", "subtotal", "discount", "shipping", "total", "pickup_code",
            "receipt_number", "contact", "expires_at", "fulfilled_at", "created_at", "updated_at", "items", "payments",
            "returns", "refunds",
        ]

    def get_pickup_code(self, order) -> str:
        request = self.context.get("request")
        return order.pickup_code if request and request.user.pk == order.customer_id else ""

    def get_receipt_number(self, order) -> str:
        return order.number if _verified_receipt(order) else ""


def _order_rows():
    return Order.objects.prefetch_related(
        "lines__warranties", "lines__reserved_units", "lines__sold_units", "payment_attempts__events", "returns", "refunds",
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
    try:
        return action()
    except OperationalError as error:
        retryable_codes = {1205, 1213}
        sqlite_lock_errors = ("database is locked", "database table is locked")
        if (error.args and error.args[0] in retryable_codes) or any(message in str(error).lower() for message in sqlite_lock_errors):
            raise Conflict("The database was busy. Retry the same request.") from error
        raise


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

    def get_queryset(self):
        return _my_orders(self.request.user)


class OrderReceipt(OrderDetail):
    def get_object(self):
        order = super().get_object()
        if not _verified_receipt(order):
            raise Conflict("A receipt requires verified payment.")
        return order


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

    @extend_schema(request=MockPaymentSerializer, responses=OrderSerializer)
    def post(self, request):
        if not mock_payments_enabled():
            raise PermissionDenied("Simulated payment is disabled.")
        incoming = MockPaymentSerializer(data=request.data)
        incoming.is_valid(raise_exception=True)
        data = incoming.validated_data
        order = get_object_or_404(_my_orders(request.user), pk=data["order_id"])
        if not allowed(request.user, "manage_payments") and not (
            order.customer_id == request.user.pk
            or (order.channel == "POS" and order.actor_id == request.user.pk and allowed(request.user, "create_pos"))
        ):
            raise PermissionDenied()
        updated = _run_transaction(lambda: record_mock_payment(order_id=order.pk, actor=request.user, data=data))
        return Response(self.get_serializer(updated).data)


class MockPaymentRetry(generics.GenericAPIView):
    serializer_class = OrderSerializer

    @extend_schema(request=None, responses=OrderSerializer)
    def post(self, request, pk):
        if not mock_payments_enabled():
            raise PermissionDenied("Simulated payment is disabled.")
        order = get_object_or_404(_my_orders(request.user), pk=pk)
        if not allowed(request.user, "manage_payments") and not (
            order.customer_id == request.user.pk
            or (order.channel == "POS" and order.actor_id == request.user.pk and allowed(request.user, "create_pos"))
        ):
            raise PermissionDenied()
        updated = _run_transaction(lambda: retry_mock_payment(order_id=order.pk, actor=request.user))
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
