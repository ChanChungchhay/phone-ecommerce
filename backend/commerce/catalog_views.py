from decimal import Decimal
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator
from django.db import IntegrityError, transaction
from django.db.models import Case, Count, DecimalField, F, Min, Prefetch, Q, Sum, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone
from django.utils.text import slugify
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .access import allowed
from .media import is_catalog_media_url
from .models import AuditEvent, Brand, Category, DeviceUnit, ExchangeRate, Inventory, Location, Product, SpecDefinition, Variant


def current_exchange_rate():
    """The latest owner-entered rate already in effect (D-12), or None when none has been set."""
    return ExchangeRate.objects.filter(effective_from__lte=timezone.now()).order_by("-effective_from", "-id").first()


def storage_size(label):
    """Sort key for storage labels such as "128 GB" or "1 TB"; unknown labels sort last by text."""
    parts = label.upper().split()
    try:
        size = float(parts[0]) * (1024 if len(parts) > 1 and parts[1].startswith("TB") else 1)
    except (IndexError, ValueError):
        return (1, label)
    return (0, size)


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
        Prefetch("compatible_products", queryset=compatible.filter(published=True, archived_at__isnull=True) if public else compatible),
    )
    return queryset.filter(published=True, archived_at__isnull=True, minimum_price__isnull=False) if public else queryset


class BrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = Brand
        fields = ["id", "name", "slug"]


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "name_km", "slug"]


class SpecDefinitionSerializer(serializers.ModelSerializer):
    class Meta:
        model = SpecDefinition
        fields = ["key", "label", "label_km", "kind", "unit", "position"]

    def validate_kind(self, kind):
        if self.instance and kind != self.instance.kind and Product.objects.filter(specifications__has_key=self.instance.key).exists():
            raise ValidationError("The type cannot change while products use this specification.")
        return kind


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
        fields = [*VariantSerializer.Meta.fields, "cost", "barcode"]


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


class AdminProductSerializer(ProductSerializer):
    """Staff view without cost: adds the archive state."""

    archived = serializers.SerializerMethodField()

    class Meta(ProductSerializer.Meta):
        fields = [*ProductSerializer.Meta.fields, "archived", "archived_at"]

    def get_archived(self, product) -> bool:
        return product.archived_at is not None


class StaffProductSerializer(AdminProductSerializer):
    variants = StaffVariantSerializer(source="catalog_variants", many=True, read_only=True)


class CountedBrandSerializer(BrandSerializer):
    product_count = serializers.IntegerField(read_only=True, help_text="Products on sale now.")

    class Meta(BrandSerializer.Meta):
        fields = [*BrandSerializer.Meta.fields, "product_count"]


class CountedCategorySerializer(CategorySerializer):
    product_count = serializers.IntegerField(read_only=True, help_text="Products on sale now.")

    class Meta(CategorySerializer.Meta):
        fields = [*CategorySerializer.Meta.fields, "product_count"]


class CatalogMetadataSerializer(serializers.Serializer):
    brands = CountedBrandSerializer(many=True)
    categories = CountedCategorySerializer(many=True)
    specifications = SpecDefinitionSerializer(many=True)
    storages = serializers.ListField(child=serializers.CharField())
    conditions = serializers.ListField(child=serializers.ChoiceField(choices=Variant.Condition.choices))


