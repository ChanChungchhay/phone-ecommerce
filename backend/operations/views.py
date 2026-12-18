from decimal import Decimal

from django.conf import settings
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import PolymorphicProxySerializer, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from commerce.access import allowed
from commerce.models import AuditEvent
from commerce.reconciliation import record_remittance, validate_statement_reference
from commerce.stock import run_with_lock_retry

from .models import CashMovement, CashShift, CourierRemittance, OrderNotification, Register, StoreProfile
from .services import close_shift, open_shift, owner_limit, record_movement, review_shift, totals


def _money(**options):
    return serializers.DecimalField(max_digits=14, decimal_places=2, **options)


class TillSerializer(serializers.ModelSerializer):
    class Meta:
        model = Register
        fields = ("id", "name", "currency", "active")


class CashMovementSerializer(serializers.ModelSerializer):
    class Meta:
        model = CashMovement
        fields = ("id", "kind", "amount", "reason", "created_at")


class ShiftSerializer(serializers.ModelSerializer):
    discrepancy = serializers.SerializerMethodField()
    register_id = serializers.IntegerField(source="till_id", read_only=True, allow_null=True)
    cashier = serializers.CharField(source="cashier.username", read_only=True)
    needs_review = serializers.SerializerMethodField()

    class Meta:
        model = CashShift
        fields = (
            "id", "cashier_id", "cashier", "register", "register_id", "currency", "opening_float", "opened_at",
            "closing_count", "expected_count", "closed_at", "discrepancy", "review_level", "needs_review",
            "reviewed_at", "review_note",
        )

    def get_discrepancy(self, shift) -> str | None:
        if shift.closed_at:
            return format(shift.closing_count - shift.expected_count, ".2f")
        return None

    def get_needs_review(self, shift) -> bool:
        return bool(shift.closed_at and shift.review_level and not shift.reviewed_at)


class DrawerSerializer(serializers.Serializer):
    """The open shift's running cash position (D-08)."""

    sales = _money()
    refunds = _money()
    paid_in = _money()
    paid_out = _money()
    expected = _money()
    sale_count = serializers.IntegerField()
    owner_review_above = _money(allow_null=True)
    movements = CashMovementSerializer(many=True)


class OpenShiftSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["open"], default="open")
    register_id = serializers.IntegerField(min_value=1)
    opening_float = _money(min_value=Decimal("0.00"))


class CloseShiftSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["close"])
    closing_count = _money(min_value=Decimal("0.00"))


class ShiftReviewSerializer(serializers.Serializer):
    shift_id = serializers.IntegerField(min_value=1)
    note = serializers.CharField(max_length=240)


class CashMovementInput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=CashMovement.Kind.choices)
    amount = _money(min_value=Decimal("0.01"))
    reason = serializers.CharField(max_length=240)
    idempotency_key = serializers.CharField(min_length=8, max_length=120)


def require_capabilities(user, *capabilities):
    if not all(allowed(user, capability) for capability in capabilities):
        raise PermissionDenied()


def drawer(shift):
    figures = totals(shift)
    return DrawerSerializer({**figures, "owner_review_above": owner_limit(shift.currency),
                             "movements": shift.movements.all()}).data


class ShiftView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=inline_serializer(name="CashShiftListing", fields={
        "current": ShiftSerializer(allow_null=True), "drawer": DrawerSerializer(allow_null=True),
        "recent": ShiftSerializer(many=True), "registers": TillSerializer(many=True),
        "busy_registers": serializers.ListField(child=serializers.IntegerField()),
        "discount": inline_serializer(name="POSDiscountLimit", fields={
            "allowed": serializers.BooleanField(), "unlimited": serializers.BooleanField(),
            "rate": serializers.DecimalField(max_digits=5, decimal_places=4),
        }),
    }))
    def get(self, request):
        require_capabilities(request.user, "create_pos")
        queryset = CashShift.objects.filter(cashier=request.user).select_related("cashier")
        current = queryset.filter(closed_at__isnull=True).first()
        recent = queryset.filter(closed_at__isnull=False).order_by("-closed_at")[:20]
        busy = CashShift.objects.filter(closed_at__isnull=True, till__isnull=False).values_list("till_id", flat=True)
        return Response({
            "current": ShiftSerializer(current).data if current else None,
            "drawer": drawer(current) if current else None,
            "recent": ShiftSerializer(recent, many=True).data,
            "registers": TillSerializer(Register.objects.filter(active=True), many=True).data,
            "busy_registers": sorted(busy),
            # D-07: what this person may discount at the till. The sale service enforces it again.
            "discount": {"allowed": allowed(request.user, "discount_pos"),
                         "unlimited": allowed(request.user, "discount_pos_unlimited"),
                         "rate": format(settings.SMCS_POS_DISCOUNT_RATE, ".4f")},
        })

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
        till = get_object_or_404(Register, pk=serializer.validated_data["register_id"])
        shift = open_shift(request.user, till, opening_float=serializer.validated_data["opening_float"])
        return Response(ShiftSerializer(shift).data, status=status.HTTP_201_CREATED)


