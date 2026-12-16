"""Phase 08: the bag, pricing, delivery zones, checkout, holds, cancellation and status history."""
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier

from django.db import close_old_connections, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from .models import AuditEvent, Cart, CartItem, DeviceUnit, Order, OrderStatusChange, User
from .services import Conflict, checkout, expire_due_orders, record_mock_payment
from .stock import run_with_lock_retry
from .test_commerce import CommerceFixtures

ORDERS = "/api/v1/orders/"
CART = "/api/v1/cart/"
QUOTE = "/api/v1/checkout/quote/"


class CheckoutFixtures(CommerceFixtures):
    def setUp(self):
        super().setUp()
        self.phnom_penh = self.delivery_zone("phnom-penh")
        self.provinces = self.delivery_zone("provinces")
        self.manager = User.objects.create(username="manager", role=User.Role.MANAGER)
        self.shopper = self.client_for(self.customer)

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def body(self, variant, *, quantity=1, key="checkout-1", method="PICKUP", total="100.00", **extra):
        payload = {
            "items": [{"variant_id": variant.pk, "quantity": quantity}], "idempotency_key": key,
            "name": "Sokha Chan", "phone": "012 345 678", "payment_method": method,
            "fulfillment": "PICKUP", "expected_total": total,
        }
        payload.update(extra)
        return payload

    def delivery_body(self, variant, zone, **extra):
        total = Decimal("100.00") * extra.get("quantity", 1) + zone.fee_usd
        extra.setdefault("address", "House 12, Street 271")
        return self.body(variant, fulfillment="DELIVERY", zone=zone.pk, total=str(total), method=extra.pop("method", "COD"), **extra)


