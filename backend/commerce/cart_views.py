"""The bag, delivery zones, checkout quotes and order status history (Phase 08, BR-13–15).

The bag never reserves stock: it records what the shopper chose and the price they saw, and
reports stock and price warnings. Checkout re-prices everything on the server and reserves.
"""
from collections import Counter

from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from .access import allowed
from .catalog_views import ProductSerializer, VariantSerializer, products
from .commerce_views import ONLINE_PAYMENT_METHODS, CartLineSerializer, _my_orders
from .models import AuditEvent, Cart, CartItem, DeliveryZone, DeviceUnit, OrderStatusChange
from .pricing import available_counts, delivery_zone, price_lines, sellable_variants
from .stock import MAIN_LOCATION, Conflict

CART_LINE_LIMIT = 100
LINE_QUANTITY_LIMIT = 500


# ----- Delivery zones (D-23, D-24) -----

class DeliveryZoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeliveryZone
        fields = ["id", "code", "name", "name_km", "fee_usd", "fee_khr", "cod_allowed", "demo_fee"]


class AdminDeliveryZoneSerializer(serializers.ModelSerializer):
    order_count = serializers.SerializerMethodField()

    class Meta:
        model = DeliveryZone
        fields = [*DeliveryZoneSerializer.Meta.fields, "active", "position", "order_count"]

    def get_order_count(self, zone) -> int:
        return zone.orders.count()

    def validate(self, attrs):
        for field, step in (("fee_usd", "0.01"), ("fee_khr", "1")):
            if field in attrs and attrs[field] != attrs[field].quantize(type(attrs[field])(step)):
                raise ValidationError({field: "Use whole riel for KHR fees." if field == "fee_khr" else "Use cents for USD fees."})
        return attrs


class PublicDeliveryZoneView(generics.ListAPIView):
    """Active delivery areas, their fees and whether cash on delivery is offered."""

    authentication_classes = []
    permission_classes = [AllowAny]
    pagination_class = None
    serializer_class = DeliveryZoneSerializer
    queryset = DeliveryZone.objects.filter(active=True)


class DeliveryZoneAdminMixin:
    def require(self):
        if not allowed(self.request.user, "manage_delivery"):
            raise PermissionDenied("Only the owner, or someone the owner allows, can change delivery areas and fees.")

    def record(self, zone, action):
        AuditEvent.objects.create(
            actor=self.request.user, action=action, target=f"delivery-zone:{zone.pk}",
            details={
                "code": zone.code, "fee_usd": str(zone.fee_usd), "fee_khr": str(zone.fee_khr),
                "cod_allowed": zone.cod_allowed, "active": zone.active, "demo_fee": zone.demo_fee,
            },
        )


class AdminDeliveryZoneView(DeliveryZoneAdminMixin, generics.ListCreateAPIView):
    serializer_class = AdminDeliveryZoneSerializer
    pagination_class = None

    def get_queryset(self):
        self.require()
        return DeliveryZone.objects.all()

    def perform_create(self, serializer):
        self.require()
        with transaction.atomic():
            self.record(serializer.save(), "DELIVERY_ZONE_CREATE")


class AdminDeliveryZoneDetailView(DeliveryZoneAdminMixin, generics.RetrieveUpdateAPIView):
    """Edit a zone. Zones are deactivated, not deleted, because orders keep a link to them."""

    serializer_class = AdminDeliveryZoneSerializer
    http_method_names = ["get", "patch", "options"]

    def get_queryset(self):
        self.require()
        return DeliveryZone.objects.all()

    def perform_update(self, serializer):
        extra = {}
        # Entering a real fee ends the demo label unless the owner keeps it on purpose.
        if {"fee_usd", "fee_khr"} & serializer.validated_data.keys() and "demo_fee" not in serializer.validated_data:
            extra["demo_fee"] = False
        with transaction.atomic():
            self.record(serializer.save(**extra), "DELIVERY_ZONE_UPDATE")


# ----- Line checks shared by the bag and the quote -----

