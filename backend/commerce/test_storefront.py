"""Phase 07 storefront API tests: exchange rate (D-12), shop filters and account wishlists."""

from datetime import timedelta
from unittest.mock import patch

from django.db import transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import AppendOnlyError, AuditEvent, ExchangeRate, Inventory, Order, OrderLine, Product, User, Variant, WishlistItem
from .stock import apply_movement, lock_balance
from .test_catalog import ADMIN, PUBLIC, CatalogFixtures

RATES = "/api/v1/admin/exchange-rates/"
PUBLIC_RATE = "/api/v1/catalog/exchange-rate/"
WISHLIST = "/api/v1/wishlist/"


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


class ExchangeRateTests(CatalogFixtures, TestCase):
    def test_owner_sets_a_rate_that_the_shop_reads_and_history_is_kept(self):
        self.assertEqual(APIClient().get(PUBLIC_RATE).status_code, 404)
        response = self.client.post(RATES, {"rate": "4100", "note": "Bank board rate"}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertTrue(AuditEvent.objects.filter(action="EXCHANGE_RATE_SET", details__rate="4100.0000").exists())
        public = APIClient().get(PUBLIC_RATE).data
        self.assertEqual((public["base_currency"], public["quote_currency"], public["rate"], public["source"]), ("USD", "KHR", "4100.0000", "MANUAL"))
        self.assertNotIn("note", public)
        self.assertNotIn("created_by", public)

        later = timezone.now() + timedelta(days=2)
        response = self.client.post(RATES, {"rate": "4050", "effective_from": later.isoformat()}, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(APIClient().get(PUBLIC_RATE).data["rate"], "4100.0000")  # Scheduled, not yet in effect.
        history = self.client.get(RATES).data["results"]
        self.assertEqual([(row["rate"], row["current"]) for row in history], [("4050.0000", False), ("4100.0000", True)])
        with patch("django.utils.timezone.now", return_value=later + timedelta(minutes=1)):
            self.assertEqual(APIClient().get(PUBLIC_RATE).data["rate"], "4050.0000")

    def test_rate_input_is_checked(self):
        for body in ({"rate": "41"}, {"rate": "41000"}, {"rate": "abc"}, {},
                     {"rate": "4100", "effective_from": (timezone.now() - timedelta(hours=1)).isoformat()},
                     {"rate": "4100", "effective_from": (timezone.now() + timedelta(days=120)).isoformat()}):
            self.assertEqual(self.client.post(RATES, body, format="json").status_code, 400, body)
        self.assertFalse(ExchangeRate.objects.exists())

    def test_only_the_owner_or_a_delegate_sets_rates(self):
        cashier = User.objects.create(username="cashier", role=User.Role.CASHIER)
        customer = User.objects.create(username="buyer", role=User.Role.CUSTOMER)
        for user in (self.manager, cashier, customer):
            self.assertEqual(client_for(user).post(RATES, {"rate": "4100"}, format="json").status_code, 403, user.username)
            self.assertEqual(client_for(user).get(RATES).status_code, 403, user.username)
        self.assertIn(APIClient().post(RATES, {"rate": "4100"}, format="json").status_code, (401, 403))
        self.manager.permissions = {"manage_exchange_rate": True}
        self.manager.save(update_fields=["permissions"])
        self.assertEqual(client_for(self.manager).post(RATES, {"rate": "4100"}, format="json").status_code, 201)

    def test_rates_are_append_only(self):
        self.client.post(RATES, {"rate": "4100"}, format="json")
        rate = ExchangeRate.objects.get()
        rate.rate = 1
        with self.assertRaises(AppendOnlyError):
            rate.save()
        with self.assertRaises(AppendOnlyError):
            ExchangeRate.objects.update(rate=1)
        with self.assertRaises(AppendOnlyError):
            ExchangeRate.objects.all().delete()
        self.assertEqual(self.client.patch(RATES, {"rate": "1"}, format="json").status_code, 405)
        self.assertEqual(self.client.delete(RATES).status_code, 405)


class ShopFilterTests(CatalogFixtures, TestCase):
    def stock(self, sku, quantity):
        with transaction.atomic():
            balance = lock_balance(Inventory.objects.get(variant__sku=sku).pk)
            apply_movement(balance, kind="RECEIPT", quantity=quantity, on_hand=quantity, reference="test", reason="test", actor=self.owner)

    def test_storage_condition_stock_and_id_filters(self):
        small = self.create("Small Phone", sku="SM-64", storage="64 GB")
        big = self.create("Big Phone", sku="BG-1T", storage="1 TB")
        used = self.create("Used Phone", sku="US-128", condition="USED")
        self.stock("SM-64", 2)
        self.assertEqual(self.public_slugs("?storage=1%20tb"), [big["slug"]])
        self.assertEqual(self.public_slugs("?storage=128%20GB&condition=NEW"), [])
        self.assertEqual(self.public_slugs("?storage=128%20GB&condition=USED"), [used["slug"]])
        self.assertEqual(self.public_slugs("?in_stock=true"), [small["slug"]])
        self.assertEqual(sorted(self.public_slugs(f"?ids={small['id']},{big['id']}")), sorted([small["slug"], big["slug"]]))
        self.assertEqual(APIClient().get(PUBLIC + "?ids=1;DROP").status_code, 400)
        self.assertEqual(sorted(self.public_slugs(f"?slugs={small['slug']},{used['slug']},missing")), sorted([small["slug"], used["slug"]]))
        self.assertEqual(APIClient().get(PUBLIC + "?slugs=a%20b").status_code, 400)
        metadata = APIClient().get("/api/v1/catalog/metadata/").data
        self.assertEqual(metadata["storages"], ["64 GB", "128 GB", "1 TB"])
        self.create("Hidden Phone", sku="HD-1", published=False, storage="2 TB")
        metadata = APIClient().get("/api/v1/catalog/metadata/").data
        self.assertNotIn("2 TB", metadata["storages"])
        self.assertEqual({row["slug"]: row["product_count"] for row in metadata["categories"]}, {"smartphones": 3, "accessories": 0})
        self.assertEqual([row["product_count"] for row in metadata["brands"]], [3])
        self.assertEqual(metadata["conditions"], ["NEW", "USED"])
        Product.objects.filter(slug=small["slug"]).update(feature="Featured")
        self.assertEqual(self.public_slugs("?featured=true"), [small["slug"]])

    def test_best_sellers_come_only_from_completed_orders(self):
        # AT-BR12-3: the home page labels this slot "Best sellers" only when this list is not empty.
        sold = self.create("Sold Phone", sku="SOLD-1")
        self.create("Open Order Phone", sku="OPEN-1")
        self.assertEqual(self.public_slugs("?ordering=best_sellers"), [])
        for number, sku, status in [("P7-SOLD", "SOLD-1", "COMPLETED"), ("P7-OPEN", "OPEN-1", "CONFIRMED")]:
            order = Order.objects.create(
                number=number, channel="ONLINE", actor=self.owner, status=status, payment_status="PAID",
                fulfillment_method="PICKUP", payment_method="COD", currency="USD", subtotal="10.00", total="10.00",
                idempotency_key=number, request_hash="phase07",
            )
            variant = Variant.objects.get(sku=sku)
            OrderLine.objects.create(order=order, variant=variant, name=variant.name, sku=sku, quantity=2, unit_price="5.00", unit_cost="1.00")
        self.assertEqual(self.public_slugs("?ordering=best_sellers"), [sold["slug"]])

    def test_search_matches_every_word_across_fields(self):
        self.create("Pixel Ten", sku="PX-128", storage="128 GB", color="Obsidian")
        self.create("Pixel Nine", sku="PX9-256", name="256 GB", storage="256 GB", color="Porcelain")
        self.assertEqual(self.public_slugs("?search=pixel%20128"), ["pixel-ten"])
        self.assertEqual(self.public_slugs("?search=porcelain"), ["pixel-nine"])
        self.assertEqual(self.public_slugs("?search=acme%20smartphones%20px9"), ["pixel-nine"])
        self.assertEqual(self.public_slugs("?search=pixel%20missing"), [])

    def test_page_size_is_capped(self):
        for index in range(3):
            self.create(f"Phone {index}", sku=f"PG-{index}", color=f"C{index}")
        response = APIClient().get(PUBLIC + "?page_size=2")
        self.assertEqual((response.data["count"], len(response.data["results"])), (3, 2))
        self.assertIsNotNone(response.data["next"])
        self.assertEqual(len(APIClient().get(PUBLIC + "?page_size=500").data["results"]), 3)

    def test_price_filter_and_order_compare_riel_through_the_rate(self):
        self.create("Dollar Phone", sku="USD-1", price="300.00")
        self.create("Riel Phone", sku="KHR-1", price="1640000", currency="KHR")  # USD 400 at 4,100.
        self.create("Dear Phone", sku="USD-2", price="500.00")
        # Without a rate a riel price cannot be placed in a dollar range, so it is left out and sorts last.
        self.assertEqual(self.public_slugs("?min_price=350&max_price=450"), [])
        self.assertEqual(self.public_slugs("?ordering=price"), ["dollar-phone", "dear-phone", "riel-phone"])
        self.client.post(RATES, {"rate": "4100"}, format="json")
        self.assertEqual(self.public_slugs("?min_price=350&max_price=450"), ["riel-phone"])
        self.assertEqual(self.public_slugs("?ordering=price"), ["dollar-phone", "riel-phone", "dear-phone"])
        self.assertEqual(self.public_slugs("?ordering=-price"), ["dear-phone", "riel-phone", "dollar-phone"])


class WishlistTests(CatalogFixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.customer = User.objects.create(username="buyer", role=User.Role.CUSTOMER)
        self.shopper = client_for(self.customer)
        self.phone = self.create("Saved Phone", sku="SV-1")

    def test_signed_in_customers_keep_a_wishlist(self):
        self.assertIn(APIClient().get(WISHLIST).status_code, (401, 403))
        first = self.shopper.post(WISHLIST, {"product_slug": self.phone["slug"]}, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        again = self.shopper.post(WISHLIST, {"product_slug": self.phone["slug"]}, format="json")
        self.assertEqual((again.status_code, again.data["id"]), (200, first.data["id"]))
        rows = self.shopper.get(WISHLIST).data
        self.assertEqual([row["product"]["slug"] for row in rows], [self.phone["slug"]])
        self.assertNotIn("cost", str(rows))
        other = client_for(User.objects.create(username="other", role=User.Role.CUSTOMER))
        self.assertEqual(other.get(WISHLIST).data, [])
        self.assertEqual(other.delete(f"{WISHLIST}{first.data['id']}/").status_code, 404)
        self.assertEqual(self.shopper.delete(f"{WISHLIST}{first.data['id']}/").status_code, 204)
        self.assertEqual(self.shopper.get(WISHLIST).data, [])

    def test_only_products_on_sale_can_be_saved_or_listed(self):
        draft = self.create("Draft Phone", sku="DR-1", published=False)
        self.assertEqual(self.shopper.post(WISHLIST, {"product_slug": draft["slug"]}, format="json").status_code, 400)
        self.assertEqual(self.shopper.post(WISHLIST, {"product_slug": "no-such-phone"}, format="json").status_code, 400)
        self.shopper.post(WISHLIST, {"product_slug": self.phone["slug"]}, format="json")
        self.client.patch(ADMIN + self.phone["slug"] + "/", {"archived": True}, format="json")
        self.assertEqual(self.shopper.get(WISHLIST).data, [])
        self.assertEqual(WishlistItem.objects.count(), 1)  # Kept, so restoring the product brings it back.
        self.client.patch(ADMIN + self.phone["slug"] + "/", {"archived": False}, format="json")
        self.client.patch(ADMIN + self.phone["slug"] + "/", {"published": True}, format="json")
        self.assertEqual(len(self.shopper.get(WISHLIST).data), 1)

    def test_wishlist_size_is_limited(self):
        second = self.create("Second Phone", sku="SV-2", color="Blue")
        with patch("commerce.storefront_views.WISHLIST_LIMIT", 1):
            self.assertEqual(self.shopper.post(WISHLIST, {"product_slug": self.phone["slug"]}, format="json").status_code, 201)
            response = self.shopper.post(WISHLIST, {"product_slug": second["slug"]}, format="json")
            self.assertEqual(response.status_code, 400)
            self.assertIn("full", str(response.data))

    def test_wishlist_list_query_count_does_not_grow(self):
        for index in range(4):
            product = self.create(f"Extra {index}", sku=f"EX-{index}", color=f"E{index}")
            WishlistItem.objects.create(user=self.customer, product=Product.objects.get(slug=product["slug"]))
        with self.assertNumQueries(4):  # Items, products, variants, compatibility; not one per item.
            self.assertEqual(len(self.shopper.get(WISHLIST).data), 4)