@override_settings(DEBUG=True, ENABLE_MOCK_PAYMENTS=True)
class BagAndQuoteTests(CheckoutFixtures, TestCase):
    def test_the_bag_and_the_quote_never_reserve_stock(self):
        variant = self.variant(2)
        added = self.shopper.post(CART + "items/", {"variant_id": variant.pk, "quantity": 2}, format="json")
        self.assertEqual(added.status_code, 200, added.data)
        self.assertEqual((added.data["count"], added.data["subtotal"]), (2, "200.00"))
        visitor = APIClient()
        quote = visitor.post(QUOTE, {"items": [{"variant_id": variant.pk, "quantity": 2}], "fulfillment": "PICKUP"}, format="json")
        self.assertEqual((quote.status_code, quote.data["total"], quote.data["can_checkout"]), (200, "200.00", True))
        self.assertEqual(self.balance(variant), (2, 0, 2))
        # Asking for more than is free is a warning in the bag, not a reservation or an error.
        more = self.shopper.post(CART + "items/", {"variant_id": variant.pk, "quantity": 1}, format="json")
        self.assertEqual(more.data["items"][0]["warnings"], ["LOW_STOCK"])
        self.assertEqual(self.balance(variant), (2, 0, 2))

    def test_the_bag_follows_the_account_and_merges_a_browser_bag_once(self):
        first, second = self.variant(5, sku="BAG-A"), self.variant(5, sku="BAG-B")
        self.shopper.post(CART + "items/", {"variant_id": first.pk, "quantity": 1}, format="json")
        browser_bag = {"items": [
            {"variant_id": first.pk, "quantity": 3}, {"variant_id": second.pk, "quantity": 1},
            {"variant_id": 999999, "quantity": 1},
        ]}
        merged = self.shopper.post(CART + "merge/", browser_bag, format="json")
        self.assertEqual((merged.status_code, merged.data["skipped"], merged.data["count"]), (200, 1, 4))
        again = self.shopper.post(CART + "merge/", browser_bag, format="json")
        self.assertEqual(again.data["count"], 4, "Merging the same bag twice must not double it.")
        other_device = self.client_for(self.customer).get(CART)
        self.assertEqual([line["quantity"] for line in other_device.data["items"]], [3, 1])
        line = other_device.data["items"][0]
        self.assertEqual(self.shopper.patch(f"{CART}items/{line['id']}/", {"quantity": 2}, format="json").data["count"], 3)
        self.assertEqual(self.shopper.delete(f"{CART}items/{line['id']}/").data["count"], 1)
        # Another person's bag line is not found, not editable.
        stranger = User.objects.create(username="stranger", role=User.Role.CUSTOMER)
        own = self.shopper.get(CART).data["items"][0]["id"]
        self.assertEqual(self.client_for(stranger).patch(f"{CART}items/{own}/", {"quantity": 5}, format="json").status_code, 404)
        self.assertIn(APIClient().get(CART).status_code, (401, 403))

    def test_bag_rejects_bad_quantities_mixed_currencies_and_sold_devices(self):
        variant = self.variant(3)
        for quantity in (0, -1, 501, "two"):
            response = self.shopper.post(CART + "items/", {"variant_id": variant.pk, "quantity": quantity}, format="json")
            self.assertEqual(response.status_code, 400, quantity)
        riel = self.variant(3, sku="RIEL")
        riel.currency = "KHR"
        riel.price = Decimal("400000")
        riel.save()
        self.shopper.post(CART + "items/", {"variant_id": variant.pk, "quantity": 1}, format="json")
        mixed = self.shopper.post(CART + "items/", {"variant_id": riel.pk, "quantity": 1}, format="json")
        self.assertEqual(mixed.status_code, 409)
        phone = self.variant(1, serialized=True, sku="USED")
        unit = phone.units.get()
        unit.status = DeviceUnit.Status.SOLD
        unit.save()
        sold = self.shopper.post(CART + "items/", {"variant_id": phone.pk, "quantity": 1, "unit_id": unit.pk}, format="json")
        self.assertEqual(sold.status_code, 409)

    def test_bag_flags_price_changes_and_stale_variants_and_checkout_refuses_them(self):
        variant, stale = self.variant(3, sku="PRICE"), self.variant(3, sku="STALE")
        for item in (variant, stale):
            self.shopper.post(CART + "items/", {"variant_id": item.pk, "quantity": 1}, format="json")
        variant.price = Decimal("120.00")
        variant.save()
        stale.active = False
        stale.save()
        bag = self.shopper.get(CART).data
        by_sku = {line["variant"]["sku"]: line for line in bag["items"]}
        self.assertTrue(by_sku["PRICE"]["price_changed"])
        self.assertEqual(by_sku["STALE"]["warnings"], ["UNAVAILABLE"])
        accepted = self.shopper.post(CART + "accept-prices/").data
        self.assertFalse(next(line for line in accepted["items"] if line["variant"]["sku"] == "PRICE")["price_changed"])
        items = [{"variant_id": variant.pk, "quantity": 1}, {"variant_id": stale.pk, "quantity": 1}]
        quote = self.shopper.post(QUOTE, {"items": items, "fulfillment": "PICKUP"}, format="json").data
        self.assertFalse(quote["can_checkout"])
        self.assertEqual(quote["total"], "120.00")
        refused = self.shopper.post(ORDERS, {**self.body(variant, total="220.00"), "items": items}, format="json")
        self.assertEqual(refused.status_code, 409)
        self.assertEqual(Order.objects.count(), 0)

    def test_server_prices_win_over_anything_the_client_sends(self):
        variant = self.variant(2)
        tampered = self.body(variant, total="1.00")
        tampered["items"][0].update(price="1.00", unit_price="1.00")
        tampered.update(subtotal="1.00", shipping="0.00", discount="99.00", tax="0.00")
        refused = self.shopper.post(ORDERS, tampered, format="json")
        self.assertEqual((refused.status_code, refused.data["total"]), (409, "100.00"))
        self.assertEqual(self.balance(variant), (2, 0, 2))
        tampered["expected_total"] = "100.00"
        placed = self.shopper.post(ORDERS, tampered, format="json")
        self.assertEqual(placed.status_code, 201, placed.data)
        self.assertEqual((placed.data["total"], placed.data["discount"], placed.data["items"][0]["unit_price"]), ("100.00", "0.00", "100.00"))

    def test_delivery_fees_come_from_zones_in_the_order_currency_and_are_snapshotted(self):
        variant = self.variant(3)
        quote = self.shopper.post(QUOTE, {"items": [{"variant_id": variant.pk, "quantity": 1}], "fulfillment": "DELIVERY", "zone": self.phnom_penh.pk}, format="json")
        self.assertEqual((quote.data["shipping"], quote.data["tax"], quote.data["total"]), ("1.50", "0.00", "101.50"))
        placed = self.shopper.post(ORDERS, self.delivery_body(variant, self.phnom_penh), format="json")
        self.assertEqual(placed.status_code, 201, placed.data)
        self.assertEqual((placed.data["shipping"], placed.data["delivery_zone_name"], placed.data["tax"]), ("1.50", "Phnom Penh", "0.00"))
        self.phnom_penh.fee_usd = Decimal("2.00")
        self.phnom_penh.save()
        self.assertEqual(self.shopper.get(f"{ORDERS}{placed.data['id']}/").data["shipping"], "1.50")
        riel = self.variant(2, sku="RIEL")
        riel.currency, riel.price = "KHR", Decimal("410000")
        riel.save()
        quote = self.shopper.post(QUOTE, {"items": [{"variant_id": riel.pk, "quantity": 1}], "fulfillment": "DELIVERY", "zone": self.phnom_penh.pk}, format="json")
        self.assertEqual((quote.data["currency"], quote.data["shipping"], quote.data["total"]), ("KHR", "6000.00", "416000.00"))

    def test_delivery_needs_an_active_zone_and_cod_only_where_offered(self):
        variant = self.variant(3)
        missing = self.delivery_body(variant, self.phnom_penh)
        missing.pop("zone")
        self.assertEqual(self.shopper.post(ORDERS, missing, format="json").status_code, 400)
        blank = self.delivery_body(variant, self.phnom_penh, key="blank", address="   ")
        self.assertEqual(self.shopper.post(ORDERS, blank, format="json").status_code, 400)
        cod_far = self.shopper.post(ORDERS, self.delivery_body(variant, self.provinces, key="far"), format="json")
        self.assertEqual(cod_far.status_code, 400)
        self.assertIn("payment_method", cod_far.data)
        khqr_far = self.shopper.post(ORDERS, self.delivery_body(variant, self.provinces, key="far-khqr", method="KHQR_MOCK"), format="json")
        self.assertEqual(khqr_far.status_code, 201, khqr_far.data)
        self.provinces.active = False
        self.provinces.save()
        closed = self.shopper.post(ORDERS, self.delivery_body(variant, self.provinces, key="closed", method="KHQR_MOCK"), format="json")
        self.assertEqual(closed.status_code, 400)
        self.assertEqual([zone["code"] for zone in APIClient().get("/api/v1/delivery-zones/").data], ["phnom-penh"])

    def test_only_the_owner_or_a_granted_person_edits_zones_and_real_fees_drop_the_demo_label(self):
        path = f"/api/v1/admin/delivery-zones/{self.phnom_penh.pk}/"
        self.phnom_penh.demo_fee = True
        self.phnom_penh.save()
        self.assertEqual(self.client_for(self.manager).patch(path, {"fee_usd": "2.00"}, format="json").status_code, 403)
        self.assertEqual(self.client_for(self.customer).get("/api/v1/admin/delivery-zones/").status_code, 403)
        owner = self.client_for(self.owner)
        self.assertEqual(owner.patch(path, {"fee_khr": "6000.5"}, format="json").status_code, 400)
        updated = owner.patch(path, {"fee_usd": "2.00"}, format="json")
        self.assertEqual((updated.status_code, updated.data["fee_usd"], updated.data["demo_fee"]), (200, "2.00", False))
        self.assertTrue(AuditEvent.objects.filter(action="DELIVERY_ZONE_UPDATE", actor=self.owner).exists())
        self.manager.permissions = {"manage_delivery": True}
        self.manager.save()
        self.assertEqual(self.client_for(self.manager).patch(path, {"cod_allowed": False}, format="json").status_code, 200)
        self.assertEqual(self.client_for(self.manager).delete(path).status_code, 405)


