"""Staff-only payment ledger. No event payloads, secrets, customer details or raw evidence."""

from datetime import date
from decimal import Decimal

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from operations.views import ShiftSerializer

from .models import PaymentAttempt, PaymentEvent, PaymentException, PaymentJob, RefundRecord, SettlementRecord
from .reconciliation import (
    acknowledge_exception, daily_preview, payment_rows, record_settlement, require_payments, validate_statement_reference,
)
from .access import allowed
from .services import mock_payments_enabled
from .stock import run_with_lock_retry


class PaymentFilters(serializers.Serializer):
    day = serializers.DateField(default=timezone.localdate)
    scope = serializers.ChoiceField(choices=["day", "open", "pending", "all"], default="day")
    search = serializers.CharField(max_length=120, allow_blank=True, default="")
    page = serializers.IntegerField(min_value=1, max_value=1_000_000, default=1)

    def validate_day(self, value):
        if not date(1000, 1, 2) <= value < date.max:
            raise serializers.ValidationError("Select a valid business date.")
        return value


class PaymentSummary(serializers.ModelSerializer):
    order_number = serializers.CharField(source="order.number")
    payment_status = serializers.CharField(source="order.payment_status")
    has_exception = serializers.BooleanField()

    class Meta:
        model = PaymentAttempt
        fields = ["id", "order_id", "order_number", "payment_status", "method", "provider", "provider_reference",
                  "amount", "currency", "status", "verified_at", "created_at", "has_exception"]


class DailyBalance(serializers.Serializer):
    rail = serializers.CharField()
    currency = serializers.CharField()
    captured = serializers.DecimalField(max_digits=28, decimal_places=2)
    refunded = serializers.DecimalField(max_digits=28, decimal_places=2)
    net = serializers.DecimalField(max_digits=28, decimal_places=2)
    recorded = serializers.DecimalField(max_digits=28, decimal_places=2, allow_null=True)
    difference = serializers.DecimalField(max_digits=28, decimal_places=2, allow_null=True)


class ReconciliationPage(serializers.Serializer):
    day = serializers.DateField()
    count = serializers.IntegerField()
    page_size = serializers.IntegerField()
    open_count = serializers.IntegerField()
    results = PaymentSummary(many=True)
    balances = DailyBalance(many=True)
    shifts = ShiftSerializer(many=True)


class LedgerEvent(serializers.ModelSerializer):
    class Meta:
        model = PaymentEvent
        fields = ["id", "kind", "amount", "currency", "created_at"]


class ExceptionSummary(serializers.ModelSerializer):
    evidence_recorded = serializers.SerializerMethodField()

    class Meta:
        model = PaymentException
        fields = ["id", "kind", "status", "reason", "created_at", "resolved_at", "resolved_by_id", "evidence_recorded"]

    def get_evidence_recorded(self, issue) -> bool:
        return bool(issue.evidence)


class LedgerRefund(serializers.ModelSerializer):
    class Meta:
        model = RefundRecord
        fields = ["id", "provider_reference", "amount", "currency", "status", "created_at", "completed_at"]


class SettlementSummary(serializers.ModelSerializer):
    class Meta:
        model = SettlementRecord
        fields = ["id", "kind", "reference", "amount", "currency", "refund_id", "actor_id", "business_date", "created_at"]


class LedgerJob(serializers.ModelSerializer):
    class Meta:
        model = PaymentJob
        fields = ["id", "kind", "state", "tries", "due_at"]


class PaymentDetail(PaymentSummary):
    events = LedgerEvent(many=True)
    exceptions = ExceptionSummary(many=True)
    refunds = LedgerRefund(many=True)
    settlements = SettlementSummary(many=True)
    jobs = LedgerJob(many=True)
    mock_enabled = serializers.SerializerMethodField()
    can_resolve = serializers.SerializerMethodField()
    remitted = serializers.SerializerMethodField()

    class Meta(PaymentSummary.Meta):
        fields = PaymentSummary.Meta.fields + ["events", "exceptions", "refunds", "settlements", "jobs",
                                               "mock_enabled", "can_resolve", "remitted", "reason", "retry_of_id"]

    def get_mock_enabled(self, attempt) -> bool:
        return attempt.provider == "mock" and mock_payments_enabled()

    def get_can_resolve(self, attempt) -> bool:
        """Whether the viewer may close this attempt's review: payment staff for the simulator, the owner for KHQR."""
        user = self.context.get("user")
        if user is None:
            return False
        if attempt.provider == "mock":
            return mock_payments_enabled() and allowed(user, "manage_payments")
        return attempt.provider == "payway" and allowed(user, "resolve_provider_payments")

    def get_remitted(self, attempt) -> bool:
        return attempt.method == "COD" and hasattr(attempt.order, "courier_remittance")


class EvidenceInput(serializers.Serializer):
    evidence = serializers.CharField(min_length=3, max_length=120)


class SettlementInput(EvidenceInput):
    reference = serializers.CharField(max_length=120, validators=[validate_statement_reference])
    currency = serializers.ChoiceField(choices=["USD", "KHR"])
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    refund_id = serializers.IntegerField(min_value=1, required=False)
    business_date = serializers.DateField(required=False)

    def validate_business_date(self, value):
        if value.year < 1000:
            raise serializers.ValidationError("Select a valid statement date.")
        return value


class LedgerView(APIView):
    """Payment access is separate from access to order contact and inventory information."""

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_payments(request.user)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response


class PaymentListView(LedgerView):
    @extend_schema(operation_id="admin_payments_list", parameters=[PaymentFilters], responses=ReconciliationPage)
    def get(self, request):
        query = PaymentFilters(data=request.query_params)
        query.is_valid(raise_exception=True)
        filters = query.validated_data
        day, size = filters["day"], 25
        start = (filters["page"] - 1) * size
        attempts = payment_rows(day, filters["scope"], filters["search"])
        balances, shifts = daily_preview(day)
        return Response(ReconciliationPage({
            "day": day, "page_size": size, "count": attempts.count(), "results": attempts[start:start + size],
            "open_count": PaymentException.objects.filter(status="OPEN").values("attempt_id").distinct().count(),
            "balances": balances, "shifts": shifts,
        }).data)


class PaymentDetailView(LedgerView):
    @extend_schema(responses=PaymentDetail)
    def get(self, request, pk):
        attempt = get_object_or_404(payment_rows(timezone.localdate(), "all", ""), pk=pk)
        return Response(PaymentDetail(attempt, context={"user": request.user}).data)


class SettlementView(LedgerView):
    @extend_schema(request=SettlementInput, responses={200: SettlementSummary, 201: SettlementSummary})
    def post(self, request, pk):
        incoming = SettlementInput(data=request.data)
        incoming.is_valid(raise_exception=True)
        record, created = run_with_lock_retry(lambda: record_settlement(request.user, pk, incoming.validated_data))
        return Response(SettlementSummary(record).data, status=201 if created else 200)


class AcknowledgeView(LedgerView):
    @extend_schema(request=EvidenceInput, responses=ExceptionSummary)
    def post(self, request, pk):
        incoming = EvidenceInput(data=request.data)
        incoming.is_valid(raise_exception=True)
        issue = run_with_lock_retry(lambda: acknowledge_exception(request.user, pk, incoming.validated_data["evidence"]))
        return Response(ExceptionSummary(issue).data)