def _line_states(rows):
    """Warnings for (variant_id, unit_id, quantity) rows. Reading stock reserves nothing.

    UNAVAILABLE: no longer on sale. OUT_OF_STOCK / LOW_STOCK: fewer free units than asked for
    across the whole bag. DEVICE_SOLD: the chosen pre-owned device is no longer available.
    """
    rows = list(rows)
    variants = sellable_variants((variant_id for variant_id, _, _ in rows), "ONLINE")
    free = available_counts(variants)
    wanted = Counter()
    for variant_id, _, quantity in rows:
        wanted[variant_id] += quantity
    units = set(DeviceUnit.objects.filter(
        pk__in=[unit_id for _, unit_id, _ in rows if unit_id], status=DeviceUnit.Status.AVAILABLE, location__code=MAIN_LOCATION,
    ).values_list("pk", "variant_id"))
    states = []
    for variant_id, unit_id, _ in rows:
        variant = variants.get(variant_id)
        warnings = []
        if variant is None:
            warnings.append("UNAVAILABLE")
        elif unit_id and (unit_id, variant_id) not in units:
            warnings.append("DEVICE_SOLD")
        elif free.get(variant_id, 0) == 0:
            warnings.append("OUT_OF_STOCK")
        elif wanted[variant_id] > free[variant_id]:
            warnings.append("LOW_STOCK")
        states.append((variant, free.get(variant_id, 0), warnings))
    return states


BLOCKING = {"UNAVAILABLE", "DEVICE_SOLD", "OUT_OF_STOCK", "LOW_STOCK"}


# ----- Quote -----

class QuoteInput(serializers.Serializer):
    items = CartLineSerializer(many=True, allow_empty=False, max_length=CART_LINE_LIMIT)
    fulfillment = serializers.ChoiceField(choices=["DELIVERY", "PICKUP"])
    zone = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    payment_method = serializers.ChoiceField(choices=ONLINE_PAYMENT_METHODS, required=False)


class QuoteLineSerializer(serializers.Serializer):
    variant_id = serializers.IntegerField()
    unit_id = serializers.IntegerField(allow_null=True)
    sku = serializers.CharField()
    name = serializers.CharField()
    quantity = serializers.IntegerField()
    unit_price = serializers.DecimalField(max_digits=14, decimal_places=2, allow_null=True)
    line_total = serializers.DecimalField(max_digits=14, decimal_places=2, allow_null=True)
    available = serializers.IntegerField()
    warnings = serializers.ListField(child=serializers.CharField())


class QuoteSerializer(serializers.Serializer):
    currency = serializers.CharField()
    subtotal = serializers.DecimalField(max_digits=14, decimal_places=2)
    discount = serializers.DecimalField(max_digits=14, decimal_places=2)
    shipping = serializers.DecimalField(max_digits=14, decimal_places=2)
    tax = serializers.DecimalField(max_digits=14, decimal_places=2)
    total = serializers.DecimalField(max_digits=14, decimal_places=2)
    zone = DeliveryZoneSerializer(allow_null=True)
    lines = QuoteLineSerializer(many=True)
    can_checkout = serializers.BooleanField()


def build_quote(items, fulfillment, zone_id=None, payment_method=None):
    zone = delivery_zone(fulfillment, zone_id, payment_method)
    states = _line_states((item["variant_id"], item.get("unit_id"), item["quantity"]) for item in items)
    lines, priced = [], []
    for item, (variant, free, warnings) in zip(items, states):
        if variant is not None:
            priced.append((variant, item["quantity"]))
        lines.append({
            "variant_id": item["variant_id"], "unit_id": item.get("unit_id"),
            "sku": variant.sku if variant else "", "name": f"{variant.product.title} · {variant.name}" if variant else "",
            "quantity": item["quantity"], "unit_price": variant.price if variant else None,
            "line_total": variant.price * item["quantity"] if variant else None, "available": free, "warnings": warnings,
        })
    if priced:
        quote = price_lines(priced, fulfillment=fulfillment, zone=zone)
        totals = {field: getattr(quote, field) for field in ("currency", "subtotal", "discount", "shipping", "tax", "total")}
    else:
        totals = {"currency": "USD", "subtotal": 0, "discount": 0, "shipping": 0, "tax": 0, "total": 0}
    can_checkout = bool(priced) and not any(BLOCKING & set(line["warnings"]) for line in lines)
    return {**totals, "zone": zone, "lines": lines, "can_checkout": can_checkout}


