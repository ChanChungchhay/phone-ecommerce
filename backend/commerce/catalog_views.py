from urllib.parse import urlsplit

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import F, Min, Prefetch, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils.text import slugify
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .access import allowed
from .media import is_catalog_media_url
from .models import AuditEvent, Brand, Category, DeviceUnit, Inventory, Location, Product, Variant


def catalog_variants(*, include_inactive=False):
    available = F("inventory__on_hand") - F("inventory__reserved")
    queryset = Variant.objects.annotate(
        availability=Coalesce(Sum(available, filter=Q(inventory__location__code="MAIN")), Value(0)),
    ).order_by("id")
    return queryset if include_inactive else queryset.filter(active=True)


def products(*, public=True):
    variants = catalog_variants(include_inactive=not public)
    compatible = Product.objects.only("slug").order_by("slug")
    queryset = Product.objects.select_related("brand", "category").annotate(
        minimum_price=Min("variants__price", filter=Q(variants__active=True)),
    ).prefetch_related(
        Prefetch("variants", queryset=variants, to_attr="catalog_variants"),
        Prefetch("compatible_products", queryset=compatible.filter(published=True) if public else compatible),
    )
    return queryset.filter(published=True, minimum_price__isnull=False) if public else queryset


class BrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = Brand
        fields = ["id", "name", "slug"]


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "name_km", "slug"]


class VariantSerializer(serializers.ModelSerializer):
    available = serializers.IntegerField(source="availability", read_only=True)

    class Meta:
        model = Variant
        fields = [
            "id", "sku", "name", "storage", "ram", "color", "condition", "price", "currency", "warranty_months",
            "warranty_terms", "track_serial", "active", "available",
        ]


class StaffVariantSerializer(VariantSerializer):
    class Meta(VariantSerializer.Meta):
        fields = [*VariantSerializer.Meta.fields, "cost"]


class ProductSerializer(serializers.ModelSerializer):
    name = serializers.CharField(source="title", read_only=True)
    brand = serializers.CharField(source="brand.name", read_only=True)
    brand_slug = serializers.CharField(source="brand.slug", read_only=True)
    category = serializers.CharField(source="category.name", read_only=True)
    category_slug = serializers.CharField(source="category.slug", read_only=True)
    image = serializers.SerializerMethodField()
    price = serializers.DecimalField(source="minimum_price", max_digits=14, decimal_places=2, read_only=True)
    variants = VariantSerializer(source="catalog_variants", many=True, read_only=True)
    compatible_products = serializers.SlugRelatedField(slug_field="slug", many=True, read_only=True)
    available = serializers.SerializerMethodField()

    class Meta:
        model = Product
        fields = [
            "id", "slug", "title", "title_km", "name", "brand", "brand_slug", "category", "category_slug",
            "description", "description_km", "specifications", "images", "image", "feature", "published", "price",
            "variants", "compatible_products", "available", "created_at",
        ]

    def get_image(self, product) -> str:
        return next(iter(product.images), "")

    def get_available(self, product) -> int:
        return sum(variant.availability for variant in product.catalog_variants if variant.active)


class StaffProductSerializer(ProductSerializer):
    variants = StaffVariantSerializer(source="catalog_variants", many=True, read_only=True)


class CatalogMetadataSerializer(serializers.Serializer):
    brands = BrandSerializer(many=True)
    categories = CategorySerializer(many=True)


class CatalogMetadataView(generics.GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = CatalogMetadataSerializer

    def get(self, request):
        return Response({
            "brands": BrandSerializer(Brand.objects.order_by("name"), many=True).data,
            "categories": CategorySerializer(Category.objects.order_by("name"), many=True).data,
        })


class CatalogFilters(serializers.Serializer):
    search = serializers.CharField(max_length=120, required=False, allow_blank=True)
    brand = serializers.SlugField(max_length=100, required=False, allow_blank=True)
    category = serializers.SlugField(max_length=100, required=False, allow_blank=True)
    condition = serializers.ChoiceField(choices=Variant.Condition.choices, required=False, allow_blank=True)
    min_price = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0, required=False)
    max_price = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0, required=False)
    ordering = serializers.ChoiceField(choices=["price", "-price", "-created_at", "title", "-title", "best_sellers"], required=False)
    feature = serializers.CharField(max_length=60, required=False, allow_blank=True)
    spec = serializers.CharField(max_length=100, required=False, allow_blank=True)


