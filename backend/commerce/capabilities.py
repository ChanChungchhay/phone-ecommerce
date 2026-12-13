from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .services import mock_payments_enabled


class CapabilitiesSerializer(serializers.Serializer):
    mock_khqr_enabled = serializers.BooleanField()


class CapabilitiesView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=CapabilitiesSerializer)
    def get(self, request):
        return Response({"mock_khqr_enabled": mock_payments_enabled()}, headers={"Cache-Control": "no-store"})