class QuoteView(generics.GenericAPIView):
    """Price a bag on the server without reserving anything. Checkout repeats this and must match."""

    permission_classes = [AllowAny]
    serializer_class = QuoteSerializer

    @extend_schema(request=QuoteInput, responses=QuoteSerializer)
    def post(self, request):
        data = QuoteInput(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        quote = build_quote(values["items"], values["fulfillment"], values.get("zone"), values.get("payment_method"))
        return Response(self.get_serializer(quote).data)


# ----- The bag -----

class CartItemSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    product = serializers.DictField()
    variant = serializers.DictField()
    quantity = serializers.IntegerField()
    unit_id = serializers.IntegerField(allow_null=True)
    price_seen = serializers.DecimalField(max_digits=14, decimal_places=2)
    price_changed = serializers.BooleanField()
    available = serializers.IntegerField()
    warnings = serializers.ListField(child=serializers.CharField())


class CartSerializer(serializers.Serializer):
    items = CartItemSerializer(many=True)
    currency = serializers.CharField()
    subtotal = serializers.DecimalField(max_digits=14, decimal_places=2)
    count = serializers.IntegerField()


def _gone_product(variant):
    product = variant.product
    return {
        "id": product.pk, "slug": product.slug, "title": product.title, "title_km": product.title_km, "name": product.title,
        "brand": product.brand.name, "category": product.category.name, "images": [], "image": "", "variants": [],
    }


def cart_payload(user):
    items = list(CartItem.objects.filter(cart__user=user).select_related("variant__product__brand", "variant__product__category"))
    states = _line_states((item.variant_id, item.unit_id, item.quantity) for item in items)
    on_sale = {product.pk: product for product in products().filter(pk__in={item.variant.product_id for item in items})}
    rows, subtotal, currency = [], 0, items[0].currency_seen if items else "USD"
    for item, (variant, free, warnings) in zip(items, states):
        product = on_sale.get(item.variant.product_id)
        catalog_variant = next((entry for entry in product.catalog_variants if entry.pk == item.variant_id), None) if product else None
        if variant is not None and catalog_variant is not None:
            product_data = ProductSerializer(product).data
            variant_data = VariantSerializer(catalog_variant).data
            subtotal += variant.price * item.quantity
            currency = variant.currency
        else:
            product_data = _gone_product(item.variant)
            variant_data = {
                "id": item.variant_id, "sku": item.variant.sku, "name": item.variant.name, "storage": item.variant.storage,
                "ram": item.variant.ram, "color": item.variant.color, "condition": item.variant.condition,
                "price": str(item.variant.price), "currency": item.variant.currency, "available": 0,
            }
            warnings = warnings or ["UNAVAILABLE"]
        rows.append({
            "id": item.pk, "product": product_data, "variant": variant_data, "quantity": item.quantity, "unit_id": item.unit_id,
            "price_seen": item.price_seen, "price_changed": variant is not None and variant.price != item.price_seen,
            "available": free, "warnings": warnings,
        })
    return {"items": rows, "currency": currency, "subtotal": subtotal, "count": sum(item.quantity for item in items)}


class CartAddInput(CartLineSerializer):
    pass


class CartQuantityInput(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1, max_value=LINE_QUANTITY_LIMIT)


class CartMergeInput(serializers.Serializer):
    items = CartLineSerializer(many=True, max_length=CART_LINE_LIMIT)


def _locked_cart(user):
    cart, _ = Cart.objects.get_or_create(user=user)
    return Cart.objects.select_for_update().get(pk=cart.pk)


def _sellable_line(variant_id, unit_id):
    variant = sellable_variants([variant_id], "ONLINE").get(variant_id)
    if variant is None:
        raise ValidationError({"variant_id": "This item is not on sale."})
    if unit_id:
        unit = DeviceUnit.objects.filter(pk=unit_id, variant=variant).first()
        if unit is None:
            raise ValidationError({"unit_id": "Select a device of this item."})
        if unit.status != DeviceUnit.Status.AVAILABLE or unit.location.code != MAIN_LOCATION:
            raise Conflict("This device has just been sold or reserved. Choose another one.")
    return variant


def _place(cart, variant, unit_id, quantity, *, merge=False):
    """Add a line or raise its quantity. Returns False when the line cannot join this bag."""
    lines = CartItem.objects.filter(cart=cart)
    currency = lines.values_list("currency_seen", flat=True).first()
    if currency and currency != variant.currency:
        if merge:
            return False
        raise Conflict(
            f"Your bag has items priced in {currency}. Check out or remove them before adding items priced in {variant.currency}."
        )
    existing = lines.filter(variant=variant, slot=unit_id or 0).first()
    if existing is None:
        if lines.count() >= CART_LINE_LIMIT:
            if merge:
                return False
            raise ValidationError({"items": f"Your bag is full ({CART_LINE_LIMIT} lines). Check out or remove some first."})
        CartItem.objects.create(
            cart=cart, variant=variant, unit_id=unit_id, slot=unit_id or 0, quantity=quantity,
            price_seen=variant.price, currency_seen=variant.currency,
        )
    elif not unit_id:
        # Merging the same bag twice must not double it, so a merge keeps the larger quantity.
        target = max(existing.quantity, quantity) if merge else existing.quantity + quantity
        existing.quantity = min(target, LINE_QUANTITY_LIMIT)
        existing.save(update_fields=["quantity"])
    cart.save(update_fields=["updated_at"])
    return True


class CartView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CartSerializer

    @extend_schema(responses=CartSerializer)
    def get(self, request):
        return Response(self.get_serializer(cart_payload(request.user)).data)


class CartItemsView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CartSerializer

    @extend_schema(request=CartAddInput, responses=CartSerializer)
    def post(self, request):
        data = CartAddInput(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        with transaction.atomic():
            cart = _locked_cart(request.user)
            variant = _sellable_line(values["variant_id"], values.get("unit_id"))
            _place(cart, variant, values.get("unit_id"), values["quantity"])
        return Response(self.get_serializer(cart_payload(request.user)).data)


class CartItemView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CartSerializer

    def line(self, request, pk):
        return get_object_or_404(CartItem.objects.select_for_update(), pk=pk, cart__user=request.user)

    @extend_schema(request=CartQuantityInput, responses=CartSerializer)
    def patch(self, request, pk):
        data = CartQuantityInput(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            _locked_cart(request.user)
            item = self.line(request, pk)
            if item.unit_id and data.validated_data["quantity"] != 1:
                raise ValidationError({"quantity": "A specific device has quantity one."})
            item.quantity = data.validated_data["quantity"]
            item.save(update_fields=["quantity"])
        return Response(self.get_serializer(cart_payload(request.user)).data)

    @extend_schema(responses=CartSerializer)
    def delete(self, request, pk):
        with transaction.atomic():
            _locked_cart(request.user)
            self.line(request, pk).delete()
        return Response(self.get_serializer(cart_payload(request.user)).data)


class CartMergeResultSerializer(CartSerializer):
    skipped = serializers.IntegerField()


class CartMergeView(generics.GenericAPIView):
    """Move the visitor's browser bag into the account at sign-in (D-20). Safe to repeat."""

    permission_classes = [IsAuthenticated]
    serializer_class = CartMergeResultSerializer

    @extend_schema(request=CartMergeInput, responses=CartMergeResultSerializer)
    def post(self, request):
        data = CartMergeInput(data=request.data)
        data.is_valid(raise_exception=True)
        skipped = 0
        with transaction.atomic():
            cart = _locked_cart(request.user)
            for item in data.validated_data["items"]:
                try:
                    with transaction.atomic():
                        variant = _sellable_line(item["variant_id"], item.get("unit_id"))
                        placed = _place(cart, variant, item.get("unit_id"), item["quantity"], merge=True)
                except (ValidationError, Conflict):
                    placed = False
                skipped += not placed
        return Response(self.get_serializer({**cart_payload(request.user), "skipped": skipped}).data)


class CartAcceptPricesView(generics.GenericAPIView):
    """The shopper has seen the current prices; stop flagging them as changed."""

    permission_classes = [IsAuthenticated]
    serializer_class = CartSerializer

    @extend_schema(request=None, responses=CartSerializer)
    def post(self, request):
        with transaction.atomic():
            _locked_cart(request.user)
            for item in CartItem.objects.filter(cart__user=request.user).select_related("variant"):
                if item.price_seen != item.variant.price:
                    item.price_seen = item.variant.price
                    item.save(update_fields=["price_seen"])
        return Response(self.get_serializer(cart_payload(request.user)).data)


# ----- Order status history -----

class StatusChangeSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()
    reason = serializers.SerializerMethodField()

    class Meta:
        model = OrderStatusChange
        fields = ["id", "field", "from_status", "to_status", "actor_type", "actor", "reason", "occurred_at"]

    def staff_view(self):
        return allowed(self.context["request"].user, "view_orders")

    def get_actor(self, change) -> str:
        # Customers see that the store acted, not which employee.
        return change.actor.username if change.actor and self.staff_view() else ""

    def get_reason(self, change) -> str:
        if self.staff_view() or change.actor_type != OrderStatusChange.Actor.STAFF or change.to_status == "CANCELLED":
            return change.reason
        return ""


class OrderHistoryView(generics.ListAPIView):
    serializer_class = StatusChangeSerializer
    pagination_class = None

    def get_queryset(self):
        order = get_object_or_404(_my_orders(self.request.user).prefetch_related(None), pk=self.kwargs["pk"])
        return OrderStatusChange.objects.filter(order=order).select_related("actor")
