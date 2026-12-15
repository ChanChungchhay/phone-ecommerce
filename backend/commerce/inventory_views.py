"""Staff inventory and purchasing API (Phase 06).

Views check permissions and validate input; every stock change happens in
commerce.inventory_services or commerce.serialized_counts, through the stock engine.
There is no endpoint that edits a balance directly.
"""

from django.db import IntegrityError
from django.db.models import Count, F, Q
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import generics, serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .access import allowed
from .catalog_views import validate_images
from .inventory_services import (
    close_purchase, create_purchase, luhn_valid, mask_identifier, receive_purchase_safely, request_adjustment,
    review_adjustment, stock_action,
)
from .models import (
    AuditEvent, DeviceUnit, Inventory, PurchaseLine, PurchaseOrder, StockAction, StockAdjustment, StockMovement, Supplier,
    Variant,
)
from .stock import Conflict, reconcile, run_with_lock_retry


def require(user, capability):
    if not allowed(user, capability):
        raise PermissionDenied()


def require_any(user, *capabilities):
    if not any(allowed(user, capability) for capability in capabilities):
        raise PermissionDenied()


def true_param(request, name):
    return request.query_params.get(name, "").lower() in {"1", "true", "yes"}


def see_full_identifiers(user, unit):
    # D-39: full serial numbers and IMEIs only for staff who receive stock; cashiers see sellable devices.
    return allowed(user, "receive_purchase") or unit.status == DeviceUnit.Status.AVAILABLE


class InventorySerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="variant.sku", read_only=True)
    product = serializers.CharField(source="variant.product.title", read_only=True)
    name = serializers.CharField(source="variant.name", read_only=True)
    location = serializers.CharField(source="location.name", read_only=True)
    location_code = serializers.CharField(source="location.code", read_only=True)
    currency = serializers.CharField(source="variant.currency", read_only=True)
    track_serial = serializers.BooleanField(source="variant.track_serial", read_only=True)
    available = serializers.IntegerField(read_only=True)
    quarantined = serializers.IntegerField(source="quarantined_quantity", read_only=True)
    low_stock = serializers.SerializerMethodField()

    class Meta:
        model = Inventory
        fields = [
            "id", "variant", "sku", "product", "name", "location", "location_code", "currency", "on_hand", "reserved",
            "available", "low_stock_threshold", "low_stock", "track_serial", "quarantined",
        ]

    def get_low_stock(self, stock) -> bool:
        return stock.available <= stock.low_stock_threshold


class CostInventorySerializer(InventorySerializer):
    # D-18: moving average purchase cost (quantity stock), shown only with cost access.
    average_cost = serializers.DecimalField(max_digits=18, decimal_places=4, read_only=True, allow_null=True)

    class Meta(InventorySerializer.Meta):
        fields = [*InventorySerializer.Meta.fields, "average_cost"]


class InventoryListView(generics.ListAPIView):
    serializer_class = InventorySerializer

    def get_serializer_class(self):
        return CostInventorySerializer if allowed(self.request.user, "see_cost") else InventorySerializer

    def get_queryset(self):
        require(self.request.user, "read_inventory")
        queryset = Inventory.objects.select_related("variant__product", "location").annotate(
            quarantined_quantity=F("quarantined") + Count("variant__units", filter=Q(
                variant__units__status__in=["QUARANTINED", "DAMAGED"], variant__units__location_id=F("location_id"),
            )),
        ).order_by("variant__product__title", "variant__sku")
        params = self.request.query_params
        term = params.get("search", "").strip()[:120]
        if term:
            queryset = queryset.filter(Q(variant__sku__icontains=term) | Q(variant__product__title__icontains=term))
        if true_param(self.request, "low"):
            queryset = queryset.filter(on_hand__lte=F("reserved") + F("low_stock_threshold"))
        tracking = params.get("tracking")
        if tracking in {"serial", "quantity"}:
            queryset = queryset.filter(variant__track_serial=tracking == "serial")
        if params.get("location"):
            queryset = queryset.filter(location__code=params["location"][:30])
        return queryset


class UnitSerializer(serializers.ModelSerializer):
    serial_number = serializers.SerializerMethodField()

    class Meta:
        model = DeviceUnit
        fields = ["id", "serial_number", "status", "condition_grade", "battery_health", "warranty_months"]

    def get_serial_number(self, unit) -> str:
        if see_full_identifiers(self.context["request"].user, unit):
            return unit.serial_number
        return mask_identifier(unit.serial_number)


