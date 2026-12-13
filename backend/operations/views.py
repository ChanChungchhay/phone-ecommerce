from decimal import Decimal

from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import PolymorphicProxySerializer, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from commerce.access import allowed
from commerce.models import AuditEvent, Order, PaymentAttempt

from .models import CashShift, CourierRemittance, OrderNotification
from .services import close_shift, open_shift


class ShiftSerializer(serializers.ModelSerializer):
    discrepancy = serializers.SerializerMethodField()

    class Meta:
        model = CashShift
        fields = (
            "id", "cashier_id", "register", "currency", "opening_float", "opened_at", "closing_count",
            "expected_count", "closed_at", "discrepancy", "reviewed_at", "review_note",
        )

    def get_discrepancy(self, shift) -> str | None:
        if shift.closed_at:
            return format(shift.closing_count - shift.expected_count, ".2f")
        return None


class OpenShiftSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["open"], default="open")
    register = serializers.CharField(max_length=80)
    currency = serializers.ChoiceField(choices=["USD", "KHR"])
    opening_float = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.00"))


class CloseShiftSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["close"])
    closing_count = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.00"))


class ShiftReviewSerializer(serializers.Serializer):
    shift_id = serializers.IntegerField(min_value=1)
    note = serializers.CharField(max_length=240)


def require_capabilities(user, *capabilities):
    if not all(allowed(user, capability) for capability in capabilities):
        raise PermissionDenied()


class ShiftView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=inline_serializer(name="CashShiftListing", fields={
        "current": ShiftSerializer(allow_null=True), "recent": ShiftSerializer(many=True),
    }))
    def get(self, request):
        require_capabilities(request.user, "create_pos")
        queryset = CashShift.objects.filter(cashier=request.user)
        current = queryset.filter(closed_at__isnull=True).first()
        recent = queryset.filter(closed_at__isnull=False).order_by("-closed_at")[:20]
        return Response({"current": ShiftSerializer(current).data if current else None,
                         "recent": ShiftSerializer(recent, many=True).data})

    @extend_schema(request=PolymorphicProxySerializer(
        component_name="CashShiftAction", serializers=[OpenShiftSerializer, CloseShiftSerializer],
        resource_type_field_name=None,
    ), responses={200: ShiftSerializer, 201: ShiftSerializer})
    def post(self, request):
        require_capabilities(request.user, "create_pos")
        if request.data.get("action") == "close":
            serializer = CloseShiftSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            shift = close_shift(request.user, serializer.validated_data["closing_count"])
            return Response(ShiftSerializer(shift).data)
        serializer = OpenShiftSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        fields = {key: value for key, value in serializer.validated_data.items() if key != "action"}
        shift = open_shift(request.user, **fields)
        return Response(ShiftSerializer(shift).data, status=status.HTTP_201_CREATED)


class ShiftReviewView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=inline_serializer(name="CashShiftReviewListing", fields={
        "results": ShiftSerializer(many=True),
    }))
    def get(self, request):
        require_capabilities(request.user, "manage_payments")
        shifts = CashShift.objects.filter(closed_at__isnull=False).order_by("-closed_at")[:50]
        return Response({"results": ShiftSerializer(shifts, many=True).data})

    @extend_schema(request=ShiftReviewSerializer, responses={204: None})
    def post(self, request):
        require_capabilities(request.user, "manage_payments")
        serializer = ShiftReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = CashShift.objects.filter(
            pk=serializer.validated_data["shift_id"], closed_at__isnull=False, reviewed_at__isnull=True,
        ).update(reviewed_at=timezone.now(), reviewed_by=request.user, review_note=serializer.validated_data["note"])
        if not updated:
            raise NotFound("Closed, unreviewed cash shift not found.")
        return Response(status=status.HTTP_204_NO_CONTENT)


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderNotification
        fields = ["id", "order_id", "status", "created_at", "read_at"]


class NotificationView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=inline_serializer(name="OrderNotificationListing", fields={
        "results": NotificationSerializer(many=True),
    }))
    def get(self, request):
        notifications = request.user.order_notifications.all()[:50]
        return Response({"results": NotificationSerializer(notifications, many=True).data})

    @extend_schema(request=inline_serializer(name="ReadOrderNotification", fields={
        "id": serializers.IntegerField(min_value=1),
    }), responses={204: None})
    def post(self, request):
        serializer = serializers.IntegerField(min_value=1)
        try:
            notice_id = serializer.run_validation(request.data.get("id"))
        except serializers.ValidationError as exc:
            raise serializers.ValidationError({"id": exc.detail}) from exc
        request.user.order_notifications.filter(pk=notice_id, read_at__isnull=True).update(read_at=timezone.now())
        return Response(status=status.HTTP_204_NO_CONTENT)


class RemittanceInput(serializers.Serializer):
    order_id = serializers.IntegerField(min_value=1)
    reference = serializers.CharField(max_length=120)
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))


class RemittanceSerializer(serializers.ModelSerializer):
    discrepancy = serializers.SerializerMethodField()

    class Meta:
        model = CourierRemittance
        fields = ("id", "order_id", "reference", "currency", "amount", "expected_amount", "discrepancy", "created_at")

    def get_discrepancy(self, remittance) -> str:
        return format(remittance.amount - remittance.expected_amount, ".2f")


class RemittanceView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=inline_serializer(name="CourierRemittanceListing", fields={
        "results": RemittanceSerializer(many=True),
    }))
    def get(self, request):
        require_capabilities(request.user, "manage_payments")
        remittances = CourierRemittance.objects.order_by("-created_at", "-id")[:100]
        return Response({"results": RemittanceSerializer(remittances, many=True).data})

    @extend_schema(request=RemittanceInput, responses={200: RemittanceSerializer, 201: RemittanceSerializer})
    @transaction.atomic
    def post(self, request):
        require_capabilities(request.user, "manage_payments")
        serializer = RemittanceInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        order = Order.objects.select_for_update().filter(pk=data["order_id"], payment_method="COD").first()
        if order is None:
            raise NotFound("COD order not found.")
        payment = PaymentAttempt.objects.filter(order=order, method="COD", status="PAID", verified_at__isnull=False).first()
        if payment is None:
            raise ValidationError({"detail": "Record documented customer collection first."})
        remittance, created = CourierRemittance.objects.get_or_create(
            order=order, defaults={"actor": request.user, "reference": data["reference"], "amount": data["amount"],
                                   "expected_amount": payment.amount, "currency": payment.currency},
        )
        if remittance.reference != data["reference"] or remittance.amount != data["amount"]:
            raise ValidationError({"detail": "This COD order already has a different remittance on record."})
        if created:
            AuditEvent.objects.create(actor=request.user, action="payment.courier_remittance", target=f"Order:{order.pk}",
                                      details={"remittance_id": remittance.pk})
        return Response(RemittanceSerializer(remittance).data,
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)
