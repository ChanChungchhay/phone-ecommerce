from drf_spectacular.utils import extend_schema, extend_schema_field
from rest_framework import generics, serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .access import allowed
from .inventory_views import require
from .models import DeviceUnit, SerializedStockCount
from .serialized_counts import count_discrepancies, inspect_unit, review_count, start_count, submit_count
from .stock import run_with_lock_retry


class CountUnitSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    serial_number = serializers.CharField()
    status = serializers.ChoiceField(choices=DeviceUnit.Status.choices)
    in_transit = serializers.BooleanField()
    expected_present = serializers.BooleanField()


class CountSnapshotSerializer(serializers.Serializer):
    inventory = serializers.IntegerField()
    sku = serializers.CharField()
    on_hand = serializers.IntegerField()
    reserved = serializers.IntegerField()
    snapshot_token = serializers.CharField()
    units = CountUnitSerializer(many=True)


class CountDiscrepancySerializer(serializers.Serializer):
    missing = CountUnitSerializer(many=True)
    found = CountUnitSerializer(many=True)
    reservation_conflicts = CountUnitSerializer(many=True)


class CountSerializer(serializers.ModelSerializer):
    sku = serializers.CharField(source="inventory.variant.sku", read_only=True)
    requester = serializers.CharField(source="requested_by.username", read_only=True)
    reviewer = serializers.CharField(source="reviewed_by.username", read_only=True, allow_null=True)
    discrepancies = serializers.SerializerMethodField()
    observed_count = serializers.SerializerMethodField()

    class Meta:
        model = SerializedStockCount
        fields = [
            "id", "inventory", "sku", "requested_by", "requester", "reviewed_by", "reviewer", "reason", "status",
            "created_at", "reviewed_at", "discrepancies", "observed_count",
        ]

    @extend_schema_field(CountDiscrepancySerializer)
    def get_discrepancies(self, count):
        values = count_discrepancies(count.snapshot, count.observed_unit_ids)
        return CountDiscrepancySerializer(values).data

    def get_observed_count(self, count) -> int:
        return len(count.observed_unit_ids)


class CountRequestSerializer(serializers.Serializer):
    snapshot_token = serializers.RegexField(r"^[0-9a-f]{64}$")
    reference = serializers.CharField(max_length=120)
    observed_unit_ids = serializers.ListField(child=serializers.IntegerField(min_value=1), allow_empty=True)
    reason = serializers.CharField(max_length=240)

    def validate_observed_unit_ids(self, observed):
        if len(set(observed)) != len(observed):
            raise ValidationError("Record each device only once.")
        return sorted(observed)


def count_queryset():
    return SerializedStockCount.objects.select_related("inventory__variant", "requested_by", "reviewed_by")


class SerializedCountInventoryView(generics.GenericAPIView):
    serializer_class = CountRequestSerializer

    @extend_schema(responses=CountSnapshotSerializer)
    def get(self, request, pk):
        if not (allowed(request.user, "request_adjustment") or allowed(request.user, "manage_inventory")):
            raise PermissionDenied()
        return Response(CountSnapshotSerializer(start_count(pk)).data)

    @extend_schema(responses={200: CountSerializer, 201: CountSerializer})
    def post(self, request, pk):
        require(request.user, "request_adjustment")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        count, created = run_with_lock_retry(lambda: submit_count(
            inventory_id=pk, actor=request.user, reference=values["reference"], token=values["snapshot_token"],
            observed_unit_ids=values["observed_unit_ids"], reason=values["reason"],
        ))
        return Response(CountSerializer(count).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class SerializedCountListView(generics.ListAPIView):
    serializer_class = CountSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return SerializedStockCount.objects.none()
        queryset = count_queryset()
        if allowed(self.request.user, "manage_inventory"):
            return queryset
        require(self.request.user, "request_adjustment")
        return queryset.filter(requested_by=self.request.user)


class CountReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=[SerializedStockCount.Status.APPROVED, SerializedStockCount.Status.REJECTED])


class SerializedCountReviewView(generics.GenericAPIView):
    serializer_class = CountReviewSerializer

    @extend_schema(responses=CountSerializer)
    def post(self, request, pk):
        require(request.user, "manage_inventory")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        count = run_with_lock_retry(lambda: review_count(count_id=pk, actor=request.user, **serializer.validated_data))
        return Response(CountSerializer(count).data)


class UnitInspectionSerializer(serializers.Serializer):
    disposition = serializers.ChoiceField(choices=[DeviceUnit.Status.AVAILABLE, DeviceUnit.Status.DAMAGED])
    reason = serializers.CharField(max_length=240)
    reference = serializers.CharField(max_length=120)


class InspectedUnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeviceUnit
        fields = ["id", "serial_number", "status"]


class SerializedUnitInspectionView(generics.GenericAPIView):
    serializer_class = UnitInspectionSerializer

    @extend_schema(responses=InspectedUnitSerializer)
    def post(self, request, pk, unit_id):
        require(request.user, "manage_inventory")
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        unit = run_with_lock_retry(
            lambda: inspect_unit(inventory_id=pk, unit_id=unit_id, actor=request.user, **serializer.validated_data),
        )
        return Response(InspectedUnitSerializer(unit).data)