class InventoryUnitsView(generics.ListAPIView):
    serializer_class = UnitSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return DeviceUnit.objects.none()
        require(self.request.user, "read_inventory")
        stock = generics.get_object_or_404(Inventory, pk=self.kwargs["pk"])
        queryset = DeviceUnit.objects.filter(variant_id=stock.variant_id, location_id=stock.location_id)
        if not allowed(self.request.user, "receive_purchase"):
            queryset = queryset.filter(status=DeviceUnit.Status.AVAILABLE)
        if self.request.query_params.get("status") in DeviceUnit.Status.values:
            queryset = queryset.filter(status=self.request.query_params["status"])
        return queryset.order_by("id")


class IdentifierSerializer(serializers.Serializer):
    kind = serializers.CharField()
    value = serializers.CharField()


class UnitDetailSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="variant.sku", read_only=True)
    product = serializers.CharField(source="variant.product.title", read_only=True)
    location = serializers.CharField(source="location.name", read_only=True)
    inventory = serializers.SerializerMethodField()
    serial_number = serializers.SerializerMethodField()
    identifiers = serializers.SerializerMethodField()
    purchase = serializers.SerializerMethodField()
    order = serializers.SerializerMethodField()

    class Meta:
        model = DeviceUnit
        fields = [
            "id", "sku", "product", "location", "inventory", "serial_number", "identifiers", "status", "condition_grade",
            "battery_health", "inspection", "history", "images", "warranty_months", "warranty_terms", "purchase", "order",
            "created_at",
        ]

    def get_inventory(self, unit) -> int | None:
        return Inventory.objects.filter(variant_id=unit.variant_id, location_id=unit.location_id).values_list("pk", flat=True).first()

    def get_serial_number(self, unit) -> str:
        user = self.context["request"].user
        return unit.serial_number if see_full_identifiers(user, unit) else mask_identifier(unit.serial_number)

    @extend_schema_field(IdentifierSerializer(many=True))
    def get_identifiers(self, unit):
        full = see_full_identifiers(self.context["request"].user, unit)
        return [
            {"kind": identifier.kind, "value": identifier.value if full else mask_identifier(identifier.value)}
            for identifier in unit.identifiers.order_by("kind", "id")
        ]

    def get_purchase(self, unit) -> str | None:
        line = unit.receiptline_set.select_related("receipt__purchase").first()
        return line.receipt.purchase.number if line else None

    def get_order(self, unit) -> str | None:
        if not allowed(self.context["request"].user, "view_orders"):
            return None
        line = unit.reserved_line or unit.sold_line
        return line.order.number if line else None


class CostUnitDetailSerializer(UnitDetailSerializer):
    class Meta(UnitDetailSerializer.Meta):
        fields = [*UnitDetailSerializer.Meta.fields, "unit_cost"]


class UnitDetailView(generics.RetrieveAPIView):
    serializer_class = UnitDetailSerializer

    def get_serializer_class(self):
        return CostUnitDetailSerializer if allowed(self.request.user, "see_cost") else UnitDetailSerializer

    def get_queryset(self):
        require(self.request.user, "read_inventory")
        queryset = DeviceUnit.objects.select_related(
            "variant__product", "location", "reserved_line__order", "sold_line__order",
        )
        if not allowed(self.request.user, "receive_purchase"):
            queryset = queryset.filter(status=DeviceUnit.Status.AVAILABLE)
        return queryset


class MovementSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="variant.sku", read_only=True)
    actor = serializers.CharField(source="actor.username", read_only=True, allow_null=True)

    class Meta:
        model = StockMovement
        fields = [
            "id", "sku", "kind", "quantity", "before_on_hand", "after_on_hand", "before_reserved", "after_reserved",
            "before_quarantined", "after_quarantined", "actor", "reference", "reason", "created_at",
        ]


class InventoryMovementsView(generics.ListAPIView):
    serializer_class = MovementSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockMovement.objects.none()
        require_any(self.request.user, "manage_inventory", "request_adjustment")
        stock = generics.get_object_or_404(Inventory, pk=self.kwargs["pk"])
        return StockMovement.objects.select_related("actor", "variant").filter(
            variant_id=stock.variant_id, location_id=stock.location_id,
        )


class ProblemSerializer(serializers.Serializer):
    inventory = serializers.IntegerField()
    sku = serializers.CharField()
    location = serializers.CharField()
    check = serializers.CharField()
    message = serializers.CharField()
    expected = serializers.JSONField()
    recorded = serializers.JSONField()


class ReconciliationSerializer(serializers.Serializer):
    balances = serializers.IntegerField()
    full = serializers.BooleanField()
    problems = ProblemSerializer(many=True)