class CashMovementView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=CashMovementInput, responses={200: CashMovementSerializer, 201: CashMovementSerializer})
    def post(self, request):
        require_capabilities(request.user, "create_pos")
        serializer = CashMovementInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        movement, created = record_movement(request.user, data["kind"], data["amount"], data["reason"].strip(),
                                            data["idempotency_key"])
        return Response(CashMovementSerializer(movement).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class ShiftReviewView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=inline_serializer(name="CashShiftReviewListing", fields={
        "results": ShiftSerializer(many=True), "open": ShiftSerializer(many=True),
        "can_review_owner_level": serializers.BooleanField(),
    }))
    def get(self, request):
        require_capabilities(request.user, "manage_payments")
        shifts = CashShift.objects.filter(closed_at__isnull=False).select_related("cashier").order_by("-closed_at")[:50]
        current = CashShift.objects.filter(closed_at__isnull=True).select_related("cashier").order_by("opened_at")
        return Response({"results": ShiftSerializer(shifts, many=True).data,
                         "open": ShiftSerializer(current, many=True).data,
                         "can_review_owner_level": allowed(request.user, "review_cash_escalations")})

    @extend_schema(request=ShiftReviewSerializer, responses={204: None})
    def post(self, request):
        require_capabilities(request.user, "manage_payments")
        serializer = ShiftReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if review_shift(request.user, serializer.validated_data["shift_id"], serializer.validated_data["note"]) is None:
            raise NotFound("Closed, unreviewed cash shift not found.")
        return Response(status=status.HTTP_204_NO_CONTENT)


class RegisterInput(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    currency = serializers.ChoiceField(choices=["USD", "KHR"], required=False)
    active = serializers.BooleanField(required=False)


class RegisterView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=inline_serializer(name="RegisterListing", fields={"results": TillSerializer(many=True)}))
    def get(self, request):
        require_capabilities(request.user, "manage_store")
        return Response({"results": TillSerializer(Register.objects.all(), many=True).data})

    @extend_schema(request=RegisterInput, responses={201: TillSerializer})
    def post(self, request):
        require_capabilities(request.user, "manage_store")
        serializer = RegisterInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if "currency" not in data:
            raise serializers.ValidationError({"currency": "Choose the register's cash currency."})
        try:
            with transaction.atomic():
                till = Register.objects.create(name=data["name"].strip(), currency=data["currency"],
                                               active=data.get("active", True))
        except IntegrityError:
            raise serializers.ValidationError({"name": "A register with this name exists."}) from None
        AuditEvent.objects.create(actor=request.user, action="store.register_create", target=f"register-{till.pk}",
                                  details={"name": till.name, "currency": till.currency})
        return Response(TillSerializer(till).data, status=status.HTTP_201_CREATED)


class RegisterDetailView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=RegisterInput, responses=TillSerializer)
    def patch(self, request, pk):
        require_capabilities(request.user, "manage_store")
        till = get_object_or_404(Register, pk=pk)
        serializer = RegisterInput(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if "currency" in data and data["currency"] != till.currency and till.shifts.exists():
            raise serializers.ValidationError({"currency": "A register that has held shifts keeps its currency. Add a new register."})
        if data.get("active") is False and till.shifts.filter(closed_at__isnull=True).exists():
            raise serializers.ValidationError({"active": "Close the open shift on this register first."})
        for field in ("name", "currency", "active"):
            if field in data:
                setattr(till, field, data[field].strip() if field == "name" else data[field])
        try:
            with transaction.atomic():
                till.save()
        except IntegrityError:
            raise serializers.ValidationError({"name": "A register with this name exists."}) from None
        AuditEvent.objects.create(actor=request.user, action="store.register_update", target=f"register-{till.pk}",
                                  details={key: str(value) for key, value in data.items()})
        return Response(TillSerializer(till).data)


class StoreProfileSerializer(serializers.ModelSerializer):
    class Meta:
        model = StoreProfile
        fields = ("name", "address", "phone", "receipt_note", "updated_at")
        read_only_fields = ("updated_at",)


class StoreProfileView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=StoreProfileSerializer)
    def get(self, request):
        require_capabilities(request.user, "manage_store")
        return Response(StoreProfileSerializer(StoreProfile.current()).data)

    @extend_schema(request=StoreProfileSerializer, responses=StoreProfileSerializer)
    def put(self, request):
        require_capabilities(request.user, "manage_store")
        serializer = StoreProfileSerializer(StoreProfile.current(), data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = serializer.save(updated_by=request.user)
        AuditEvent.objects.create(actor=request.user, action="store.profile_update", target="store-profile",
                                  details={"fields": sorted(serializer.validated_data)})
        return Response(StoreProfileSerializer(profile).data)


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
    reference = serializers.CharField(max_length=120, validators=[validate_statement_reference])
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
    def post(self, request):
        require_capabilities(request.user, "manage_payments")
        serializer = RemittanceInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        remittance, created = run_with_lock_retry(lambda: record_remittance(request.user, serializer.validated_data))
        return Response(RemittanceSerializer(remittance).data,
                        status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)
