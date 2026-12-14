"""Phase 05 catalog tests: rules for SKUs, prices, variants, specs, archive, publishing, compatibility and access."""

from decimal import Decimal
from io import BytesIO, StringIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from PIL import Image
from rest_framework.test import APIClient

from .models import AuditEvent, Brand, Category, DeviceIdentifier, DeviceUnit, Inventory, Location, Product, SpecDefinition, User, Variant
from .services import Conflict, checkout

ADMIN = "/api/v1/admin/products/"
PUBLIC = "/api/v1/catalog/products/"


class CatalogFixtures:
    def setUp(self):
        self.owner = User.objects.create(username="owner", role=User.Role.OWNER)
        self.manager = User.objects.create(username="manager", role=User.Role.MANAGER)
        self.location = Location.objects.create(code="MAIN", name="Store")
        self.brand = Brand.objects.create(name="Acme", slug="acme")
        self.phones = Category.objects.create(name="Smartphones", slug="smartphones")
        self.accessories = Category.objects.create(name="Accessories", slug="accessories")
        SpecDefinition.objects.create(key="display", label="Display", kind="TEXT", position=10)
        SpecDefinition.objects.create(key="battery_mah", label="Battery", kind="NUMBER", unit="mAh", position=20)
        SpecDefinition.objects.create(key="esim", label="eSIM", kind="BOOLEAN", position=30)
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def payload(self, title, *, sku, category="smartphones", published=True, **variant):
        return {
            "title": title, "brand": "acme", "category": category, "published": published,
            "images": ["/images/iphone.webp"],
            "variants": [{"sku": sku, "name": variant.pop("name", "128 GB"), "price": variant.pop("price", "500.00"),
                          "cost": "350.00", "storage": "128 GB", **variant}],
        }

    def create(self, title, **options):
        response = self.client.post(ADMIN, self.payload(title, **options), format="json")
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def public_slugs(self, query=""):
        response = APIClient().get(PUBLIC + query)
        self.assertEqual(response.status_code, 200, response.data)
        return [item["slug"] for item in response.data["results"]]