class ReconciliationView(generics.GenericAPIView):
    serializer_class = ReconciliationSerializer

    def get(self, request):
        require(request.user, "manage_inventory")
        full = true_param(request, "full")
        problems = reconcile(full=full)
        payload = {"balances": Inventory.objects.count(), "full": full, "problems": problems}
        return Response(ReconciliationSerializer(payload).data)


class StockActionSerializer(serializers.ModelSerializer):
    actor = serializers.CharField(source="actor.username", read_only=True)

    class Meta:
        model = StockAction
        fields = ["id", "inventory", "unit", "kind", "quantity", "reason", "reference", "actor", "created_at"]


class StockActionInput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=StockAction.Kind.choices)
    quantity = serializers.IntegerField(min_value=1, max_value=10_000, default=1)
    unit = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    reason = serializers.CharField(max_length=240)
    reference = serializers.CharField(max_length=120)


class StockActionView(generics.ListCreateAPIView):
    serializer_class = StockActionSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockAction.objects.none()
        require_any(self.request.user, "manage_inventory", "request_adjustment")
        return StockAction.objects.select_related("actor").filter(inventory_id=self.kwargs["pk"])

    @extend_schema(request=StockActionInput, responses={200: StockActionSerializer, 201: StockActionSerializer})
    def post(self, request, pk):
        incoming = StockActionInput(data=request.data)
        incoming.is_valid(raise_exception=True)
        data = incoming.validated_data
        # Moving stock into quarantine is a stock-keeping task; releasing or writing it off is a manager's.
        require(request.user, "request_adjustment" if data["kind"] == StockAction.Kind.QUARANTINE else "manage_inventory")
        generics.get_object_or_404(Inventory, pk=pk)
        try:
            action, created = run_with_lock_retry(lambda: stock_action(
                actor=request.user, inventory_id=pk, kind=data["kind"], quantity=data["quantity"],
                unit_id=data.get("unit"), reason=data["reason"], reference=data["reference"],
            ))
        except IntegrityError as error:
            raise Conflict("This reference was used by a request that finished first. Reload and check.") from error
        return Response(StockActionSerializer(action).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = ["id", "name", "email", "phone", "active"]


class SupplierView(generics.ListCreateAPIView):
    serializer_class = SupplierSerializer

    def get_queryset(self):
        require(self.request.user, "receive_purchase")
        return Supplier.objects.order_by("name")

    def perform_create(self, serializer):
        require(self.request.user, "manage_inventory")
        supplier = serializer.save()
        AuditEvent.objects.create(actor=self.request.user, action="SUPPLIER_CREATED", target=f"supplier:{supplier.pk}")


class SupplierDetailView(generics.RetrieveUpdateAPIView):
    serializer_class = SupplierSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_queryset(self):
        require(self.request.user, "receive_purchase")
        return Supplier.objects.all()

    def perform_update(self, serializer):
        require(self.request.user, "manage_inventory")
        supplier = serializer.save()
        AuditEvent.objects.create(
            actor=self.request.user, action="SUPPLIER_UPDATED", target=f"supplier:{supplier.pk}",
            details={"fields": sorted(serializer.validated_data)},
        )


class PurchaseLineSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="variant.sku", read_only=True)
    name = serializers.SerializerMethodField()
    track_serial = serializers.BooleanField(source="variant.track_serial", read_only=True)
    currency = serializers.CharField(source="variant.currency", read_only=True)

    class Meta:
        model = PurchaseLine
        fields = ["id", "variant", "sku", "name", "track_serial", "currency", "quantity", "received"]

    def get_name(self, line) -> str:
        return f"{line.variant.product.title} · {line.variant.name}"


class CostPurchaseLineSerializer(PurchaseLineSerializer):
    class Meta(PurchaseLineSerializer.Meta):
        fields = [*PurchaseLineSerializer.Meta.fields, "unit_cost"]


class ReceiptSummarySerializer(serializers.Serializer):
    reference = serializers.CharField()
    actor = serializers.CharField()
    created_at = serializers.DateTimeField()
    accepted = serializers.IntegerField()
    rejected = serializers.IntegerField()


class PurchaseSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    lines = serializers.SerializerMethodField()
    receipts = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrder
        fields = ["id", "number", "supplier", "supplier_name", "status", "created_at", "lines", "receipts"]

    @extend_schema_field(CostPurchaseLineSerializer(many=True))
    def get_lines(self, purchase):
        serializer = CostPurchaseLineSerializer if allowed(self.context["request"].user, "see_cost") else PurchaseLineSerializer
        return serializer(purchase.lines.all(), many=True).data

    @extend_schema_field(ReceiptSummarySerializer(many=True))
    def get_receipts(self, purchase):
        return [
            {
                "reference": receipt.reference, "actor": receipt.actor.username, "created_at": receipt.created_at,
                "accepted": sum(line.accepted for line in receipt.lines.all()),
                "rejected": sum(line.rejected for line in receipt.lines.all()),
            }
            for receipt in purchase.receipts.all()
        ]


class PurchaseLineInput(serializers.Serializer):
    variant = serializers.PrimaryKeyRelatedField(queryset=Variant.objects.filter(active=True, product__archived_at__isnull=True))
    quantity = serializers.IntegerField(min_value=1, max_value=10_000)
    unit_cost = serializers.DecimalField(min_value=0, max_digits=14, decimal_places=2)


class PurchaseInput(serializers.Serializer):
    supplier = serializers.PrimaryKeyRelatedField(queryset=Supplier.objects.filter(active=True))
    lines = PurchaseLineInput(many=True, allow_empty=False, max_length=200)

    def validate_lines(self, lines):
        if len({line["variant"].pk for line in lines}) != len(lines):
            raise ValidationError("Each SKU can appear only once per purchase.")
        for line in lines:
            if line["variant"].currency == "KHR" and line["unit_cost"] != line["unit_cost"].to_integral_value():
                raise ValidationError("KHR amounts must use whole riel.")
        return lines


def purchase_queryset():
    return PurchaseOrder.objects.select_related("supplier", "location").prefetch_related(
        "lines__variant__product", "receipts__actor", "receipts__lines",
    ).order_by("-id")


class PurchaseListView(generics.ListCreateAPIView):
    serializer_class = PurchaseSerializer

    def get_queryset(self):
        require(self.request.user, "receive_purchase")
        queryset = purchase_queryset()
        params = self.request.query_params
        if params.get("status") == "OPEN":
            queryset = queryset.filter(status__in=["OPEN", "PARTIAL"])
        elif params.get("status"):
            queryset = queryset.filter(status=params["status"][:24])
        if params.get("supplier", "").isdigit():
            queryset = queryset.filter(supplier_id=int(params["supplier"]))
        return queryset

    @extend_schema(request=PurchaseInput, responses={201: PurchaseSerializer})
    def post(self, request, *args, **kwargs):
        require(request.user, "manage_inventory")
        require(request.user, "see_cost")
        incoming = PurchaseInput(data=request.data)
        incoming.is_valid(raise_exception=True)
        purchase = create_purchase(actor=request.user, **incoming.validated_data)
        return Response(self.get_serializer(purchase_queryset().get(pk=purchase.pk)).data, status=status.HTTP_201_CREATED)


class PurchaseDetailView(generics.RetrieveAPIView):
    serializer_class = PurchaseSerializer

    def get_queryset(self):
        require(self.request.user, "receive_purchase")
        return purchase_queryset()


class UnitInput(serializers.Serializer):
    serial_number = serializers.RegexField(
        r"^[A-Za-z0-9][A-Za-z0-9./-]{2,99}$", max_length=100,
        error_messages={"invalid": "Use 3 to 100 letters, digits, dots, slashes or hyphens."},
    )
    imeis = serializers.ListField(
        child=serializers.RegexField(r"^[0-9]{15}$", error_messages={"invalid": "An IMEI has exactly 15 digits."}),
        max_length=4, default=list,
    )
    accepted = serializers.BooleanField(default=True)
    condition_grade = serializers.CharField(max_length=30, required=False, allow_blank=True)
    battery_health = serializers.IntegerField(min_value=0, max_value=100, required=False, allow_null=True)
    inspection = serializers.DictField(required=False)
    history = serializers.CharField(max_length=8000, required=False, allow_blank=True)
    warranty_months = serializers.IntegerField(min_value=0, max_value=120, required=False, allow_null=True)
    warranty_terms = serializers.CharField(max_length=5000, required=False, allow_blank=True)
    images = serializers.ListField(child=serializers.CharField(max_length=1000), max_length=15, required=False)

    def validate_serial_number(self, serial):
        return serial.upper()

    def validate_imeis(self, imeis):
        for imei in imeis:
            if not luhn_valid(imei):
                raise ValidationError(f"IMEI {imei} fails its check digit. Re-scan or re-type it.")
        return imeis

    def validate_images(self, urls):
        return validate_images(urls)


