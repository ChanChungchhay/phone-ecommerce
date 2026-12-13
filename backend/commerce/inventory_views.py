import hashlib
import json
import uuid

from django.db import IntegrityError, transaction
from django.db.models import Count, F, Q
from django.utils import timezone
from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import generics, serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .access import allowed
from .catalog_views import validate_images
from .models import (
    AuditEvent, DeviceIdentifier, DeviceUnit, Inventory, Location, PurchaseLine, PurchaseOrder, PurchaseReceipt,
    ReceiptLine, StockAdjustment, StockMovement, Supplier, Variant,
)


def require(user, capability):
    if not allowed(user, capability):
        raise PermissionDenied()


def stock_event(stock, *, actor, kind, quantity, before, reference, reason):
    StockMovement.objects.create(
        actor=actor, variant=stock.variant, location=stock.location, kind=kind, quantity=quantity,
        before_on_hand=before, after_on_hand=stock.on_hand, before_reserved=stock.reserved,
        after_reserved=stock.reserved, reference=reference, reason=reason,
    )


class InventorySerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="variant.sku", read_only=True)
    product = serializers.CharField(source="variant.product.title", read_only=True)
    name = serializers.CharField(source="variant.name", read_only=True)
    location = serializers.CharField(source="location.name", read_only=True)
    track_serial = serializers.BooleanField(source="variant.track_serial", read_only=True)
    available = serializers.IntegerField(read_only=True)
    quarantined = serializers.IntegerField(source="quarantined_quantity", read_only=True)

    class Meta:
        model = Inventory
        fields = [
            "id", "variant", "sku", "product", "name", "location", "on_hand", "reserved", "available",
            "low_stock_threshold", "track_serial", "quarantined",
        ]


class InventoryListView(generics.ListAPIView):
    serializer_class = InventorySerializer

    def get_queryset(self):
        require(self.request.user, "read_inventory")
        queryset = Inventory.objects.select_related("variant__product", "location").annotate(
            quarantined_quantity=F("quarantined") + Count("variant__units", filter=Q(
                variant__units__status__in=["QUARANTINED", "DAMAGED"], variant__units__location_id=F("location_id"),
            )),
        ).order_by("variant__product__title", "variant__sku")
        term = self.request.query_params.get("search", "").strip()[:120]
        if term:
            queryset = queryset.filter(Q(variant__sku__icontains=term) | Q(variant__product__title__icontains=term))
        return queryset


class UnitSerializer(serializers.ModelSerializer):
    serial_number = serializers.SerializerMethodField()

    class Meta:
        model = DeviceUnit
        fields = ["id", "serial_number", "status", "condition_grade", "battery_health", "warranty_months"]

    def get_serial_number(self, unit) -> str:
        if allowed(self.context["request"].user, "receive_purchase") or unit.status == DeviceUnit.Status.AVAILABLE:
            return unit.serial_number
        return "••••" + unit.serial_number[-4:]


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
        return queryset.order_by("id")


class MovementSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="variant.sku", read_only=True)
    actor = serializers.CharField(source="actor.username", read_only=True)

    class Meta:
        model = StockMovement
        fields = [
            "id", "sku", "kind", "quantity", "before_on_hand", "after_on_hand", "before_reserved", "after_reserved",
            "actor", "reference", "reason", "created_at",
        ]


class InventoryMovementsView(generics.ListAPIView):
    serializer_class = MovementSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return StockMovement.objects.none()
        if not (allowed(self.request.user, "manage_inventory") or allowed(self.request.user, "request_adjustment")):
            raise PermissionDenied()
        stock = generics.get_object_or_404(Inventory, pk=self.kwargs["pk"])
        return StockMovement.objects.select_related("actor", "variant").filter(
            variant_id=stock.variant_id, location_id=stock.location_id,
        )


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = ["id", "name", "email", "phone", "active"]


class SupplierView(generics.ListCreateAPIView):
    serializer_class = SupplierSerializer

    def get_queryset(self):
        require(self.request.user, "receive_purchase")
        return Supplier.objects.order_by("name")

    @transaction.atomic
    def perform_create(self, serializer):
        require(self.request.user, "manage_inventory")
        supplier = serializer.save()
        AuditEvent.objects.create(actor=self.request.user, action="SUPPLIER_CREATED", target=f"supplier:{supplier.pk}")


class PurchaseLineSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="variant.sku", read_only=True)

    class Meta:
        model = PurchaseLine
        fields = ["id", "variant", "sku", "quantity", "received"]


class CostPurchaseLineSerializer(PurchaseLineSerializer):
    class Meta(PurchaseLineSerializer.Meta):
        fields = [*PurchaseLineSerializer.Meta.fields, "unit_cost"]


class PurchaseSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    lines = serializers.SerializerMethodField()

    class Meta:
        model = PurchaseOrder
        fields = ["id", "number", "supplier", "supplier_name", "status", "created_at", "lines"]

    @extend_schema_field(CostPurchaseLineSerializer(many=True))
    def get_lines(self, purchase):
        serializer = CostPurchaseLineSerializer if allowed(self.context["request"].user, "see_cost") else PurchaseLineSerializer
        return serializer(purchase.lines.all(), many=True).data


class PurchaseLineInput(serializers.Serializer):
    variant = serializers.PrimaryKeyRelatedField(queryset=Variant.objects.filter(active=True))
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
    return PurchaseOrder.objects.select_related("supplier", "location").prefetch_related("lines__variant").order_by("-id")


class PurchaseListView(generics.ListCreateAPIView):
    serializer_class = PurchaseSerializer

    def get_queryset(self):
        require(self.request.user, "receive_purchase")
        return purchase_queryset()

    @extend_schema(request=PurchaseInput, responses={201: PurchaseSerializer})
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        require(request.user, "manage_inventory")
        require(request.user, "see_cost")
        serializer = PurchaseInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        location, _ = Location.objects.get_or_create(code="MAIN", defaults={"name": "Main Store"})
        purchase = PurchaseOrder.objects.create(
            number=f"PO-{uuid.uuid4().hex.upper()}", supplier=serializer.validated_data["supplier"],
            actor=request.user, location=location,
        )
        PurchaseLine.objects.bulk_create([PurchaseLine(purchase=purchase, **line) for line in serializer.validated_data["lines"]])
        AuditEvent.objects.create(actor=request.user, action="PURCHASE_CREATED", target=f"purchase:{purchase.pk}")
        return Response(self.get_serializer(purchase_queryset().get(pk=purchase.pk)).data, status=status.HTTP_201_CREATED)


class UnitInput(serializers.Serializer):
    serial_number = serializers.CharField(max_length=100)
    imeis = serializers.ListField(child=serializers.RegexField(r"^[0-9]{15}$"), max_length=4, default=list)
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


def receive_units(variant, location, values):
    units = []
    for data in values:
        data = data.copy()
        state = DeviceUnit.Status.AVAILABLE if data.pop("accepted") else DeviceUnit.Status.QUARANTINED
        identifiers = [("SERIAL", data["serial_number"]), *(("IMEI", imei) for imei in data["imeis"])]
        unit = DeviceUnit.objects.create(variant=variant, location=location, status=state, **data)
        DeviceIdentifier.objects.bulk_create([DeviceIdentifier(unit=unit, kind=kind, value=value) for kind, value in identifiers])
        units.append(unit)
    return units


@transaction.atomic
def receive_purchase(*, purchase_id, actor, reference, lines):
    purchase = generics.get_object_or_404(PurchaseOrder.objects.select_for_update(), pk=purchase_id)
    signature = hashlib.sha256(json.dumps(lines, sort_keys=True).encode()).hexdigest()
    previous = purchase.receipts.filter(reference=reference).first()
    if previous:
        if previous.signature != signature:
            raise ValidationError({"reference": "This reference was used for different quantities or units."})
        return purchase, False
    if purchase.status not in {"OPEN", "PARTIAL"}:
        raise ValidationError("This purchase order is closed.")
    purchase_lines = purchase.lines.in_bulk([item["line"] for item in lines])
    if len(purchase_lines) != len(lines):
        raise ValidationError("One or more purchase lines do not belong to this order.")
    receipt = PurchaseReceipt.objects.create(purchase=purchase, actor=actor, reference=reference, signature=signature)
    location = purchase.location
    for values in sorted(lines, key=lambda item: purchase_lines[item["line"]].variant_id):
        line = purchase_lines[values["line"]]
        stock, _ = Inventory.objects.select_for_update().get_or_create(variant_id=line.variant_id, location=location)
        variant = Variant.objects.get(pk=line.variant_id)
        accepted, rejected, unit_data = values["accepted"], values["rejected"], values["units"]
        total = accepted + rejected
        if line.received + total > line.quantity:
            raise ValidationError(f"Receipt exceeds ordered quantity for {variant.sku}.")
        if variant.track_serial and (len(unit_data) != total or sum(unit["accepted"] for unit in unit_data) != accepted):
            raise ValidationError(f"Record one unit and its inspection outcome for each received {variant.sku}.")
        if unit_data and not variant.track_serial:
            raise ValidationError(f"{variant.sku} is quantity tracked.")
        before = stock.on_hand
        stock.on_hand += accepted
        if not variant.track_serial:
            stock.quarantined += rejected
        stock.save(update_fields=["on_hand", "quarantined"])
        line.received += total
        line.save(update_fields=["received"])
        received = ReceiptLine.objects.create(receipt=receipt, purchase_line=line, accepted=accepted, rejected=rejected)
        if unit_data:
            received.units.set(receive_units(variant, location, unit_data))
        stock_event(
            stock, actor=actor, kind="RECEIPT", quantity=accepted, before=before,
            reference=purchase.number, reason=f"Receipt {reference}: {accepted} accepted, {rejected} quarantined",
        )
    purchase.status = "PARTIAL" if purchase.lines.filter(received__lt=F("quantity")).exists() else "RECEIVED"
    purchase.save(update_fields=["status"])
    AuditEvent.objects.create(
        actor=actor, action="PURCHASE_RECEIVED", target=f"purchase:{purchase.pk}", details={"reference": reference},
    )
    return purchase, True