class CatalogListView(generics.ListAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = ProductSerializer

    @extend_schema(parameters=[CatalogFilters])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        filters = CatalogFilters(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        params = filters.validated_data
        queryset = products()
        term = params.get("search")
        if term:
            matching_variants = Variant.objects.filter(active=True, sku__icontains=term).values("product_id")
            queryset = queryset.filter(
                Q(title__icontains=term) | Q(title_km__icontains=term) | Q(brand__name__icontains=term)
                | Q(description__icontains=term) | Q(specifications__icontains=term) | Q(pk__in=matching_variants)
            )
        for query_key, field in {"brand": "brand__slug", "category": "category__slug", "feature": "feature"}.items():
            if params.get(query_key):
                queryset = queryset.filter(**{field: params[query_key]})
        if params.get("spec"):
            queryset = queryset.filter(specifications__icontains=params["spec"])
        variant_filters = {"active": True}
        for query_key, field in {"condition": "condition", "min_price": "price__gte", "max_price": "price__lte"}.items():
            if params.get(query_key) not in (None, ""):
                variant_filters[field] = params[query_key]
        if len(variant_filters) > 1:
            queryset = queryset.filter(pk__in=Variant.objects.filter(**variant_filters).values("product_id"))
        ordering = params.get("ordering", "-created_at")
        if ordering == "best_sellers":
            return queryset.annotate(
                sold_quantity=Coalesce(Sum("variants__order_lines__quantity", filter=Q(
                    variants__order_lines__order__status="COMPLETED",
                )), Value(0)),
            ).filter(sold_quantity__gt=0).order_by("-sold_quantity", "pk")
        price_ordering = {"price": "minimum_price", "-price": "-minimum_price"}
        return queryset.order_by(price_ordering.get(ordering, ordering), "pk")


class CatalogDetailView(generics.RetrieveAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = ProductSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return products()


class UsedUnitSerializer(serializers.ModelSerializer):
    warranty_months = serializers.SerializerMethodField()
    warranty_terms = serializers.SerializerMethodField()

    class Meta:
        model = DeviceUnit
        fields = ["id", "variant", "condition_grade", "battery_health", "images", "warranty_months", "warranty_terms"]

    def get_warranty_months(self, unit) -> int:
        return unit.variant.warranty_months if unit.warranty_months is None else unit.warranty_months

    def get_warranty_terms(self, unit) -> str:
        return unit.warranty_terms or unit.variant.warranty_terms


class CatalogUsedUnitsView(generics.ListAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = UsedUnitSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return DeviceUnit.objects.none()
        variant = generics.get_object_or_404(
            Variant, pk=self.kwargs["pk"], product__published=True, active=True,
            condition=Variant.Condition.USED, track_serial=True,
        )
        return DeviceUnit.objects.select_related("variant").filter(
            variant=variant, status=DeviceUnit.Status.AVAILABLE, location__code="MAIN",
        ).order_by("id")


def validate_images(urls):
    for url in urls:
        if is_catalog_media_url(url):
            continue
        if url.startswith("/images/") and all(part not in {".", ".."} for part in urlsplit(url).path.split("/")):
            if "\\" not in url:
                continue
        try:
            URLValidator(schemes=["https"])(url)
        except DjangoValidationError as error:
            raise ValidationError("Use an uploaded photo, local /images/ path, or HTTPS URL.") from error
    return urls


class VariantWriteSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(required=False, min_value=1)
    sku = serializers.CharField(max_length=80)
    cost = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0, required=False)
    currency = serializers.ChoiceField(choices=["USD", "KHR"], default="USD")

    class Meta:
        model = Variant
        fields = [field for field in StaffVariantSerializer.Meta.fields if field != "available"]
        extra_kwargs = {"warranty_months": {"required": False}, "track_serial": {"required": False}}

    def validate(self, attrs):
        if attrs.get("currency") == "KHR" and any(
            value is not None and value != value.to_integral_value() for value in (attrs.get("price"), attrs.get("cost"))
        ):
            raise ValidationError("KHR amounts must use whole riel.")
        return attrs


class ProductWriteSerializer(serializers.ModelSerializer):
    slug = serializers.SlugField(max_length=180, required=False)
    brand = serializers.SlugRelatedField(slug_field="slug", queryset=Brand.objects.all())
    category = serializers.SlugRelatedField(slug_field="slug", queryset=Category.objects.all())
    specifications = serializers.DictField(required=False)
    images = serializers.ListField(child=serializers.CharField(max_length=1000), max_length=15, required=False)
    variants = VariantWriteSerializer(many=True, required=False)
    compatible_products = serializers.SlugRelatedField(slug_field="slug", many=True, queryset=Product.objects.all(), required=False)

    class Meta:
        model = Product
        fields = [
            "title", "title_km", "slug", "brand", "category", "description", "description_km", "specifications", "images",
            "feature", "published", "variants", "compatible_products",
        ]

    def validate_images(self, urls):
        return validate_images(urls)

    def validate(self, attrs):
        variants = attrs.get("variants", [])
        instance = self.instance
        if not instance and not variants:
            raise ValidationError({"variants": "Create at least one variant."})
        next_slug = attrs.get("slug") or (slugify(attrs.get("title", "")) if not instance else None)
        if not instance and not next_slug:
            raise ValidationError({"slug": "Provide a slug for this product."})
        if next_slug and Product.objects.filter(slug=next_slug).exclude(pk=getattr(instance, "pk", None)).exists():
            raise ValidationError({"slug": "This slug is already in use."})
        if next_slug:
            attrs["slug"] = next_slug
        seen_skus = set()
        seen_ids = set()
        for variant in variants:
            sku = variant.get("sku", "").upper()
            variant_id = variant.get("id")
            if not sku or not variant.get("name") or variant.get("price") is None:
                raise ValidationError({"variants": "Each submitted variant requires a SKU, name and price."})
            variant["sku"] = sku
            if sku in seen_skus or (variant_id and variant_id in seen_ids):
                raise ValidationError({"variants": "Each variant can only appear once."})
            if variant_id and (instance is None or not instance.variants.filter(pk=variant_id).exists()):
                raise ValidationError({"variants": "A variant does not belong to this product."})
            if Variant.objects.filter(sku=sku).exclude(pk=variant_id).exists():
                raise ValidationError({"variants": f"The SKU {sku} is already in use."})
            seen_skus.add(sku)
            seen_ids.add(variant_id)
        return attrs

    @transaction.atomic
    def save(self, **kwargs):
        variants = sorted(self.validated_data.pop("variants", []), key=lambda data: data.get("id", 0))
        product = super().save(**kwargs)
        location, _ = Location.objects.get_or_create(code="MAIN", defaults={"name": "Main Store"})
        for values in variants:
            variant_id = values.pop("id", None)
            if "cost" in values and not allowed(self.context["request"].user, "see_cost"):
                raise PermissionDenied("Changing cost requires cost access.")
            if variant_id:
                inventory = Inventory.objects.select_for_update().get(variant_id=variant_id, location=location)
                variant = Variant.objects.select_for_update().get(pk=variant_id, product=product)
                if values.get("track_serial", variant.track_serial) != variant.track_serial and (
                    inventory.on_hand or variant.units.exists() or variant.movements.exists()
                ):
                    raise ValidationError({"variants": "Tracking mode cannot change after stock activity."})
                if values.get("currency", variant.currency) != variant.currency and variant.order_lines.exists():
                    raise ValidationError({"variants": "Currency cannot change after a sale. Create a new SKU."})
                for field, value in values.items():
                    setattr(variant, field, value)
                variant.save()
            else:
                variant = Variant.objects.create(product=product, **values)
                Inventory.objects.create(variant=variant, location=location)
        AuditEvent.objects.create(
            actor=self.context["request"].user, action="CATALOG_SAVED", target=f"product:{product.pk}",
            details={"slug": product.slug, "published": product.published},
        )
        return product


class ManageCatalog:
    serializer_class = ProductWriteSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Product.objects.none()
        if not allowed(self.request.user, "manage_catalog"):
            raise PermissionDenied()
        search = self.request.query_params.get("search", "").strip()[:120]
        queryset = products(public=False).order_by("title", "id")
        return queryset.filter(title__icontains=search) if search else queryset

    def response_serializer(self):
        return StaffProductSerializer if allowed(self.request.user, "see_cost") else ProductSerializer

    def save_payload(self, serializer):
        serializer.is_valid(raise_exception=True)
        product = self.get_queryset().get(pk=serializer.save().pk)
        return self.response_serializer()(product).data


class AdminCatalogListView(ManageCatalog, generics.ListCreateAPIView):
    @extend_schema(responses=StaffProductSerializer(many=True))
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def list(self, request, *args, **kwargs):
        page = self.paginate_queryset(self.get_queryset())
        return self.get_paginated_response(self.response_serializer()(page, many=True).data)

    @extend_schema(responses={201: StaffProductSerializer})
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)

    def create(self, request, *args, **kwargs):
        self.get_queryset()
        return Response(self.save_payload(self.get_serializer(data=request.data)), status=status.HTTP_201_CREATED)


class AdminCatalogDetailView(ManageCatalog, generics.RetrieveUpdateAPIView):
    lookup_field = "slug"
    http_method_names = ["get", "patch", "head", "options"]

    @extend_schema(responses=StaffProductSerializer)
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    @extend_schema(responses=StaffProductSerializer)
    def patch(self, request, *args, **kwargs):
        return super().patch(request, *args, **kwargs)

    def retrieve(self, request, *args, **kwargs):
        return Response(self.response_serializer()(self.get_object()).data)

    def update(self, request, *args, **kwargs):
        return Response(self.save_payload(self.get_serializer(self.get_object(), data=request.data, partial=True)))


class ManageReferenceCatalog:
    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.serializer_class.Meta.model.objects.none()
        if not allowed(self.request.user, "manage_catalog"):
            raise PermissionDenied()
        return self.serializer_class.Meta.model.objects.order_by("name")

    @transaction.atomic
    def perform_create(self, serializer):
        self.get_queryset()
        instance = serializer.save()
        AuditEvent.objects.create(
            actor=self.request.user, action="CATALOG_REFERENCE_CREATED",
            target=f"{instance._meta.model_name}:{instance.pk}", details={"slug": instance.slug},
        )


class AdminBrandView(ManageReferenceCatalog, generics.ListCreateAPIView):
    serializer_class = BrandSerializer


class AdminCategoryView(ManageReferenceCatalog, generics.ListCreateAPIView):
    serializer_class = CategorySerializer