class SkuAndPriceTests(CatalogFixtures, TestCase):
    def test_sku_is_unique_case_insensitively_and_in_the_database(self):
        self.create("Phone A", sku="acm-a-128")
        response = self.client.post(ADMIN, self.payload("Phone B", sku="ACM-A-128"), format="json")
        self.assertEqual(response.status_code, 400)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Variant.objects.create(product=Product.objects.get(slug="phone-a"), sku="ACM-A-128", name="Copy", price=1, color="Red")

    def test_unsafe_sku_is_rejected(self):
        for sku in ("../etc", "A B", "<b>x</b>", ""):
            response = self.client.post(ADMIN, self.payload("Phone", sku=sku), format="json")
            self.assertEqual(response.status_code, 400, sku)

    def test_prices_must_be_positive_and_riel_whole(self):
        for price in ("0", "-1.00", "abc", "1.234"):
            response = self.client.post(ADMIN, self.payload("Phone", sku="P-1", price=price), format="json")
            self.assertEqual(response.status_code, 400, price)
        response = self.client.post(ADMIN, self.payload("Phone", sku="P-1", price="4000.50", currency="KHR"), format="json")
        self.assertEqual(response.status_code, 400)
        self.create("Riel Phone", sku="P-KHR", price="4000000", currency="KHR")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Variant.objects.filter(sku="P-KHR").update(price=Decimal("-1"))

    def test_a_product_cannot_mix_currencies(self):
        product = self.create("Phone", sku="P-USD")
        response = self.client.patch(ADMIN + product["slug"] + "/", {"variants": [
            {"sku": "P-KHR", "name": "256 GB", "price": "4000000", "currency": "KHR", "storage": "256 GB"},
        ]}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("same currency", str(response.data))
        self.assertFalse(Variant.objects.filter(sku="P-KHR").exists())


class VariantAttributeTests(CatalogFixtures, TestCase):
    def test_duplicate_configuration_is_rejected_in_one_request(self):
        payload = self.payload("Phone", sku="P-1", color="Black")
        payload["variants"].append({**payload["variants"][0], "sku": "P-2", "color": " black "})
        response = self.client.post(ADMIN, payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Product.objects.filter(slug="phone").exists())

    def test_duplicate_configuration_is_rejected_against_saved_variants(self):
        product = self.create("Phone", sku="P-1", color="Black")
        response = self.client.patch(ADMIN + product["slug"] + "/", {"variants": [
            {"sku": "P-2", "name": "Copy", "price": "500.00", "storage": "128  gb", "color": "BLACK"},
        ]}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Variant.objects.filter(sku="P-2").exists())

    def test_database_rejects_duplicate_configuration(self):
        product = Product.objects.create(title="Raw", slug="raw", brand=self.brand, category=self.phones)
        Variant.objects.create(product=product, sku="R-1", name="A", price=1, storage="64 GB", color="Red")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Variant.objects.create(product=product, sku="R-2", name="B", price=1, storage="64 GB", color="Red")
        Variant.objects.create(product=product, sku="R-3", name="Used", price=1, storage="64 GB", color="Red",
                               condition=Variant.Condition.USED)


class SpecificationTests(CatalogFixtures, TestCase):
    def test_values_follow_their_definitions_and_null_means_unknown(self):
        payload = self.payload("Phone", sku="P-1")
        payload["specifications"] = {"display": " 6.1-inch OLED ", "battery_mah": 4500, "esim": None}
        response = self.client.post(ADMIN, payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["specifications"], {"display": "6.1-inch OLED", "battery_mah": 4500, "esim": None})
        public = APIClient().get(PUBLIC + "phone/").data
        self.assertIsNone(public["specifications"]["esim"])

    def test_unknown_keys_and_wrong_types_are_rejected(self):
        for specs in ({"colour_depth": "10-bit"}, {"battery_mah": "lots"}, {"esim": "yes"}, {"display": ""},
                      {"display": "x" * 201}, {"battery_mah": True}):
            payload = self.payload("Phone", sku="P-1")
            payload["specifications"] = specs
            self.assertEqual(self.client.post(ADMIN, payload, format="json").status_code, 400, specs)

    def test_definition_kind_is_locked_once_used(self):
        payload = self.payload("Phone", sku="P-1")
        payload["specifications"] = {"battery_mah": 4500}
        self.client.post(ADMIN, payload, format="json")
        locked = self.client.patch("/api/v1/admin/spec-definitions/battery_mah/", {"kind": "TEXT"}, format="json")
        self.assertEqual(locked.status_code, 400)
        relabel = self.client.patch("/api/v1/admin/spec-definitions/battery_mah/", {"label_km": "ថ្ម", "key": "renamed"}, format="json")
        self.assertEqual(relabel.status_code, 200, relabel.data)
        self.assertEqual(relabel.data["key"], "battery_mah")
        self.assertTrue(AuditEvent.objects.filter(action="CATALOG_REFERENCE_UPDATED", target__startswith="specdefinition:").exists())

    def test_metadata_lists_definitions_in_order(self):
        keys = [entry["key"] for entry in APIClient().get("/api/v1/catalog/metadata/").data["specifications"]]
        self.assertEqual(keys, ["display", "battery_mah", "esim"])


class PublishingAndArchiveTests(CatalogFixtures, TestCase):
    def test_public_endpoints_show_only_published_current_products(self):
        self.create("Shown", sku="S-1")
        self.create("Draft", sku="D-1", published=False)
        archived = self.create("Old", sku="O-1")
        self.client.patch(ADMIN + archived["slug"] + "/", {"archived": True}, format="json")
        self.create("Inactive", sku="I-1")
        Variant.objects.filter(sku="I-1").update(active=False)
        self.assertEqual(self.public_slugs(), ["shown"])
        for slug in ("draft", "old", "inactive"):
            self.assertEqual(APIClient().get(PUBLIC + slug + "/").status_code, 404, slug)

    def test_publishing_requires_a_photo(self):
        payload = self.payload("Phone", sku="P-1")
        payload["images"] = []
        response = self.client.post(ADMIN, payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("photo", str(response.data))
        payload["published"] = False
        self.assertEqual(self.client.post(ADMIN, payload, format="json").status_code, 201)

    def test_archive_unpublishes_keeps_history_and_restores(self):
        product = self.create("Phone", sku="P-1")
        archived = self.client.patch(ADMIN + product["slug"] + "/", {"archived": True}, format="json")
        self.assertEqual(archived.status_code, 200, archived.data)
        self.assertTrue(archived.data["archived"])
        self.assertFalse(archived.data["published"])
        self.assertTrue(Variant.objects.filter(sku="P-1").exists())
        republish = self.client.patch(ADMIN + product["slug"] + "/", {"published": True}, format="json")
        self.assertEqual(republish.status_code, 400)
        self.assertNotIn(product["slug"], [item["slug"] for item in self.client.get(ADMIN).data["results"]])
        self.assertIn(product["slug"], [item["slug"] for item in self.client.get(ADMIN + "?archived=true").data["results"]])
        restored = self.client.patch(ADMIN + product["slug"] + "/", {"archived": False, "published": True}, format="json")
        self.assertEqual(restored.status_code, 200, restored.data)
        self.assertFalse(restored.data["archived"])
        self.assertEqual(self.public_slugs(), ["phone"])
        actions = list(AuditEvent.objects.filter(target=f"product:{product['id']}").values_list("action", flat=True))
        self.assertIn("CATALOG_ARCHIVED", actions)
        self.assertIn("CATALOG_RESTORED", actions)

    def test_database_keeps_archived_products_unpublished(self):
        product = Product.objects.create(title="Raw", slug="raw", brand=self.brand, category=self.phones)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.filter(pk=product.pk).update(published=True, archived_at="2026-01-01T00:00:00Z")

    def test_archived_products_cannot_be_sold(self):
        product = self.create("Phone", sku="P-1", track_serial=False)
        variant = Variant.objects.get(sku="P-1")
        Inventory.objects.filter(variant=variant).update(on_hand=5)
        self.client.patch(ADMIN + product["slug"] + "/", {"archived": True}, format="json")
        for channel in ("ONLINE", "POS"):
            with self.assertRaises(Conflict):
                checkout(actor=self.owner, data={
                    "idempotency_key": "archived-" + channel, "items": [{"variant_id": variant.pk, "quantity": 1}],
                    "expected_total": Decimal("500.00"), "payment_method": "CASH", "fulfillment": "PICKUP",
                    "name": "Test", "phone": "012345678", "cash_received": Decimal("500.00"),
                }, channel=channel)

    def test_new_used_and_accessory_products_can_be_filtered(self):
        self.create("New Phone", sku="N-1")
        self.create("Used Phone", sku="U-1", condition="USED")
        self.create("Case", sku="C-1", category="accessories", storage="")
        self.assertEqual(self.public_slugs("?condition=USED"), ["used-phone"])
        self.assertEqual(self.public_slugs("?category=accessories"), ["case"])
        self.assertEqual(sorted(self.public_slugs("?category=smartphones")), ["new-phone", "used-phone"])

    def test_ordering_is_stable_for_equal_prices(self):
        for index in range(4):
            self.create(f"Phone {index}", sku=f"P-{index}")
        first = self.public_slugs("?ordering=price")
        self.assertEqual(first, self.public_slugs("?ordering=price"))
        self.assertEqual(first, [f"phone-{index}" for index in range(4)])


class PublicExposureTests(CatalogFixtures, TestCase):
    def test_public_views_exclude_cost_and_device_identifiers(self):
        product = self.create("Used Phone", sku="U-1", condition="USED", track_serial=True, price="321.00")
        variant = Variant.objects.get(sku="U-1")
        unit = DeviceUnit.objects.create(variant=variant, location=self.location, serial_number="SERIAL-SECRET-1",
                                         condition_grade="B", battery_health=None)
        DeviceIdentifier.objects.create(unit=unit, kind="IMEI", value="356938035643809")
        Inventory.objects.filter(variant=variant).update(on_hand=1)
        bodies = [APIClient().get(path).content.decode() for path in (
            PUBLIC, PUBLIC + product["slug"] + "/", f"/api/v1/catalog/variants/{variant.pk}/units/",
        )]
        for body in bodies:
            self.assertNotIn("350.00", body)
            self.assertNotIn('"cost"', body)
            self.assertNotIn("SERIAL-SECRET-1", body)
            self.assertNotIn("356938035643809", body)
        units = APIClient().get(f"/api/v1/catalog/variants/{variant.pk}/units/").data["results"]
        self.assertIsNone(units[0]["battery_health"])

    def test_staff_without_cost_access_see_archive_state_but_not_cost(self):
        self.create("Phone", sku="P-1")
        stock_keeper = User.objects.create(username="keeper", role=User.Role.MANAGER, permissions={"see_cost": False})
        client = APIClient()
        client.force_authenticate(stock_keeper)
        response = client.get(ADMIN)
        self.assertEqual(response.status_code, 200)
        self.assertIn("archived", response.data["results"][0])
        self.assertNotIn("cost", response.data["results"][0]["variants"][0])


class CompatibilityTests(CatalogFixtures, TestCase):
    def test_accessory_is_compatible_only_with_mapped_models(self):
        self.create("Phone A", sku="A-1")
        self.create("Phone B", sku="B-1")
        draft = self.create("Phone C", sku="C-1", published=False)
        payload = self.payload("Case", sku="CASE-1", category="accessories", storage="")
        payload["compatible_products"] = ["phone-a", draft["slug"]]
        case = self.client.post(ADMIN, payload, format="json")
        self.assertEqual(case.status_code, 201, case.data)
        public = APIClient().get(PUBLIC + "case/").data
        self.assertEqual(public["compatible_products"], ["phone-a"])
        self.assertEqual(APIClient().get(PUBLIC + "phone-b/").data["compatible_products"], [])

    def test_unknown_and_self_compatibility_are_rejected(self):
        product = self.create("Phone", sku="P-1")
        self.assertEqual(self.client.patch(ADMIN + product["slug"] + "/", {"compatible_products": ["missing"]}, format="json").status_code, 400)
        self.assertEqual(self.client.patch(ADMIN + product["slug"] + "/", {"compatible_products": [product["slug"]]}, format="json").status_code, 400)


class CatalogPermissionTests(CatalogFixtures, TestCase):
    def test_only_catalog_managers_can_write(self):
        paths = [ADMIN, "/api/v1/admin/brands/", "/api/v1/admin/categories/", "/api/v1/admin/spec-definitions/"]
        for role in (User.Role.CUSTOMER, User.Role.CASHIER, User.Role.STOCK_KEEPER):
            client = APIClient()
            client.force_authenticate(User.objects.create(username="user-" + role, role=role))
            for path in paths:
                self.assertEqual(client.get(path).status_code, 403, (role, path))
            self.assertEqual(client.post(ADMIN, self.payload("Phone", sku="X-1"), format="json").status_code, 403, role)
            self.assertEqual(client.patch("/api/v1/admin/brands/acme/", {"name": "Hacked"}, format="json").status_code, 403, role)
        self.assertEqual(APIClient().get(ADMIN).status_code, 401)
        self.assertEqual(Brand.objects.get(slug="acme").name, "Acme")

    def test_brand_and_category_names_can_change_but_slugs_cannot(self):
        response = self.client.patch("/api/v1/admin/categories/smartphones/", {"name_km": "ស្មាតហ្វូន", "slug": "moved"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["slug"], "smartphones")
        self.assertEqual(self.client.patch("/api/v1/admin/brands/acme/", {"name": "Acme Mobile"}, format="json").data["name"], "Acme Mobile")
        self.assertEqual(self.client.delete("/api/v1/admin/brands/acme/").status_code, 405)

    def test_cost_change_needs_cost_access(self):
        product = self.create("Phone", sku="P-1")
        variant = Variant.objects.get(sku="P-1")
        limited = User.objects.create(username="limited", role=User.Role.MANAGER, permissions={"see_cost": False})
        client = APIClient()
        client.force_authenticate(limited)
        response = client.patch(ADMIN + product["slug"] + "/", {"variants": [
            {"id": variant.pk, "sku": "P-1", "name": "128 GB", "price": "500.00", "cost": "1.00"},
        ]}, format="json")
        self.assertIn(response.status_code, (400, 403))
        variant.refresh_from_db()
        self.assertEqual(variant.cost, Decimal("350.00"))


def image_upload(name, content, content_type):
    return SimpleUploadedFile(name, content, content_type=content_type)


class MediaValidationTests(CatalogFixtures, TestCase):
    def test_unsafe_content_and_names_are_rejected_or_discarded(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
        html = b"<html><script>alert(1)</script></html>"
        for upload in (image_upload("logo.svg", svg, "image/svg+xml"), image_upload("photo.png", html, "image/png"),
                       image_upload("photo.jpg", b"", "image/jpeg")):
            response = self.client.post("/api/v1/admin/media/images/", {"image": upload}, format="multipart")
            self.assertEqual(response.status_code, 400, upload.name)
        buffer = BytesIO()
        Image.new("RGB", (40, 40), "teal").save(buffer, format="PNG")
        response = self.client.post("/api/v1/admin/media/images/", {
            "image": image_upload("../../evil name<script>.png", buffer.getvalue(), "image/png"),
        }, format="multipart")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertRegex(response.data["url"], r"^/media/catalog/[0-9a-f]{32}\.webp$")

    def test_product_photos_must_be_safe_links(self):
        for images in (["javascript:alert(1)"], ["http://example.com/a.jpg"], ["/images/../settings.py"],
                       ["/media/catalog/evil.svg"], ["/images/a.webp", "/images/a.webp"]):
            payload = self.payload("Phone", sku="P-1")
            payload["images"] = images
            self.assertEqual(self.client.post(ADMIN, payload, format="json").status_code, 400, images)


class CatalogQueryTests(CatalogFixtures, TestCase):
    def test_public_list_query_count_does_not_grow_with_products(self):
        def count():
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(APIClient().get(PUBLIC).status_code, 200)
            return len(queries)

        for index in range(2):
            self.create(f"Phone {index}", sku=f"P-{index}")
        small = count()
        for index in range(2, 8):
            payload = self.payload(f"Phone {index}", sku=f"P-{index}")
            payload["compatible_products"] = ["phone-0"]
            self.client.post(ADMIN, payload, format="json")
        self.assertEqual(count(), small)
        self.assertLessEqual(small, 6)

    def test_catalog_lookups_are_indexed(self):
        with connection.cursor() as cursor:
            product = connection.introspection.get_constraints(cursor, Product._meta.db_table)
            variant = connection.introspection.get_constraints(cursor, Variant._meta.db_table)
        indexed = {tuple(item["columns"]) for item in product.values() if item["index"] or item["unique"]}
        for columns in (("slug",), ("published",), ("archived_at",)):
            self.assertIn(columns, indexed)
        unique = {tuple(item["columns"]) for item in variant.values() if item["unique"]}
        self.assertIn(("sku",), unique)
        self.assertIn(("product_id", "condition", "storage", "ram", "color"), unique)


@override_settings(DEBUG=True)
class SeedCatalogTests(TestCase):
    def test_demo_catalog_covers_phase_05_cases_and_is_repeatable(self):
        call_command("seed_demo", stdout=StringIO())
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(Variant.objects.filter(sku="APL-IP16P-128-U").count(), 1)
        public = APIClient().get(PUBLIC).data["results"]  # fewer than one page of 24
        slugs = {item["slug"] for item in public}
        self.assertNotIn("wired-earphones", slugs)
        self.assertNotIn("clear-case-for-iphone-16-pro", slugs)
        self.assertTrue(Product.objects.get(slug="wired-earphones").archived_at)
        conditions = {variant["condition"] for item in public for variant in item["variants"]}
        self.assertEqual(conditions, {"NEW", "USED"})
        self.assertIn("accessories", {item["category_slug"] for item in public})
        defined = set(SpecDefinition.objects.values_list("key", flat=True))
        for product in Product.objects.all():
            self.assertLessEqual(set(product.specifications), defined, product.slug)
        self.assertIsNone(Product.objects.get(slug="honor-magic7-pro").specifications["esim"])
        iphone = next(item for item in public if item["slug"] == "iphone-16-pro")
        self.assertIn(0, [variant["available"] for variant in iphone["variants"]])
        case = Product.objects.get(slug="clear-case-for-iphone-16-pro")
        self.assertEqual(list(case.compatible_products.values_list("slug", flat=True)), ["iphone-16-pro"])
        self.assertFalse(Product.objects.get(slug="galaxy-s25-ultra").compatible_products.filter(pk=case.pk).exists())
        for sku in ("APL-IP16P-128-U", "GOO-P9P-128-U"):
            variant = Variant.objects.get(sku=sku)
            units = APIClient().get(f"/api/v1/catalog/variants/{variant.pk}/units/").data["results"]
            self.assertIn(None, [unit["battery_health"] for unit in units], sku)
            self.assertTrue(all(unit["condition_grade"] for unit in units), sku)