@override_settings(DEBUG=True, ENABLE_MOCK_PAYMENTS=True)
class OnlineOrderTests(CheckoutFixtures, TestCase):
    def test_retries_return_the_same_order_and_the_bag_empties_only_after_acceptance(self):
        variant, kept = self.variant(3, sku="ORDERED"), self.variant(3, sku="KEPT")
        for item in (variant, kept):
            self.shopper.post(CART + "items/", {"variant_id": item.pk, "quantity": 1}, format="json")
        out_of_stock = self.body(variant, quantity=4, total="400.00", key="too-many")
        self.assertEqual(self.shopper.post(ORDERS, out_of_stock, format="json").status_code, 409)
        self.assertEqual(self.shopper.get(CART).data["count"], 2, "A refused checkout leaves the bag alone.")
        body = self.body(variant)
        first = self.shopper.post(ORDERS, body, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertRegex(first.data["number"], r"^SMCS-\d{6}-[0-9A-HJKMNP-TV-Z]{6}$")
        # A refresh or double click repeats the request: the same order comes back and nothing is reserved twice.
        replay = self.shopper.post(ORDERS, body, format="json")
        self.assertEqual((replay.status_code, replay.data["id"]), (200, first.data["id"]))
        self.assertEqual(self.balance(variant), (3, 1, 2))
        self.assertEqual([line["variant"]["sku"] for line in self.shopper.get(CART).data["items"]], ["KEPT"])
        reused = self.shopper.post(ORDERS, {**body, "phone": "098 765 432"}, format="json")
        self.assertEqual(reused.status_code, 409)

    def test_cod_and_pickup_are_confirmed_unpaid_and_khqr_is_pending(self):
        variant = self.variant(5)
        pickup = self.shopper.post(ORDERS, self.body(variant, key="pickup"), format="json").data
        cod = self.shopper.post(ORDERS, self.delivery_body(variant, self.phnom_penh, key="cod"), format="json").data
        khqr = self.shopper.post(ORDERS, self.body(variant, key="khqr", method="KHQR_MOCK"), format="json").data
        self.assertEqual((pickup["status"], pickup["payment_status"], pickup["expires_at"]), ("CONFIRMED", "UNPAID", None))
        self.assertEqual((cod["status"], cod["payment_status"], cod["expires_at"]), ("CONFIRMED", "UNPAID", None))
        self.assertEqual((khqr["status"], khqr["payment_status"]), ("PENDING", "PENDING"))
        self.assertFalse(khqr["can_cancel"], "A payment still being decided must resolve before cancelling.")
        self.assertTrue(cod["can_cancel"])
        self.assertTrue(pickup["pickup_code"])
        self.assertEqual(self.balance(variant), (5, 3, 2))
        for order in (pickup, cod, khqr):
            self.assertEqual(order["receipt_number"], "", "No receipt without a verified payment.")
            self.assertEqual([payment["status"] for payment in order["payments"]], ["PENDING"] if order is khqr else [])
        changes = OrderStatusChange.objects.filter(order_id=cod["id"]).values_list("field", "to_status")
        self.assertCountEqual(changes, [("status", "CONFIRMED"), ("payment_status", "UNPAID"), ("fulfillment_status", "UNFULFILLED")])

    def test_holds_follow_the_payment_method(self):
        variant = self.variant(5)
        khqr = checkout(actor=self.customer, data=self.checkout_data(variant, key="hold-khqr", method="KHQR_MOCK"), channel="ONLINE")[0]
        cod = checkout(actor=self.customer, data=self.deliver(self.checkout_data(variant, key="hold-cod", method="COD")), channel="ONLINE")[0]
        pickup = checkout(actor=self.customer, data=self.checkout_data(variant, key="hold-pickup"), channel="ONLINE")[0]
        self.assertAlmostEqual(khqr.expires_at - khqr.created_at, timedelta(minutes=15), delta=timedelta(seconds=5))
        self.assertIsNone(cod.expires_at)
        self.assertIsNone(pickup.expires_at)
        record_mock_payment(order_id=khqr.pk, actor=self.owner, data={"outcome": "EXPIRED"})
        Order.objects.filter(pk=khqr.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(expire_due_orders(), 1)
        self.assertEqual(Order.objects.get(pk=khqr.pk).status, "CANCELLED")
        # Cash on delivery is never released by the clock; pickup's hold starts when the order is ready.
        self.action(pickup, "advance", target_status="PROCESSING")
        self.action(pickup, "advance", target_status="READY_FOR_PICKUP")
        pickup.refresh_from_db()
        self.assertAlmostEqual(pickup.expires_at - timezone.now(), timedelta(hours=48), delta=timedelta(seconds=30))
        Order.objects.filter(pk=pickup.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(expire_due_orders(), 1)
        cod.refresh_from_db()
        pickup.refresh_from_db()
        self.assertEqual((cod.status, pickup.status), ("CONFIRMED", "CANCELLED"))
        self.assertEqual(self.balance(variant), (5, 1, 4))
        history = OrderStatusChange.objects.filter(order=pickup, field="status").values_list("to_status", "actor_type")
        self.assertEqual(list(history)[-1], ("CANCELLED", "SYSTEM"))

    @override_settings(SMCS_KHQR_HOLD_MINUTES=5, SMCS_PICKUP_HOLD_HOURS=2)
    def test_hold_lengths_are_configurable(self):
        variant = self.variant(2)
        khqr = checkout(actor=self.customer, data=self.checkout_data(variant, key="short", method="KHQR_MOCK"), channel="ONLINE")[0]
        self.assertAlmostEqual(khqr.expires_at - khqr.created_at, timedelta(minutes=5), delta=timedelta(seconds=5))
        pickup = checkout(actor=self.customer, data=self.checkout_data(variant, key="short-pickup"), channel="ONLINE")[0]
        self.action(pickup, "advance", target_status="PROCESSING")
        self.action(pickup, "advance", target_status="READY_FOR_PICKUP")
        pickup.refresh_from_db()
        self.assertAlmostEqual(pickup.expires_at - timezone.now(), timedelta(hours=2), delta=timedelta(seconds=30))

    def test_customers_cancel_until_processing_and_staff_until_dispatch(self):
        variant = self.variant(4)
        early = self.shopper.post(ORDERS, self.body(variant, key="early"), format="json").data
        cancelled = self.shopper.post(f"{ORDERS}{early['id']}/actions/", {"action": "cancel"}, format="json")
        self.assertEqual((cancelled.status_code, cancelled.data["status"]), (200, "CANCELLED"))
        self.assertEqual(self.balance(variant), (4, 0, 4))
        again = self.shopper.post(f"{ORDERS}{early['id']}/actions/", {"action": "cancel"}, format="json")
        self.assertEqual((again.status_code, again.data["status"]), (200, "CANCELLED"), "Cancelling twice releases once.")
        self.assertEqual(self.balance(variant), (4, 0, 4))
        late = self.shopper.post(ORDERS, self.body(variant, key="late"), format="json").data
        self.assertTrue(late["can_cancel"])
        self.action(Order.objects.get(pk=late["id"]), "advance", target_status="PROCESSING")
        detail = self.shopper.get(f"{ORDERS}{late['id']}/").data
        self.assertFalse(detail["can_cancel"])
        refused = self.shopper.post(f"{ORDERS}{late['id']}/actions/", {"action": "cancel"}, format="json")
        self.assertEqual(refused.status_code, 409)
        staff = self.client_for(self.manager)
        self.assertTrue(staff.get(f"{ORDERS}{late['id']}/").data["can_cancel"])
        by_staff = staff.post(f"{ORDERS}{late['id']}/actions/", {"action": "cancel", "reason": "Customer called the store"}, format="json")
        self.assertEqual(by_staff.data["status"], "CANCELLED")
        shipped = self.shopper.post(ORDERS, self.delivery_body(variant, self.phnom_penh, key="shipped"), format="json").data
        order = Order.objects.get(pk=shipped["id"])
        self.action(order, "advance", target_status="PROCESSING")
        self.action(order, "advance", target_status="SHIPPED")
        self.assertEqual(staff.post(f"{ORDERS}{order.pk}/actions/", {"action": "cancel"}, format="json").status_code, 409)
        self.assertEqual(self.balance(variant), (4, 1, 3))

    def test_a_paid_cancellation_is_marked_for_refund_and_the_refund_settles_it(self):
        variant = self.variant(2, serialized=True)
        order = self.shopper.post(ORDERS, self.body(variant, key="paid", method="KHQR_MOCK"), format="json").data
        record_mock_payment(order_id=order["id"], actor=self.owner, data={"outcome": "SUCCESS"})
        cancelled = self.shopper.post(f"{ORDERS}{order['id']}/actions/", {"action": "cancel"}, format="json")
        self.assertEqual((cancelled.data["status"], cancelled.data["payment_status"]), ("CANCELLED", "REFUND_DUE"))
        self.assertEqual(self.balance(variant), (2, 0, 2))
        self.assertEqual(DeviceUnit.objects.filter(variant=variant, status="AVAILABLE").count(), 2)
        timeline = [entry["event"] for entry in self.shopper.get(f"{ORDERS}{order['id']}/timeline/").data["results"]]
        self.assertLess(timeline.index("CANCELLED"), timeline.index("REFUND_DUE"))
        refunded = self.client_for(self.owner).post(f"{ORDERS}{order['id']}/actions/", {
            "action": "refund", "amount": "100.00", "reference": "refund-1", "evidence": "Bank transfer 123",
        }, format="json")
        self.assertEqual((refunded.status_code, refunded.data["payment_status"]), (200, "REFUNDED"), refunded.data)

    def test_status_history_is_append_only_and_hides_staff_names_from_customers(self):
        variant = self.variant(2)
        order = self.shopper.post(ORDERS, self.body(variant, key="history"), format="json").data
        self.client_for(self.manager).post(f"{ORDERS}{order['id']}/actions/", {"action": "advance", "target_status": "PROCESSING"}, format="json")
        mine = self.shopper.get(f"{ORDERS}{order['id']}/history/").data
        processing = next(row for row in mine if row["to_status"] == "PROCESSING" and row["field"] == "status")
        self.assertEqual((processing["from_status"], processing["actor_type"], processing["actor"]), ("CONFIRMED", "STAFF", ""))
        staff_view = self.client_for(self.manager).get(f"{ORDERS}{order['id']}/history/").data
        self.assertEqual(next(row for row in staff_view if row["id"] == processing["id"])["actor"], "manager")
        stranger = self.client_for(User.objects.create(username="stranger", role=User.Role.CUSTOMER))
        for path in ("", "history/", "timeline/"):
            self.assertEqual(stranger.get(f"{ORDERS}{order['id']}/{path}").status_code, 404, path)
        self.assertEqual(stranger.post(f"{ORDERS}{order['id']}/actions/", {"action": "cancel"}, format="json").status_code, 404)
        change = OrderStatusChange.objects.filter(order_id=order["id"]).first()
        with self.assertRaises(Exception):
            change.save()
        with self.assertRaises(Exception):
            OrderStatusChange.objects.filter(order_id=order["id"]).delete()

    def test_order_numbers_are_unique_and_readable(self):
        variant = self.variant(30)
        numbers = {
            checkout(actor=self.customer, data=self.checkout_data(variant, key=f"number-{index}"), channel="ONLINE")[0].number
            for index in range(25)
        }
        self.assertEqual(len(numbers), 25)
        self.assertTrue(all(re.fullmatch(r"SMCS-\d{6}-[0-9A-Z]{6}", number) for number in numbers))
        self.assertFalse(any(set("ILOU") & set(number[12:]) for number in numbers))

    def test_multi_item_checkout_takes_everything_or_nothing(self):
        plenty, scarce = self.variant(5, sku="PLENTY"), self.variant(1, sku="SCARCE")
        body = self.body(plenty, key="all-or-nothing", total="300.00")
        body["items"].append({"variant_id": scarce.pk, "quantity": 2})
        refused = self.shopper.post(ORDERS, body, format="json")
        self.assertEqual(refused.status_code, 409)
        self.assertEqual((self.balance(plenty), self.balance(scarce)), ((5, 0, 5), (1, 0, 1)))
        self.assertFalse(Order.objects.exists())
        self.assertFalse(OrderStatusChange.objects.exists())


class LastUnitRaceTests(CheckoutFixtures, TransactionTestCase):
    def test_two_shoppers_cannot_both_order_the_last_unit(self):
        for serialized in (False, True):
            with self.subTest(serialized=serialized):
                variant = self.variant(1, serialized=serialized, sku=f"LAST-{serialized}")
                shoppers = [User.objects.create(username=f"racer-{serialized}-{index}", role=User.Role.CUSTOMER) for index in range(2)]
                for shopper in shoppers:
                    CartItem.objects.create(cart=Cart.objects.create(user=shopper), variant=variant, quantity=1,
                                            price_seen=variant.price, currency_seen="USD")
                gate = Barrier(2, timeout=10)

                def attempt(user_id):
                    close_old_connections()
                    try:
                        user = User.objects.get(pk=user_id)
                        gate.wait()
                        try:
                            run_with_lock_retry(lambda: checkout(
                                actor=user, data=self.checkout_data(variant, key=f"race-{user_id}"), channel="ONLINE",
                            ))
                        except Conflict:
                            return False
                        return True
                    finally:
                        connections.close_all()

                with ThreadPoolExecutor(max_workers=2) as pool:
                    results = [future.result(timeout=30) for future in [pool.submit(attempt, shopper.pk) for shopper in shoppers]]
                self.assertCountEqual(results, [True, False])
                self.assertEqual(self.balance(variant), (1, 1, 0))
                winner = Order.objects.get(lines__variant=variant)
                # Only the winner's bag line went; the other shopper keeps theirs and sees it is out of stock.
                self.assertEqual(CartItem.objects.filter(variant=variant).exclude(cart__user=winner.customer).count(), 1)
                self.assertFalse(CartItem.objects.filter(variant=variant, cart__user=winner.customer).exists())
