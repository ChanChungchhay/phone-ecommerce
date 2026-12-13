from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from commerce.access import allowed
from commerce.models import AuditEvent

from .models import NotificationDelivery, OrderEmailPreference
from .notifications import MAX_ATTEMPTS, Channel, State, destination_key, order_email


class PreferenceSerializer(serializers.Serializer):
    email_enabled = serializers.BooleanField()
    email_available = serializers.BooleanField(read_only=True)


class NotificationPreferencesView(APIView):
    def _preference(self, user):
        email = order_email(user)
        active = bool(email and OrderEmailPreference.objects.filter(
            user=user, destination_key=destination_key(Channel.EMAIL, email),
        ).exists())
        return Response({"email_enabled": active, "email_available": bool(email and settings.SMCS_EMAIL_NOTIFICATIONS_ENABLED)})

    @extend_schema(responses=PreferenceSerializer)
    def get(self, request):
        return self._preference(request.user)

    @extend_schema(request=PreferenceSerializer, responses=PreferenceSerializer)
    def patch(self, request):
        serializer = PreferenceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data["email_enabled"]:
            email = order_email(request.user)
            if not email or not settings.SMCS_EMAIL_NOTIFICATIONS_ENABLED:
                raise ValidationError({"email_enabled": "Order email is unavailable for this account."})
            OrderEmailPreference.objects.update_or_create(user=request.user, defaults={"destination_key": destination_key(Channel.EMAIL, email)})
        else:
            OrderEmailPreference.objects.filter(user=request.user).delete()
        return self._preference(request.user)


class DeliverySerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationDelivery
        fields = ["id", "order_id", "channel", "event", "state", "attempts", "available_at", "completed_at", "last_result", "created_at"]


def _require_delivery_access(user):
    if not allowed(user, "manage_notifications"):
        raise PermissionDenied()


class DeliveryListView(generics.ListAPIView):
    serializer_class = DeliverySerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return NotificationDelivery.objects.none()
        _require_delivery_access(self.request.user)
        rows = NotificationDelivery.objects.order_by("-created_at", "-pk")
        state = self.request.query_params.get("state")
        if state:
            if state not in State.values:
                raise ValidationError({"state": "Unknown notification delivery state."})
            return rows.filter(state=state)
        return rows


class DeliveryResolutionSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=["DELIVERY_CONFIRMED", "NOT_DELIVERED_CONFIRMED", "CLOSE_WITHOUT_RETRY"])


class DeliveryResolutionView(APIView):
    @extend_schema(request=DeliveryResolutionSerializer, responses=DeliverySerializer)
    @transaction.atomic
    def post(self, request, pk):
        _require_delivery_access(request.user)
        serializer = DeliveryResolutionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        delivery = get_object_or_404(NotificationDelivery.objects.select_for_update(), pk=pk, state=State.REVIEW)
        outcome = serializer.validated_data["outcome"]
        now = timezone.now()
        if outcome == "NOT_DELIVERED_CONFIRMED":
            if delivery.attempts >= MAX_ATTEMPTS:
                raise ValidationError({"outcome": "The retry limit for this delivery was reached."})
            delivery.state = State.RETRY
            delivery.available_at = now
            delivery.completed_at = None
        else:
            delivery.state = State.DELIVERED if outcome == "DELIVERY_CONFIRMED" else State.FAILED
            delivery.completed_at = now
        delivery.last_result = outcome.lower()
        delivery.save(update_fields=["state", "available_at", "completed_at", "last_result"])
        AuditEvent.objects.create(
            actor=request.user, action="notification.resolve", target=f"NotificationDelivery:{delivery.pk}",
            details={"outcome": outcome},
        )
        return Response(DeliverySerializer(delivery).data)
