from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.response import Response

from .commerce_views import _my_orders
from .models import AuditEvent


ORDER_STEPS = {"PROCESSING", "SHIPPED", "READY_FOR_PICKUP"}
AUDIT_EVENTS = {
    "order.fulfill": "COMPLETED",
    "order.cancel": "CANCELLED",
    "payment.retry": "PAYMENT_RETRIED",
    "payment.resolve_mock": "PAYMENT_RECONCILED",
    "payment.resolve": "PAYMENT_RECONCILED",
}
PAYMENT_OUTCOMES = {
    "FAILED": ("FAILED", "PAYMENT_FAILED"),
    "EXPIRED": ("EXPIRED", "PAYMENT_EXPIRED"),
    "TIMEOUT": ("REVIEW", "PAYMENT_REVIEW"),
    "MISMATCH": ("REVIEW", "PAYMENT_REVIEW"),
    "LATE": ("REVIEW", "PAYMENT_REVIEW"),
    "DOUBLE_CHARGE": ("REVIEW", "PAYMENT_REVIEW"),
    "UNRESOLVED": ("REVIEW", "PAYMENT_REVIEW"),
}


def order_timeline(order):
    events = [{"id": f"order-{order.pk}", "event": "PLACED", "occurred_at": order.created_at}]
    audit_rows = AuditEvent.objects.filter(
        target=order.number, action__in=[*AUDIT_EVENTS, "order.advance", "order.return", "payment.mock", "payment.verify"],
    ).order_by("created_at", "pk").values("pk", "action", "details", "created_at")
    payment_markers = {}
    for row in audit_rows.iterator():
        action = row["action"]
        details = row["details"]
        kind = AUDIT_EVENTS.get(action)
        if action == "order.advance" and details.get("status") in ORDER_STEPS:
            kind = details["status"]
        elif action == "order.return":
            kind = "RETURNED" if details.get("order_status") == "RETURNED" else "RETURN_RECORDED"
        elif action in {"payment.mock", "payment.verify"}:
            outcome = PAYMENT_OUTCOMES.get(details.get("result"))
            if outcome:
                state, marker = outcome
                attempt = details.get("attempt_id")
                if details.get("attempt_status", state) == state and payment_markers.get(attempt) != marker:
                    payment_markers[attempt] = marker
                    kind = marker
        if kind:
            events.append({"id": f"audit-{row['pk']}", "event": kind, "occurred_at": row["created_at"]})
        if action == "order.cancel" and details.get("refund_due"):
            # D-26: a paid order that is cancelled owes the customer a refund.
            events.append({"id": f"audit-{row['pk']}-refund", "event": "REFUND_DUE", "occurred_at": row["created_at"]})

    for payment in order.payment_attempts.filter(status="PAID", verified_at__isnull=False):
        events.append({"id": f"payment-{payment.pk}", "event": "PAYMENT_VERIFIED", "occurred_at": payment.verified_at})
    for refund in order.refunds.filter(status="COMPLETED"):
        events.append({"id": f"refund-{refund.pk}", "event": "REFUND_RECORDED", "occurred_at": refund.completed_at or refund.created_at})
    return sorted(events, key=lambda event: event["occurred_at"])


class TimelineEntrySerializer(serializers.Serializer):
    id = serializers.CharField()
    event = serializers.ChoiceField(choices=sorted({
        "PLACED", "PAYMENT_VERIFIED", "RETURN_RECORDED", "RETURNED", "REFUND_DUE", "REFUND_RECORDED",
        *ORDER_STEPS, *AUDIT_EVENTS.values(), *(event for _, event in PAYMENT_OUTCOMES.values()),
    }))
    occurred_at = serializers.DateTimeField()


class OrderTimelineSerializer(serializers.Serializer):
    results = TimelineEntrySerializer(many=True)


class OrderTimelineView(generics.GenericAPIView):
    serializer_class = OrderTimelineSerializer

    def get_queryset(self):
        return _my_orders(self.request.user).prefetch_related(None)

    @extend_schema(responses=OrderTimelineSerializer)
    def get(self, request, pk):
        order = self.get_object()
        return Response(self.get_serializer({"results": order_timeline(order)}).data)
