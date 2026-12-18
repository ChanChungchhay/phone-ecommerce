"""POS endpoints added in Phase 11. Sales are still created by POSCheckout (commerce_views)."""

from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import generics, serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from .access import allowed
from .catalog_views import ProductSerializer, products
from .commerce_views import AllocatedUnitSerializer, OrderSerializer, _my_orders, _order_rows
from .pos import cancel_pos_payment, find_pickup, lookup_code, open_sales


class CodeInput(serializers.Serializer):
    code = serializers.CharField(max_length=100)


class PickupInput(serializers.Serializer):
    pickup_code = serializers.CharField(max_length=60)


class LookupResult(serializers.Serializer):
    product = ProductSerializer()
    variant_id = serializers.IntegerField()
    unit = AllocatedUnitSerializer(allow_null=True)
    sellable = serializers.BooleanField()
    reason = serializers.CharField(allow_blank=True)


class POSLookup(APIView):
    """A scanned or typed SKU, barcode, serial number or IMEI. POST keeps device identifiers out of URLs and logs."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "pos_lookup"

    @extend_schema(request=CodeInput, responses=LookupResult)
    def post(self, request):
        if not allowed(request.user, "create_pos"):
            raise PermissionDenied()
        incoming = CodeInput(data=request.data)
        incoming.is_valid(raise_exception=True)
        variant, unit, reason = lookup_code(incoming.validated_data["code"])
        product = products(public=False).get(pk=variant.product_id)
        return Response(LookupResult({
            "product": product, "variant_id": variant.pk, "unit": unit, "sellable": not reason, "reason": reason,
        }).data)


class POSOpenSales(generics.GenericAPIView):
    serializer_class = OrderSerializer

    @extend_schema(responses=inline_serializer(name="OpenPOSSales", fields={"results": OrderSerializer(many=True)}))
    def get(self, request):
        """This cashier's sales still waiting for a payment result or a handover, to resume after a lost connection."""
        if not allowed(request.user, "create_pos"):
            raise PermissionDenied()
        orders = _order_rows().filter(pk__in=open_sales(request.user).values("pk")).order_by("created_at")[:20]
        return Response({"results": self.get_serializer(orders, many=True).data})


class POSPickupLookup(generics.GenericAPIView):
    serializer_class = OrderSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "pickup_lookup"

    @extend_schema(request=PickupInput, responses=OrderSerializer)
    def post(self, request):
        if not allowed(request.user, "fulfill_orders"):
            raise PermissionDenied()
        incoming = PickupInput(data=request.data)
        incoming.is_valid(raise_exception=True)
        order = find_pickup(request.user, incoming.validated_data["pickup_code"])
        return Response(self.get_serializer(_my_orders(request.user).get(pk=order.pk)).data)


class POSCancelPayment(generics.GenericAPIView):
    serializer_class = OrderSerializer

    @extend_schema(request=None, responses=OrderSerializer)
    def post(self, request, pk):
        order = generics.get_object_or_404(_my_orders(request.user), pk=pk)
        cancel_pos_payment(order.pk, request.user)
        return Response(self.get_serializer(_order_rows().get(pk=order.pk)).data)

