import csv
from collections import defaultdict
from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from commerce.models import AuditEvent, Inventory, Order, OrderLine, PaymentAttempt, RefundRecord, ReturnRecord, StockMovement

from .views import require_capabilities


BUSINESS_TZ = ZoneInfo("Asia/Phnom_Penh")
REPORT_KEYS = (
    "revenue", "discounts", "refunds", "cogs", "cash_received", "unpaid_cod", "verified_gateway_receipts",
    "cod_collected",
)
CSV_COLUMNS = ["period", "channel", "currency", "quantity", *REPORT_KEYS, "net_sales", "gross_profit"]


class ReportFilters(serializers.Serializer):
    start = serializers.DateField(required=False)
    end = serializers.DateField(required=False)
    group = serializers.ChoiceField(choices=["day", "week", "month", "year"], default="day")
    output = serializers.ChoiceField(choices=["json", "csv"], default="json")

    def validate(self, values):
        end = values.setdefault("end", timezone.localdate(timezone=BUSINESS_TZ))
        start = values.setdefault("start", end.replace(day=1))
        if end < start:
            raise serializers.ValidationError("The end date must follow the start date.")
        if (end - start).days > 1096 or end.year > 9998:
            raise serializers.ValidationError("Choose a report range of three years or less.")
        return values


def report_period(timestamp, group):
    day = timezone.localdate(timestamp, timezone=BUSINESS_TZ)
    if group == "week":
        day -= timedelta(days=day.weekday())
    elif group == "month":
        day = day.replace(day=1)
    elif group == "year":
        day = day.replace(month=1, day=1)
    return day.isoformat()


def report_bounds(filters):
    return (
        datetime.combine(filters["start"], time.min, BUSINESS_TZ),
        datetime.combine(filters["end"] + timedelta(days=1), time.min, BUSINESS_TZ),
    )


def sales_report(filters):
    start, end = report_bounds(filters)
    group = filters["group"]
    totals = defaultdict(lambda: dict.fromkeys(REPORT_KEYS, Decimal(0)) | {"quantity": 0})
    sales = Order.objects.filter(fulfilled_at__gte=start, fulfilled_at__lt=end).values(
        "fulfilled_at", "channel", "currency", "subtotal", "shipping", "discount", "total", "payment_status",
        "payment_method",
    )
    for sale in sales.iterator():
        row = totals[report_period(sale["fulfilled_at"], group), sale["channel"], sale["currency"]]
        row["revenue"] += sale["subtotal"] + sale["shipping"]
        row["discounts"] += sale["discount"]
        if sale["payment_method"] == "COD" and sale["payment_status"] in {"UNPAID", "PENDING"}:
            row["unpaid_cod"] += sale["total"]

    lines = OrderLine.objects.filter(order__fulfilled_at__gte=start, order__fulfilled_at__lt=end).values(
        "order__fulfilled_at", "order__channel", "order__currency", "quantity", "unit_cost",
    )
    for line in lines.iterator():
        row = totals[
            report_period(line["order__fulfilled_at"], group), line["order__channel"], line["order__currency"],
        ]
        row["quantity"] += line["quantity"]
        row["cogs"] += line["unit_cost"] * line["quantity"]

    restocks = ReturnRecord.objects.filter(status="ACCEPTED", disposition="RESTOCK", created_at__gte=start,
                                           created_at__lt=end).values(
        "created_at", "order__channel", "order__currency", "quantity", "line__unit_cost",
    )
    for restock in restocks.iterator():
        row = totals[report_period(restock["created_at"], group), restock["order__channel"], restock["order__currency"]]
        row["cogs"] -= restock["line__unit_cost"] * restock["quantity"]

    # Refunds of unapplied charges and pre-sale cancellations belong in the payments
    # ledger only. They cannot reduce revenue from fulfilled merchandise.
    refunds = RefundRecord.objects.filter(
        status="COMPLETED", order__fulfilled_at__isnull=False, attempt__status="PAID",
    ).annotate(
        posted=Coalesce("completed_at", "created_at"),
    ).filter(posted__gte=start, posted__lt=end).values("posted", "order__channel", "currency", "amount")
    for refund in refunds.iterator():
        row = totals[report_period(refund["posted"], group), refund["order__channel"], refund["currency"]]
        row["refunds"] += refund["amount"]

    payments = PaymentAttempt.objects.filter(verified_at__gte=start, verified_at__lt=end).values(
        "verified_at", "order__channel", "currency", "amount", "method",
    )
    for payment in payments.iterator():
        row = totals[report_period(payment["verified_at"], group), payment["order__channel"], payment["currency"]]
        metric = {"KHQR_MOCK": "verified_gateway_receipts", "KHQR": "verified_gateway_receipts",
                  "COD": "cod_collected"}.get(payment["method"], "cash_received")
        row[metric] += payment["amount"]

    rows = []
    for (period, channel, currency), row in sorted(totals.items()):
        net = row["revenue"] - row["discounts"] - row["refunds"]
        rows.append({"period": period, "channel": channel, "currency": currency, "quantity": row["quantity"],
                     **{metric: format(row[metric], ".2f") for metric in REPORT_KEYS},
                     "net_sales": format(net, ".2f"), "gross_profit": format(net - row["cogs"], ".2f")})
    return rows


