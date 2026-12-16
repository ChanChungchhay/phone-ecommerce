from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .services import khqr_method, mock_payments_enabled


class CapabilitiesSerializer(serializers.Serializer):
    mock_khqr_enabled = serializers.BooleanField()
    khqr_method = serializers.ChoiceField(
        choices=["KHQR", "KHQR_MOCK"], allow_null=True,
        help_text="The KHQR choice to offer: KHQR (ABA PayWay), KHQR_MOCK (development simulator) or none.",
    )
    khqr_sandbox = serializers.BooleanField(help_text="True while PayWay runs against its sandbox (no real money).")
    khqr_hold_minutes = serializers.IntegerField(help_text="How long an unpaid KHQR order keeps its stock (D-21).")
    pickup_hold_hours = serializers.IntegerField(help_text="How long an unpaid pickup order is held once ready (D-22).")


class CapabilitiesView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=CapabilitiesSerializer)
    def get(self, request):
        method = khqr_method()
        return Response({
            "mock_khqr_enabled": mock_payments_enabled(),
            "khqr_method": method,
            "khqr_sandbox": method == "KHQR" and settings.SMCS_PAYWAY_ENVIRONMENT != "production",
            "khqr_hold_minutes": settings.SMCS_KHQR_HOLD_MINUTES,
            "pickup_hold_hours": settings.SMCS_PICKUP_HOLD_HOURS,
        }, headers={"Cache-Control": "no-store"})
