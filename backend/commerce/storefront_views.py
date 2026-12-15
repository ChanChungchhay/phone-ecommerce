"""Storefront support added in Phase 07: the owner's exchange rate (D-12) and account wishlists."""
from datetime import timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .access import allowed
from .catalog_views import ProductSerializer, current_exchange_rate, products
from .models import AuditEvent, ExchangeRate, WishlistItem

# A typo guard, not a market limit: riel per US dollar has stayed near 4,000 for decades.
MIN_RATE = Decimal("1000")
MAX_RATE = Decimal("10000")
MAX_SCHEDULE_AHEAD = timedelta(days=90)
WISHLIST_LIMIT = 100


class ExchangeRateSerializer(serializers.ModelSerializer):
    base_currency = serializers.SerializerMethodField()
    quote_currency = serializers.SerializerMethodField()
    source = serializers.SerializerMethodField()

    class Meta:
        model = ExchangeRate
        fields = ["id", "base_currency", "quote_currency", "rate", "effective_from", "source"]

    def get_base_currency(self, rate) -> str:
        return "USD"

    def get_quote_currency(self, rate) -> str:
        return "KHR"

    def get_source(self, rate) -> str:
        return "MANUAL"


class AdminExchangeRateSerializer(ExchangeRateSerializer):
    created_by = serializers.CharField(source="created_by.username", read_only=True)
    current = serializers.SerializerMethodField()

    class Meta(ExchangeRateSerializer.Meta):
        fields = [*ExchangeRateSerializer.Meta.fields, "note", "created_by", "created_at", "current"]

    def get_current(self, rate) -> bool:
        return rate.pk == self.context.get("current_id")


class ExchangeRateInput(serializers.Serializer):
    rate = serializers.DecimalField(max_digits=12, decimal_places=4, min_value=MIN_RATE, max_value=MAX_RATE)
    effective_from = serializers.DateTimeField(required=False, help_text="Defaults to now; up to 90 days ahead.")
    note = serializers.CharField(max_length=240, required=False, allow_blank=True)

    def validate_effective_from(self, moment):
        now = timezone.now()
        if moment < now - timedelta(minutes=1):
            raise ValidationError("A rate cannot start in the past; the history must show what customers saw.")
        if moment > now + MAX_SCHEDULE_AHEAD:
            raise ValidationError("Schedule a rate at most 90 days ahead.")
        return moment


class PublicExchangeRateView(generics.GenericAPIView):
    """The rate the shop uses for labelled estimates. 404 when the owner has not set one."""

    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = ExchangeRateSerializer

    def get(self, request):
        rate = current_exchange_rate()
        if rate is None:
            raise NotFound("No exchange rate has been set.")
        return Response(self.get_serializer(rate).data)


class AdminExchangeRateView(generics.ListCreateAPIView):
    serializer_class = AdminExchangeRateSerializer

    def require(self):
        if not allowed(self.request.user, "manage_exchange_rate"):
            raise PermissionDenied("Only the owner, or someone the owner allows, can set the exchange rate.")

    def get_queryset(self):
        self.require()
        return ExchangeRate.objects.select_related("created_by").order_by("-effective_from", "-id")

    def get_serializer_context(self):
        current = current_exchange_rate()
        return {**super().get_serializer_context(), "current_id": current.pk if current else None}

    @extend_schema(request=ExchangeRateInput, responses={201: AdminExchangeRateSerializer})
    def post(self, request):
        self.require()
        data = ExchangeRateInput(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        with transaction.atomic():
            rate = ExchangeRate.objects.create(
                rate=values["rate"], effective_from=values.get("effective_from") or timezone.now(),
                note=values.get("note", ""), created_by=request.user,
            )
            AuditEvent.objects.create(
                actor=request.user, action="EXCHANGE_RATE_SET", target=f"exchange-rate:{rate.pk}",
                details={"rate": str(rate.rate), "effective_from": rate.effective_from.isoformat(), "note": rate.note},
            )
        return Response(self.get_serializer(rate).data, status=status.HTTP_201_CREATED)


class WishlistItemSerializer(serializers.ModelSerializer):
    product = ProductSerializer(read_only=True)
    added_at = serializers.DateTimeField(source="created_at", read_only=True)

    class Meta:
        model = WishlistItem
        fields = ["id", "product", "added_at"]


class WishlistInput(serializers.Serializer):
    product_slug = serializers.SlugField(max_length=220)


def public_wishlist(user):
    """Saved items whose products are still on sale; archived or unpublished ones are left out, not deleted."""
    items = WishlistItem.objects.filter(user=user, product__in=products().values("pk"))
    by_id = {product.pk: product for product in products().filter(pk__in=items.values("product_id"))}
    rows = list(items.order_by("-created_at", "-id"))
    for item in rows:
        item.product = by_id[item.product_id]
    return rows


class WishlistView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = WishlistItemSerializer
    pagination_class = None

    @extend_schema(responses={200: WishlistItemSerializer(many=True)})
    def get(self, request):
        return Response(self.get_serializer(public_wishlist(request.user), many=True).data)

    @extend_schema(request=WishlistInput, responses={200: WishlistItemSerializer, 201: WishlistItemSerializer})
    def post(self, request):
        data = WishlistInput(data=request.data)
        data.is_valid(raise_exception=True)
        product = products().filter(slug=data.validated_data["product_slug"]).first()
        if product is None:
            raise ValidationError({"product_slug": ["This product is not on sale."]})
        existing = WishlistItem.objects.filter(user=request.user, product=product).first()
        if existing is None:
            if WishlistItem.objects.filter(user=request.user).count() >= WISHLIST_LIMIT:
                raise ValidationError({"product_slug": [f"Your wishlist is full ({WISHLIST_LIMIT} items). Remove one first."]})
            try:
                with transaction.atomic():
                    item = WishlistItem.objects.create(user=request.user, product=product)
            except IntegrityError:  # Saved at the same moment from another tab.
                item = WishlistItem.objects.get(user=request.user, product=product)
            created = True
        else:
            item, created = existing, False
        item.product = product
        return Response(self.get_serializer(item).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class WishlistItemView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = WishlistItemSerializer

    @extend_schema(responses={204: None})
    def delete(self, request, pk):
        deleted, _ = WishlistItem.objects.filter(user=request.user, pk=pk).delete()
        if not deleted:
            raise NotFound("This item is not in your wishlist.")
        return Response(status=status.HTTP_204_NO_CONTENT)