class ReceiptLineInput(serializers.Serializer):
    line = serializers.IntegerField(min_value=1)
    accepted = serializers.IntegerField(min_value=0, max_value=10_000)
    rejected = serializers.IntegerField(min_value=0, max_value=10_000, default=0)
    units = UnitInput(many=True, max_length=200, default=list)

    def validate(self, attrs):
        if not (attrs["accepted"] or attrs["rejected"]):
            raise ValidationError("Enter a received quantity.")
        return attrs


class ReceiptInput(serializers.Serializer):
    reference = serializers.CharField(max_length=100)
    lines = ReceiptLineInput(many=True, allow_empty=False, max_length=200)

    def validate_lines(self, lines):
        if len({line["line"] for line in lines}) != len(lines):
            raise ValidationError("Each purchase line can appear only once per receipt.")
        return sorted(lines, key=lambda line: line["line"])


class PurchaseReceiveView(generics.GenericAPIView):
    serializer_class = ReceiptInput

    @extend_schema(responses={200: PurchaseSerializer, 201: PurchaseSerializer})
    def post(self, request, pk):
        require(request.user, "receive_purchase")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        purchase, created = run_with_lock_retry(
            lambda: receive_purchase_safely(purchase_id=pk, actor=request.user, **serializer.validated_data),
        )
        payload = PurchaseSerializer(purchase_queryset().get(pk=purchase.pk), context=self.get_serializer_context()).data
        return Response(payload, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class CloseInput(serializers.Serializer):
    reason = serializers.CharField(max_length=240)


class PurchaseCloseView(generics.GenericAPIView):
    serializer_class = CloseInput

    @extend_schema(responses=PurchaseSerializer)
    def post(self, request, pk):
        require(request.user, "manage_inventory")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        purchase = run_with_lock_retry(
            lambda: close_purchase(purchase_id=pk, actor=request.user, reason=serializer.validated_data["reason"]),
        )
        return Response(PurchaseSerializer(purchase_queryset().get(pk=purchase.pk), context=self.get_serializer_context()).data)


class AdjustmentSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="inventory.variant.sku", read_only=True)
    requester = serializers.CharField(source="requested_by.username", read_only=True)
    reviewer = serializers.CharField(source="approved_by.username", read_only=True, allow_null=True)

    class Meta:
        model = StockAdjustment
        fields = [
            "id", "inventory", "sku", "observed_available", "counted_available", "reason", "reference", "status",
            "requested_by", "requester", "reviewer", "created_at", "reviewed_at",
        ]
        read_only_fields = ["observed_available", "status", "requested_by", "reviewed_at"]


class AdjustmentInput(serializers.Serializer):
    inventory = serializers.IntegerField(min_value=1)
    counted_available = serializers.IntegerField(min_value=0, max_value=1_000_000)
    reason = serializers.CharField(max_length=240)
    reference = serializers.CharField(max_length=120)


class AdjustmentListView(generics.ListCreateAPIView):
    serializer_class = AdjustmentSerializer

    def get_queryset(self):
        require(self.request.user, "request_adjustment")
        queryset = StockAdjustment.objects.select_related("inventory__variant", "requested_by", "approved_by").order_by("-id")
        return queryset if allowed(self.request.user, "manage_inventory") else queryset.filter(requested_by=self.request.user)

    @extend_schema(request=AdjustmentInput, responses={200: AdjustmentSerializer, 201: AdjustmentSerializer})
    def post(self, request, *args, **kwargs):
        require(request.user, "request_adjustment")
        incoming = AdjustmentInput(data=request.data)
        incoming.is_valid(raise_exception=True)
        data = incoming.validated_data
        generics.get_object_or_404(Inventory, pk=data["inventory"])
        try:
            change, created = run_with_lock_retry(lambda: request_adjustment(
                actor=request.user, inventory_id=data["inventory"], counted_available=data["counted_available"],
                reason=data["reason"], reference=data["reference"],
            ))
        except IntegrityError as error:
            raise Conflict("This reference was used by a request that finished first. Reload and check.") from error
        return Response(AdjustmentSerializer(change).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class AdjustmentReviewInput(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["APPROVED", "REJECTED"])


class AdjustmentReviewView(generics.GenericAPIView):
    serializer_class = AdjustmentReviewInput

    @extend_schema(responses=AdjustmentSerializer)
    def post(self, request, pk):
        require(request.user, "manage_inventory")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        change = run_with_lock_retry(lambda: review_adjustment(
            adjustment_id=pk, actor=request.user, decision=serializer.validated_data["decision"],
        ))
        return Response(AdjustmentSerializer(change).data)