class CatalogMetadataView(generics.GenericAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = CatalogMetadataSerializer

    def get(self, request):
        # Counts let the shop hide brands and categories with nothing on sale; the admin editor lists them all.
        on_sale = Count("products", filter=Q(products__in=products().values("pk")), distinct=True)
        on_sale_variants = Variant.objects.filter(active=True, product__in=products().values("pk"))
        return Response({
            "brands": CountedBrandSerializer(Brand.objects.annotate(product_count=on_sale).order_by("name"), many=True).data,
            "categories": CountedCategorySerializer(Category.objects.annotate(product_count=on_sale).order_by("name"), many=True).data,
            "specifications": SpecDefinitionSerializer(SpecDefinition.objects.all(), many=True).data,
            # Storage sizes and conditions on sale, for the shop's filters (smallest storage first).
            "storages": sorted(set(on_sale_variants.exclude(storage="").values_list("storage", flat=True)), key=storage_size),
            "conditions": sorted(set(on_sale_variants.values_list("condition", flat=True))),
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
    storage = serializers.CharField(max_length=30, required=False, allow_blank=True)
    featured = serializers.BooleanField(required=False, help_text="Only products the owner marked with a feature label.")
    in_stock = serializers.BooleanField(required=False, help_text="Only products with a variant available now.")
    ids = serializers.RegexField(
        r"^[0-9]{1,10}(,[0-9]{1,10}){0,47}$", required=False,
        help_text="Comma-separated product IDs (up to 48), for saved comparisons and wishlists.",
    )
    slugs = serializers.RegexField(
        r"^[-a-zA-Z0-9_]{1,220}(,[-a-zA-Z0-9_]{1,220}){0,47}$", required=False,
        help_text="Comma-separated product slugs (up to 48), for compatible accessories.",
    )


class CatalogPagination(PageNumberPagination):
    page_size = 24
    page_size_query_param = "page_size"
    max_page_size = 48


def usd_bounds(minimum, maximum, rate):
    """Variants whose price falls in a US-dollar range; riel prices are compared through the current rate."""
    in_usd = Q(currency="USD")
    in_khr = Q(currency="KHR") if rate else Q(pk__in=[])
    if minimum is not None:
        in_usd &= Q(price__gte=minimum)
        in_khr &= Q(price__gte=minimum * rate.rate) if rate else Q()
    if maximum is not None:
        in_usd &= Q(price__lte=maximum)
        in_khr &= Q(price__lte=maximum * rate.rate) if rate else Q()
    return in_usd | in_khr


def usd_minimum_price(rate):
    """Lowest active price in US dollars for ordering; riel-only products without a rate sort last."""
    money = DecimalField(max_digits=18, decimal_places=4)
    riel = F("variants__price") / Value(rate.rate, output_field=money) if rate else Value(None, output_field=money)
    return Min(
        Case(When(variants__currency="KHR", then=riel), default=F("variants__price"), output_field=money),
        filter=Q(variants__active=True),
    )


class CatalogListView(generics.ListAPIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = ProductSerializer
    pagination_class = CatalogPagination

    @extend_schema(parameters=[CatalogFilters])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        filters = CatalogFilters(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        params = filters.validated_data
        queryset = products()
        # Every word must match somewhere ("iphone 128" finds the 128 GB iPhone); at most six words count.
        for term in (params.get("search") or "").split()[:6]:
            matching_variants = Variant.objects.filter(active=True).filter(
                Q(sku__icontains=term) | Q(storage__icontains=term) | Q(color__icontains=term) | Q(name__icontains=term)
            ).values("product_id")
            queryset = queryset.filter(
                Q(title__icontains=term) | Q(title_km__icontains=term) | Q(brand__name__icontains=term)
                | Q(category__name__icontains=term) | Q(description__icontains=term) | Q(specifications__icontains=term)
                | Q(pk__in=matching_variants)
            )
        for query_key, field in {"brand": "brand__slug", "category": "category__slug", "feature": "feature"}.items():
            if params.get(query_key):
                queryset = queryset.filter(**{field: params[query_key]})
        if params.get("spec"):
            queryset = queryset.filter(specifications__icontains=params["spec"])
        if params.get("ids"):
            queryset = queryset.filter(pk__in={int(value) for value in params["ids"].split(",")})
        if params.get("featured"):
            queryset = queryset.exclude(feature="")
        if params.get("slugs"):
            queryset = queryset.filter(slug__in=set(params["slugs"].split(",")))
        # Condition, storage and price must hold for the same variant.
        variant_filter = Q(active=True)
        if params.get("condition"):
            variant_filter &= Q(condition=params["condition"])
        if params.get("storage"):
            variant_filter &= Q(storage__iexact=params["storage"].strip())
        rate = current_exchange_rate()
        if params.get("min_price") is not None or params.get("max_price") is not None:
            variant_filter &= usd_bounds(params.get("min_price"), params.get("max_price"), rate)
        if params.get("in_stock"):
            variant_filter &= Q(pk__in=Inventory.objects.filter(location__code="MAIN", on_hand__gt=F("reserved")).values("variant_id"))
        if variant_filter != Q(active=True):
            queryset = queryset.filter(pk__in=Variant.objects.filter(variant_filter).values("product_id"))
        ordering = params.get("ordering", "-created_at")
        if ordering == "best_sellers":
            return queryset.annotate(
                sold_quantity=Coalesce(Sum("variants__order_lines__quantity", filter=Q(
                    variants__order_lines__order__status="COMPLETED",
                )), Value(0)),
            ).filter(sold_quantity__gt=0).order_by("-sold_quantity", "pk")
        if ordering in ("price", "-price"):
            queryset = queryset.annotate(price_usd=usd_minimum_price(rate))
            return queryset.order_by(F("price_usd").asc(nulls_last=True) if ordering == "price" else F("price_usd").desc(nulls_last=True), "pk")
        return queryset.order_by(ordering, "pk")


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
            Variant, pk=self.kwargs["pk"], product__published=True, product__archived_at__isnull=True, active=True,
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
    sku = serializers.RegexField(r"^[A-Za-z0-9][A-Za-z0-9._-]*$", max_length=80, error_messages={"invalid": "Use letters, digits, dot, dash or underscore in the SKU."})
    price = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"), required=False)
    cost = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0, required=False)
    # D-10 (owner, 2026-12-14): each SKU is priced in USD or KHR; a sale uses one currency.
    currency = serializers.ChoiceField(choices=["USD", "KHR"], default="USD")
    storage = serializers.CharField(max_length=40, required=False, allow_blank=True)
    ram = serializers.CharField(max_length=40, required=False, allow_blank=True)
    color = serializers.CharField(max_length=60, required=False, allow_blank=True)
    barcode = serializers.RegexField(r"^[A-Za-z0-9-]*$", max_length=64, required=False, allow_blank=True, allow_null=True,
                                     error_messages={"invalid": "Use letters, digits or dash in the barcode."})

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
    archived = serializers.BooleanField(required=False, help_text="true archives the product (it is unpublished); false restores it.")

    class Meta:
        model = Product
        fields = [
            "title", "title_km", "slug", "brand", "category", "description", "description_km", "specifications", "images",
            "feature", "published", "variants", "compatible_products", "archived",
        ]

    def validate_images(self, urls):
        if len(set(urls)) != len(urls):
            raise ValidationError("Each photo can appear only once.")
        return validate_images(urls)

    def validate_specifications(self, values):
        """Values are keyed by a spec definition and match its type. null records "not stated"."""
        definitions = {definition.key: definition for definition in SpecDefinition.objects.filter(key__in=list(values))}
        unknown = sorted(set(values) - set(definitions))
        if unknown:
            raise ValidationError(f"Unknown specification: {', '.join(unknown)}. Add it under Specifications first.")
        cleaned = {}
        for key, value in values.items():
            kind = definitions[key].kind
            if value is None:
                cleaned[key] = None
            elif kind == SpecDefinition.Kind.BOOLEAN and isinstance(value, bool):
                cleaned[key] = value
            elif kind == SpecDefinition.Kind.NUMBER and isinstance(value, (int, float)) and not isinstance(value, bool) and abs(value) < 10**9:
                cleaned[key] = value
            elif kind == SpecDefinition.Kind.TEXT and isinstance(value, str) and value.strip() and len(value) <= 200:
                cleaned[key] = value.strip()
            else:
                raise ValidationError(f"{definitions[key].label}: expected {SpecDefinition.Kind(kind).label.lower()}" + (" up to 200 characters." if kind == SpecDefinition.Kind.TEXT else "."))
        return cleaned

    def validate_compatible_products(self, targets):
        if self.instance and any(target.pk == self.instance.pk for target in targets):
            raise ValidationError("A product cannot be compatible with itself.")
        return targets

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
        seen_barcodes = set()
        for variant in variants:
            sku = variant.get("sku", "").upper()
            variant_id = variant.get("id")
            if not sku or not variant.get("name") or variant.get("price") is None:
                raise ValidationError({"variants": "Each submitted variant requires a SKU, name and price."})
            variant["sku"] = sku
            for attribute in ("storage", "ram", "color"):
                if attribute in variant:
                    variant[attribute] = " ".join(variant[attribute].split())
            if sku in seen_skus or (variant_id and variant_id in seen_ids):
                raise ValidationError({"variants": "Each variant can only appear once."})
            if variant_id and (instance is None or not instance.variants.filter(pk=variant_id).exists()):
                raise ValidationError({"variants": "A variant does not belong to this product."})
            if Variant.objects.filter(sku=sku).exclude(pk=variant_id).exists():
                raise ValidationError({"variants": f"The SKU {sku} is already in use."})
            if "barcode" in variant:
                variant["barcode"] = (variant["barcode"] or "").strip().upper() or None
                code = variant["barcode"]
                if code and (code in seen_barcodes or Variant.objects.filter(barcode=code).exclude(pk=variant_id).exists()):
                    raise ValidationError({"variants": f"The barcode {code} is already in use."})
                seen_barcodes.add(code)
            seen_skus.add(sku)
            seen_ids.add(variant_id)
        return attrs

    @transaction.atomic
    def save(self, **kwargs):
        variants = sorted(self.validated_data.pop("variants", []), key=lambda data: data.get("id", 0))
        archive = self.validated_data.pop("archived", None)
        was_archived = bool(self.instance and self.instance.archived_at)
        if archive is True and not was_archived:
            kwargs.update(archived_at=timezone.now(), published=False)
        elif archive is False and was_archived:
            kwargs["archived_at"] = None
        elif was_archived and self.validated_data.get("published"):
            raise ValidationError({"published": "Restore this product before publishing it."})
        try:
            with transaction.atomic():
                product = self._save_with_variants(variants, **kwargs)
        except IntegrityError as error:
            raise ValidationError({"variants": "Each SKU must be unique, and two variants of a product cannot share condition, storage, RAM and colour."}) from error
        self._check_publishable(product)
        if archive is not None and archive != was_archived:
            AuditEvent.objects.create(
                actor=self.context["request"].user, action="CATALOG_ARCHIVED" if archive else "CATALOG_RESTORED",
                target=f"product:{product.pk}", details={"slug": product.slug},
            )
        return product

    @staticmethod
    def _check_publishable(product):
        """A published product needs a photo and sellable variants in one currency; checked on the saved state."""
        if not product.published:
            return
        active = list(product.variants.filter(active=True))
        problems = []
        if not product.images:
            problems.append("Add at least one photo.")
        if not active:
            problems.append("Add at least one active variant.")
        if any(variant.price <= 0 for variant in active):
            problems.append("Every active variant needs a price above zero.")
        if len({variant.currency for variant in active}) > 1:
            problems.append("All active variants of a product must use the same currency.")
        if problems:
            raise ValidationError({"published": problems})

    def _save_with_variants(self, variants, **kwargs):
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
        self._refuse_duplicate_configurations(product)
        AuditEvent.objects.create(
            actor=self.context["request"].user, action="CATALOG_SAVED", target=f"product:{product.pk}",
            details={"slug": product.slug, "published": product.published},
        )
        return product

    @staticmethod
    def _refuse_duplicate_configurations(product):
        """Same check as the database constraint, but case-insensitive and with a clear message."""
        seen = {}
        for variant in product.variants.order_by("id"):
            configuration = (variant.condition, variant.storage.casefold(), variant.ram.casefold(), variant.color.casefold())
            if configuration in seen:
                raise ValidationError({"variants": f"{seen[configuration]} and {variant.sku} have the same condition, storage, RAM and colour."})
            seen[configuration] = variant.sku


class ManageCatalog:
    serializer_class = ProductWriteSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Product.objects.none()
        if not allowed(self.request.user, "manage_catalog"):
            raise PermissionDenied()
        search = self.request.query_params.get("search", "").strip()[:120]
        queryset = products(public=False).order_by("title", "id")
        if self.request.method == "GET" and "slug" not in self.kwargs:
            # Lists show current products by default; ?archived=true lists the archive.
            archived = self.request.query_params.get("archived") == "true"
            queryset = queryset.filter(archived_at__isnull=not archived)
        return queryset.filter(title__icontains=search) if search else queryset

    def response_serializer(self):
        return StaffProductSerializer if allowed(self.request.user, "see_cost") else AdminProductSerializer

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
    reference_ordering = ("name",)

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.serializer_class.Meta.model.objects.none()
        if not allowed(self.request.user, "manage_catalog"):
            raise PermissionDenied()
        return self.serializer_class.Meta.model.objects.order_by(*self.reference_ordering)

    @transaction.atomic
    def perform_create(self, serializer):
        self.get_queryset()
        instance = serializer.save()
        self._audit("CATALOG_REFERENCE_CREATED", instance)

    @transaction.atomic
    def perform_update(self, serializer):
        self._audit("CATALOG_REFERENCE_UPDATED", serializer.save())

    def _audit(self, action, instance):
        AuditEvent.objects.create(
            actor=self.request.user, action=action, target=f"{instance._meta.model_name}:{instance.pk}",
            details={field: getattr(instance, field) for field in ("slug", "key") if hasattr(instance, field)},
        )


class ManageReferenceDetail(ManageReferenceCatalog):
    """Names and labels can be corrected; slugs and keys stay fixed because links and stored values use them."""

    http_method_names = ["get", "patch", "head", "options"]
    lookup_field = "slug"

    def get_serializer(self, *args, **kwargs):
        serializer = super().get_serializer(*args, **kwargs)
        serializer.fields[self.lookup_field].read_only = True
        return serializer


class AdminBrandView(ManageReferenceCatalog, generics.ListCreateAPIView):
    serializer_class = BrandSerializer


class AdminCategoryView(ManageReferenceCatalog, generics.ListCreateAPIView):
    serializer_class = CategorySerializer


class AdminBrandDetailView(ManageReferenceDetail, generics.RetrieveUpdateAPIView):
    serializer_class = BrandSerializer


class AdminCategoryDetailView(ManageReferenceDetail, generics.RetrieveUpdateAPIView):
    serializer_class = CategorySerializer


class AdminSpecDefinitionView(ManageReferenceCatalog, generics.ListCreateAPIView):
    serializer_class = SpecDefinitionSerializer
    reference_ordering = ("position", "key")


class AdminSpecDefinitionDetailView(ManageReferenceDetail, generics.RetrieveUpdateAPIView):
    serializer_class = SpecDefinitionSerializer
    reference_ordering = ("position", "key")
    lookup_field = "key"