class SalesReportView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(parameters=[ReportFilters], responses={
        (200, "application/json"): inline_serializer(name="SalesReport", fields={
            "start": serializers.DateField(), "end": serializers.DateField(), "timezone": serializers.CharField(),
            "rows": inline_serializer(name="SalesReportRow", many=True, fields={
                "period": serializers.DateField(), "channel": serializers.CharField(),
                "currency": serializers.CharField(), "quantity": serializers.IntegerField(),
                **{key: serializers.CharField() for key in [*REPORT_KEYS, "net_sales", "gross_profit"]},
            }),
        }),
        (200, "text/csv"): OpenApiTypes.STR,
    })
    def get(self, request):
        require_capabilities(request.user, "view_reports", "see_cost")
        serializer = ReportFilters(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        filters = serializer.validated_data
        rows = sales_report(filters)
        if filters["output"] == "csv":
            AuditEvent.objects.create(actor=request.user, action="report.export", target="sales",
                                      details={"start": str(filters["start"]), "end": str(filters["end"]),
                                               "group": filters["group"]})
            response = HttpResponse(content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = 'attachment; filename="smcs-sales.csv"'
            writer = csv.DictWriter(response, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
            return response
        return Response({"start": filters["start"], "end": filters["end"], "timezone": str(BUSINESS_TZ), "rows": rows})


class InventoryReportView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=inline_serializer(name="InventoryReport", fields={
        "balances": serializers.ListField(child=serializers.DictField()),
        "recent_movements": serializers.ListField(child=serializers.DictField()),
    }))
    def get(self, request):
        require_capabilities(request.user, "read_inventory")
        balances = Inventory.objects.select_related("variant__product", "location").order_by("variant__sku", "id")
        movements = StockMovement.objects.select_related("variant").order_by("-created_at", "-id")[:50]
        return Response({
            "balances": [{"id": balance.pk, "sku": balance.variant.sku, "name": balance.variant.product.title,
                          "location": str(balance.location), "on_hand": balance.on_hand, "reserved": balance.reserved,
                          "available": balance.available, "low_stock": balance.available <= balance.low_stock_threshold}
                         for balance in balances[:250]],
            "recent_movements": [{"id": movement.pk, "sku": movement.variant.sku, "kind": movement.kind,
                                  "quantity": movement.quantity, "reason": movement.reason,
                                  "created_at": movement.created_at} for movement in movements],
        })


class StatementRowSerializer(serializers.Serializer):
    provider_reference = serializers.CharField(max_length=120)
    currency = serializers.ChoiceField(choices=["USD", "KHR"])
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))


class StatementSerializer(ReportFilters):
    entries = StatementRowSerializer(many=True, max_length=1000)

    def validate_entries(self, rows):
        references = {row["provider_reference"] for row in rows}
        if len(references) != len(rows):
            raise serializers.ValidationError("Provider references must be unique within the statement.")
        return rows


class ReconciliationView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(parameters=[ReportFilters], responses=inline_serializer(name="PaymentReconciliationAttempts", fields={
        "results": serializers.ListField(child=serializers.DictField()),
    }))
    def get(self, request):
        require_capabilities(request.user, "manage_payments")
        serializer = ReportFilters(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        start, end = report_bounds(serializer.validated_data)
        keys = ("id", "order_id", "provider", "provider_reference", "amount", "currency", "status", "reason",
                "verified_at")
        attempts = PaymentAttempt.objects.filter(created_at__gte=start, created_at__lt=end).order_by("-created_at")
        return Response({"results": [row | {"amount": format(row["amount"], ".2f")}
                                     for row in attempts.values(*keys)[:250]]})

    @extend_schema(request=StatementSerializer, responses=inline_serializer(name="PaymentStatementComparison", fields={
        "results": inline_serializer(name="StatementComparisonRow", many=True, fields={
            "provider_reference": serializers.CharField(), "status": serializers.CharField(),
        }),
    }))
    def post(self, request):
        require_capabilities(request.user, "manage_payments")
        serializer = StatementSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        filters = serializer.validated_data
        start, end = report_bounds(filters)
        statement = {row["provider_reference"]: row for row in filters["entries"]}
        verified = PaymentAttempt.objects.filter(
            verified_at__gte=start, verified_at__lt=end, method__in=["KHQR", "KHQR_MOCK"],
        )
        system = {attempt.provider_reference: attempt for attempt in verified}
        results = []
        for reference in sorted(statement.keys() | system.keys()):
            imported, recorded = statement.get(reference), system.get(reference)
            if recorded is None:
                state = "MISSING_IN_SYSTEM"
            elif imported is None:
                state = "MISSING_IN_STATEMENT"
            elif imported["amount"] != recorded.amount or imported["currency"] != recorded.currency:
                state = "AMOUNT_OR_CURRENCY_MISMATCH"
            else:
                state = "MATCHED"
            results.append({"provider_reference": reference, "status": state})
        AuditEvent.objects.create(actor=request.user, action="payment.reconcile", target="statement",
                                  details={"row_count": len(statement), "matched": sum(
                                      row["status"] == "MATCHED" for row in results)})
        return Response({"results": results})