class PurchaseReceiveView(generics.GenericAPIView):
    serializer_class = ReceiptInput

    @extend_schema(responses={200: PurchaseSerializer, 201: PurchaseSerializer})
    def post(self, request, pk):
        require(request.user, "receive_purchase")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            purchase, created = receive_purchase(purchase_id=pk, actor=request.user, **serializer.validated_data)
        except IntegrityError as error:
            raise ValidationError("A serial number or IMEI already exists. No stock was received.") from error
        payload = PurchaseSerializer(purchase_queryset().get(pk=purchase.pk), context=self.get_serializer_context()).data
        return Response(payload, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class AdjustmentSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="inventory.variant.sku", read_only=True)

    class Meta:
        model = StockAdjustment
        fields = [
            "id", "inventory", "sku", "observed_available", "counted_available", "reason", "status", "created_at", "reviewed_at",
        ]
        read_only_fields = ["observed_available", "status", "reviewed_at"]

    def validate_inventory(self, stock):
        if stock.variant.track_serial:
            raise ValidationError("Serialized stock requires a device-level adjustment.")
        return stock


class AdjustmentListView(generics.ListCreateAPIView):
    serializer_class = AdjustmentSerializer

    def get_queryset(self):
        require(self.request.user, "request_adjustment")
        queryset = StockAdjustment.objects.select_related("inventory__variant").order_by("-id")
        return queryset if allowed(self.request.user, "manage_inventory") else queryset.filter(requested_by=self.request.user)

    @transaction.atomic
    def perform_create(self, serializer):
        require(self.request.user, "request_adjustment")
        stock = Inventory.objects.select_for_update().get(pk=serializer.validated_data["inventory"].pk)
        if stock.available == serializer.validated_data["counted_available"]:
            raise ValidationError({"counted_available": "The count already matches available stock."})
        change = serializer.save(requested_by=self.request.user, observed_available=stock.available)
        AuditEvent.objects.create(actor=self.request.user, action="STOCK_COUNT_REQUESTED", target=f"adjustment:{change.pk}")


class AdjustmentReviewInput(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["APPROVED", "REJECTED"])


class AdjustmentReviewView(generics.GenericAPIView):
    serializer_class = AdjustmentReviewInput

    @extend_schema(responses=AdjustmentSerializer)
    @transaction.atomic
    def post(self, request, pk):
        require(request.user, "manage_inventory")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        change = generics.get_object_or_404(StockAdjustment.objects.select_for_update(), pk=pk)
        decision = serializer.validated_data["decision"]
        if change.status == decision:
            return Response(AdjustmentSerializer(change).data)
        if change.status != "PENDING":
            raise ValidationError("This request was already reviewed.")
        if decision == "APPROVED":
            stock = Inventory.objects.select_for_update().get(pk=change.inventory_id)
            if stock.available != change.observed_available:
                raise ValidationError("Stock changed since this count. Request a new count.")
            before = stock.on_hand
            delta = change.counted_available - change.observed_available
            stock.on_hand += delta
            stock.save(update_fields=["on_hand"])
            stock_event(stock, actor=request.user, kind="ADJUSTMENT", quantity=delta, before=before,
                        reference=f"adjustment:{change.pk}", reason=change.reason)
        change.status = decision
        change.approved_by = request.user
        change.reviewed_at = timezone.now()
        change.save(update_fields=["status", "approved_by", "reviewed_at"])
        AuditEvent.objects.create(actor=request.user, action=f"STOCK_COUNT_{decision}", target=f"adjustment:{change.pk}")
        return Response(AdjustmentSerializer(change).data)
