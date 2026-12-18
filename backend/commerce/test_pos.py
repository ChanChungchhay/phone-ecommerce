"""Phase 11: POS, cash register and shared checkout.

Shared stock, orders and payments between the till and the storefront; registers and shifts (D-08);
discount limits (D-07); tender rules (D-14); receipts (D-16 default); pickup at the till; QR at the till.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless

from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient

from operations.models import CashEntry, CashMovement, CashShift, Receipt, Register, StoreProfile
from operations.services import close_shift, open_shift

from .models import AuditEvent, DeviceUnit, ExchangeRate, Order, StockMovement, User, Variant
from .payments import simulate
from .pos import cancel_pos_payment
from .services import Conflict, checkout, order_action
from .test_catalog import CatalogFixtures
from .test_commerce import CommerceFixtures
from .test_inventory import run_in_thread


class POSFixtures(CommerceFixtures):
    def setUp(self):
        super().setUp()
        self.manager = User.objects.create(username="manager", role=User.Role.MANAGER)
        self.till = Register.objects.get_or_create(name="Front counter", defaults={"currency": "USD"})[0]

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def pos_data(self, variant, *, key="pos-1", quantity=1, cash=None, method="CASH", unit_id=None, discount=None,
                 reason=None):
        total = variant.price * quantity - (discount or Decimal("0"))
        payload = {
            "idempotency_key": key, "items": [{"variant_id": variant.pk, "quantity": quantity}],
            "expected_total": total, "payment_method": method, "fulfillment": "IN_STORE",
        }
        if unit_id:
            payload["items"][0]["unit_id"] = unit_id
        if method == "CASH":
            payload["cash_received"] = total if cash is None else cash
        if discount is not None:
            payload["discount"] = discount
        if reason is not None:
            payload["discount_reason"] = reason
        return payload

    def api_sale(self, user, payload):
        body = {key: (str(value) if isinstance(value, Decimal) else value) for key, value in payload.items()}
        body.pop("fulfillment", None)
        return self.client_for(user).post("/api/v1/pos/sales/", body, format="json")


@override_settings(DEBUG=True, ENABLE_MOCK_PAYMENTS=True)
class ShiftTests(POSFixtures, TestCase):
    def test_one_open_shift_per_register_and_per_cashier(self):
        open_shift(self.cashier, self.till, opening_float=Decimal("10.00"))
        with self.assertRaisesMessage(ValidationError, "already has an open shift"):
            open_shift(self.manager, self.till, opening_float=Decimal("0.00"))
        back = Register.objects.create(name="Back counter", currency="USD")
        with self.assertRaisesMessage(ValidationError, "already have an open cash shift"):
            open_shift(self.cashier, back, opening_float=Decimal("0.00"))
        riel = Register.objects.create(name="Riel till", currency="KHR")
        with self.assertRaisesMessage(ValidationError, "counts cash in KHR"):
            open_shift(self.manager, riel, "USD", Decimal("0.00"))
        with self.assertRaisesMessage(ValidationError, "whole riel"):
            open_shift(self.manager, riel, opening_float=Decimal("100.50"))
        Register.objects.filter(pk=back.pk).update(active=False)
        with self.assertRaisesMessage(ValidationError, "switched off"):
            open_shift(self.manager, back, opening_float=Decimal("0.00"))
        self.assertTrue(AuditEvent.objects.filter(action="cash.shift_open", actor=self.cashier).exists())

        listing = self.client_for(self.manager).get("/api/v1/pos/shifts/")
        self.assertEqual(listing.status_code, 200)
        self.assertIn(self.till.pk, listing.data["busy_registers"])
        self.assertEqual({row["name"] for row in listing.data["registers"]}, {"Front counter", "Riel till"})
        opened = self.client_for(self.manager).post("/api/v1/pos/shifts/", {"register_id": riel.pk, "opening_float": "40000"},
                                                     format="json")
        self.assertEqual((opened.status_code, opened.data["currency"]), (201, "KHR"))
        self.assertEqual(self.client_for(self.customer).get("/api/v1/pos/shifts/").status_code, 403)

    def test_cash_movements_change_the_expected_count_once(self):
        open_shift(self.cashier, self.till, opening_float=Decimal("50.00"))
        client = self.client_for(self.cashier)
        url = "/api/v1/pos/cash-movements/"
        paid_in = {"kind": "PAID_IN", "amount": "20.00", "reason": "Change from the bank", "idempotency_key": "move-in-1"}
        first = client.post(url, paid_in, format="json")
        again = client.post(url, paid_in, format="json")
        self.assertEqual((first.status_code, again.status_code, first.data["id"]), (201, 200, again.data["id"]))
        self.assertEqual(client.post(url, {**paid_in, "amount": "25.00"}, format="json").status_code, 400)
        self.assertEqual(client.post(url, {**paid_in, "reason": " ", "idempotency_key": "move-in-2"}, format="json").status_code, 400)
        too_much = client.post(url, {"kind": "PAID_OUT", "amount": "100.00", "reason": "Supplier", "idempotency_key": "move-out-1"},
                               format="json")
        self.assertEqual(too_much.status_code, 400)
        self.assertEqual(client.post(url, {"kind": "PAID_OUT", "amount": "30.00", "reason": "Cleaning supplies",
                                           "idempotency_key": "move-out-2"}, format="json").status_code, 201)
        variant = self.variant(3)
        self.assertEqual(self.api_sale(self.cashier, self.pos_data(variant)).status_code, 201)
        drawer = client.get("/api/v1/pos/shifts/").data["drawer"]
        self.assertEqual((drawer["expected"], drawer["sale_count"], len(drawer["movements"])), ("140.00", 1, 2))
        closed = close_shift(self.cashier, Decimal("140.00"))
        self.assertEqual((closed.expected_count, closed.review_level), (Decimal("140.00"), ""))
        self.assertEqual(CashMovement.objects.count(), 2)
        self.assertTrue(AuditEvent.objects.filter(action="cash.paid_out", actor=self.cashier).exists())
        self.assertEqual(self.client_for(self.customer).post(url, paid_in, format="json").status_code, 403)

    def test_count_differences_go_to_a_manager_or_the_owner(self):
        open_shift(self.cashier, self.till, opening_float=Decimal("50.00"))
        small = close_shift(self.cashier, Decimal("48.00"))
        self.assertEqual(small.review_level, CashShift.Review.MANAGER)
        open_shift(self.cashier, self.till, opening_float=Decimal("50.00"))
        large = close_shift(self.cashier, Decimal("40.00"))
        self.assertEqual(large.review_level, CashShift.Review.OWNER)

        review = "/api/v1/admin/cash-shifts/"
        manager = self.client_for(self.manager)
        listing = manager.get(review)
        self.assertEqual(listing.data["can_review_owner_level"], False)
        self.assertEqual({row["id"]: row["needs_review"] for row in listing.data["results"]}, {small.pk: True, large.pk: True})
        self.assertEqual(manager.post(review, {"shift_id": small.pk, "note": "Counted twice"}, format="json").status_code, 204)
        self.assertEqual(manager.post(review, {"shift_id": large.pk, "note": "Fine"}, format="json").status_code, 403)
        self.assertEqual(self.client_for(self.owner).post(review, {"shift_id": large.pk, "note": "Owner checked the drawer"},
                                                          format="json").status_code, 204)
        self.assertEqual(self.client_for(self.cashier).get(review).status_code, 403)

        riel = Register.objects.create(name="Riel till", currency="KHR")
        open_shift(self.manager, riel, opening_float=Decimal("0"))
        self.assertEqual(close_shift(self.manager, Decimal("1000")).review_level, CashShift.Review.OWNER,
                         "Without an exchange rate the riel limit is unknown, so the owner reviews.")
        ExchangeRate.objects.create(rate=Decimal("4100"), effective_from=timezone.now() - timedelta(minutes=1),
                                    created_by=self.owner)
        open_shift(self.manager, riel, opening_float=Decimal("0"))
        self.assertEqual(close_shift(self.manager, Decimal("10000")).review_level, CashShift.Review.MANAGER)
        open_shift(self.manager, riel, opening_float=Decimal("0"))
        self.assertEqual(close_shift(self.manager, Decimal("30000")).review_level, CashShift.Review.OWNER)

    def test_registers_and_store_details_are_owner_settings(self):
        owner, manager = self.client_for(self.owner), self.client_for(self.manager)
        self.assertEqual(manager.get("/api/v1/admin/registers/").status_code, 403)
        self.assertEqual(manager.put("/api/v1/admin/store-profile/", {"name": "X"}, format="json").status_code, 403)
        created = owner.post("/api/v1/admin/registers/", {"name": "Riel till", "currency": "KHR"}, format="json")
        self.assertEqual(created.status_code, 201)
        self.assertEqual(owner.post("/api/v1/admin/registers/", {"name": "Riel till", "currency": "USD"}, format="json").status_code, 400)
        open_shift(self.cashier, self.till, opening_float=Decimal("0.00"))
        currency = owner.patch(f"/api/v1/admin/registers/{self.till.pk}/", {"currency": "KHR"}, format="json")
        self.assertContains(currency, "keeps its currency", status_code=400)
        switched_off = owner.patch(f"/api/v1/admin/registers/{self.till.pk}/", {"active": False}, format="json")
        self.assertContains(switched_off, "Close the open shift", status_code=400)
        renamed = owner.patch(f"/api/v1/admin/registers/{self.till.pk}/", {"name": "Counter 1"}, format="json")
        self.assertEqual((renamed.status_code, renamed.data["name"], renamed.data["currency"]), (200, "Counter 1", "USD"))
        saved = owner.put("/api/v1/admin/store-profile/", {"name": "Test Phone Shop", "address": "Street 1",
                                                           "phone": "012 345 678", "receipt_note": "Thank you"}, format="json")
        self.assertEqual((saved.status_code, StoreProfile.current().name), (200, "Test Phone Shop"))
        self.assertTrue(AuditEvent.objects.filter(action="store.profile_update").exists())


@override_settings(DEBUG=True, ENABLE_MOCK_PAYMENTS=True)
class SaleTests(POSFixtures, TestCase):
    def setUp(self):
        super().setUp()
        for user in (self.cashier, self.manager, self.owner):
            Register.objects.create(name=f"Till {user.username}", currency="USD")
            open_shift(user, f"Till {user.username}", "USD", Decimal("0.00"))

    def test_discount_limits_follow_d07(self):
        variant = self.variant(10)
        refused = self.api_sale(self.cashier, self.pos_data(variant, key="c", discount=Decimal("5.00"), reason="Regular"))
        self.assertEqual(refused.status_code, 403)
        over = self.api_sale(self.manager, self.pos_data(variant, key="m1", discount=Decimal("11.00"), reason="Bundle"))
        self.assertEqual(over.status_code, 400)
        self.assertEqual(self.api_sale(self.manager, self.pos_data(variant, key="m2", discount=Decimal("5.00"))).status_code, 400,
                         "Every discount needs a reason.")
        within = self.api_sale(self.manager, self.pos_data(variant, key="m3", discount=Decimal("10.00"), reason="Bundle"))
        self.assertEqual((within.status_code, within.data["total"]), (201, "90.00"))
        owner = self.api_sale(self.owner, self.pos_data(variant, key="o1", discount=Decimal("60.00"), reason="Staff phone"))
        self.assertEqual((owner.status_code, owner.data["total"]), (201, "40.00"))
        self.assertEqual(self.api_sale(self.owner, self.pos_data(variant, key="o2", discount=Decimal("101.00"),
                                                                 reason="Too much")).status_code, 400)
        self.assertEqual(AuditEvent.objects.filter(action="order.discount").count(), 2)

    def test_tender_must_cover_the_total_in_the_shift_currency(self):
        variant = self.variant(5)
        short = self.api_sale(self.cashier, self.pos_data(variant, cash=Decimal("99.99")))
        self.assertEqual(short.status_code, 400)
        self.assertEqual((Order.objects.count(), self.balance(variant)), (0, (5, 0, 5)), "A refused sale leaves nothing behind.")
        close_shift(self.cashier, Decimal("0.00"))
        open_shift(self.cashier, Register.objects.create(name="Riel", currency="KHR"), opening_float=Decimal("0"))
        wrong_currency = self.api_sale(self.cashier, self.pos_data(variant, key="usd-on-khr"))
        self.assertEqual(wrong_currency.status_code, 400)
        self.assertEqual(Order.objects.count(), 0)
        paid = self.api_sale(self.manager, self.pos_data(variant, key="change", cash=Decimal("120.00")))
        self.assertEqual(paid.status_code, 201)
        cash = paid.data["payments"][0]
        self.assertEqual((cash["cash_received"], cash["change"]), ("120.00", "20.00"))

    def test_reserved_damaged_or_wrong_devices_are_refused(self):
        phone = self.variant(3, serialized=True, sku="PHONE")
        other = self.variant(1, serialized=True, sku="OTHER")
        reserved, damaged, free = DeviceUnit.objects.filter(variant=phone).order_by("pk")
        checkout(actor=self.customer, data=self.checkout_data(phone, key="online", unit_id=reserved.pk), channel="ONLINE")
        DeviceUnit.objects.filter(pk=damaged.pk).update(status="DAMAGED")
        foreign = DeviceUnit.objects.get(variant=other)
        for index, unit in enumerate((reserved, damaged, foreign)):
            refused = self.api_sale(self.cashier, self.pos_data(phone, key=f"bad-{index}", unit_id=unit.pk))
            self.assertEqual(refused.status_code, 409, unit.serial_number)
        sold = self.api_sale(self.cashier, self.pos_data(phone, key="good", unit_id=free.pk))
        self.assertEqual(sold.status_code, 201)
        free.refresh_from_db()
        self.assertEqual(free.status, "SOLD")

    def test_a_resent_sale_completes_once(self):
        variant = self.variant(4)
        payload = self.pos_data(variant, key="double-click")
        first, second = self.api_sale(self.cashier, payload), self.api_sale(self.cashier, payload)
        self.assertEqual((first.status_code, second.status_code, first.data["id"]), (201, 200, second.data["id"]))
        self.assertEqual(self.api_sale(self.cashier, {**payload, "cash_received": Decimal("150.00")}).status_code, 409)
        self.assertEqual(CashEntry.objects.count(), 1)
        self.assertEqual(StockMovement.objects.filter(kind="SALE").count(), 1)
        self.assertEqual(Receipt.objects.count(), 1)
        self.assertEqual(self.balance(variant), (3, 0, 3))

    def test_the_till_and_the_shop_share_the_last_unit(self):
        variant = self.variant(1)
        self.assertEqual(self.api_sale(self.cashier, self.pos_data(variant, key="till")).status_code, 201)
        with self.assertRaises(Conflict):
            checkout(actor=self.customer, data=self.checkout_data(variant, key="shop"), channel="ONLINE")
        shop = APIClient().get(f"/api/v1/catalog/products/{self.product.slug}/")
        self.assertEqual(next(row["available"] for row in shop.data["variants"] if row["id"] == variant.pk), 0,
                         "The storefront shows the sale as soon as it refetches.")

        second = self.variant(1, sku="SECOND")
        checkout(actor=self.customer, data=self.checkout_data(second, key="shop-first"), channel="ONLINE")
        self.assertEqual(self.api_sale(self.cashier, self.pos_data(second, key="till-second")).status_code, 409)
        self.assertEqual(self.balance(second), (1, 1, 0))

    def test_qr_at_the_till_reserves_then_hands_over_once(self):
        variant = self.variant(2)
        sale = self.api_sale(self.cashier, self.pos_data(variant, key="qr", method="KHQR_MOCK"))
        self.assertEqual((sale.status_code, sale.data["status"], sale.data["receipt_number"]), (201, "PENDING", ""))
        self.assertEqual(self.balance(variant), (2, 1, 1), "Reserved before the shopper pays.")
        order_id = sale.data["id"]
        open_list = self.client_for(self.cashier).get("/api/v1/pos/sales/open/")
        self.assertEqual([row["id"] for row in open_list.data["results"]], [order_id])
        simulate(order_id, self.owner, {"outcome": "SUCCESS"})
        order = Order.objects.get(pk=order_id)
        self.assertEqual((order.status, order.payment_status), ("CONFIRMED", "PAID"))
        self.assertTrue(Receipt.objects.filter(order=order).exists())
        self.assertEqual(self.balance(variant), (2, 1, 1), "Verified payment keeps the reservation until handover.")
        for _ in range(2):
            order_action(order_id=order_id, actor=self.cashier, action="fulfill", data={})
        self.assertEqual(self.balance(variant), (1, 0, 1))
        self.assertEqual(StockMovement.objects.filter(kind="SALE").count(), 1)
        self.assertEqual(self.client_for(self.cashier).get("/api/v1/pos/sales/open/").data["results"], [])

    def test_cancelling_a_qr_sale_releases_only_verified_unpaid_stock(self):
        variant = self.variant(3)
        unpaid = self.api_sale(self.cashier, self.pos_data(variant, key="walked-away", method="KHQR_MOCK")).data["id"]
        cancelled = self.client_for(self.cashier).post(f"/api/v1/orders/{unpaid}/payments/cancel/")
        self.assertEqual((cancelled.status_code, cancelled.data["status"]), (200, "CANCELLED"))
        self.assertEqual(cancelled.data["payments"][0]["status"], "EXPIRED")
        self.assertEqual(self.balance(variant), (3, 0, 3))

        paid = self.api_sale(self.cashier, self.pos_data(variant, key="paid-first", method="KHQR_MOCK")).data["id"]
        simulate(paid, self.owner, {"outcome": "SUCCESS"})
        with self.assertRaisesMessage(Conflict, "Hand the items over"):
            cancel_pos_payment(paid, self.cashier)

        slow = self.api_sale(self.cashier, self.pos_data(variant, key="timeout", method="KHQR_MOCK")).data["id"]
        simulate(slow, self.owner, {"outcome": "TIMEOUT"})
        with self.assertRaises(Conflict):
            cancel_pos_payment(slow, self.cashier)
        self.assertEqual(Order.objects.get(pk=slow).status, "PENDING")
        self.assertEqual(self.balance(variant), (3, 2, 1), "An uncertain payment keeps its reservation.")

        other = User.objects.create(username="other-cashier", role=User.Role.CASHIER)
        self.assertEqual(self.client_for(other).post(f"/api/v1/orders/{slow}/payments/cancel/").status_code, 404)

    def test_pickup_at_the_till_completes_the_original_order_once(self):
        variant = self.variant(2)
        order, _ = checkout(actor=self.customer, data=self.checkout_data(variant, key="pickup"), channel="ONLINE")
        for target in ("PROCESSING", "READY_FOR_PICKUP"):
            order_action(order_id=order.pk, actor=self.owner, action="advance", data={"target_status": target})
        url = "/api/v1/pos/pickup/"
        cashier = self.client_for(self.cashier)
        self.assertEqual(cashier.post(url, {"pickup_code": "WRONG123"}, format="json").status_code, 404)
        self.assertEqual(self.client_for(self.customer).post(url, {"pickup_code": order.pickup_code}, format="json").status_code, 403)
        found = cashier.post(url, {"pickup_code": order.pickup_code.lower()}, format="json")
        self.assertEqual((found.status_code, found.data["id"], found.data["amount_due"]), (200, order.pk, "100.00"))
        self.assertTrue(AuditEvent.objects.filter(action="order.pickup_lookup", target=order.number).exists())

        actions = f"/api/v1/orders/{order.pk}/actions/"
        early = cashier.post(actions, {"action": "fulfill", "pickup_code": order.pickup_code}, format="json")
        self.assertEqual(early.status_code, 409, "No handover before payment.")
        collected = cashier.post(actions, {"action": "collect", "pickup_code": order.pickup_code, "cash_received": "100.00"},
                                 format="json")
        self.assertEqual((collected.status_code, collected.data["payment_status"], collected.data["amount_due"]), (200, "PAID", "0.00"))
        for _ in range(2):
            done = cashier.post(actions, {"action": "fulfill", "pickup_code": order.pickup_code}, format="json")
            self.assertEqual((done.status_code, done.data["status"]), (200, "COMPLETED"))
        self.assertEqual(Order.objects.filter(channel="POS").count(), 0, "Pickup never creates a second sale.")
        self.assertEqual(StockMovement.objects.filter(kind="SALE").count(), 1)
        self.assertEqual(CashEntry.objects.filter(order=order).count(), 1)
        self.assertTrue(Receipt.objects.filter(order=order).exists())


@override_settings(DEBUG=True, ENABLE_MOCK_PAYMENTS=True)
class ReceiptAndLookupTests(POSFixtures, TestCase):
    def setUp(self):
        super().setUp()
        open_shift(self.cashier, self.till, opening_float=Decimal("0.00"))

    def test_receipts_are_sequential_read_only_and_mask_devices(self):
        phone = self.variant(2, serialized=True, sku="PHONE")
        unit = DeviceUnit.objects.filter(variant=phone).first()
        DeviceUnit.objects.filter(pk=unit.pk).update(serial_number="356789012345678")
        StoreProfile.objects.create(pk=1, name="Test Phone Shop", address="Street 1", phone="012 345 678")
        first = self.api_sale(self.cashier, self.pos_data(phone, key="r1", unit_id=unit.pk)).data
        second = self.api_sale(self.cashier, self.pos_data(phone, key="r2")).data
        n1, n2 = (int(row["receipt_number"].removeprefix("R-")) for row in (first, second))
        self.assertEqual(n2, n1 + 1)

        client = self.client_for(self.cashier)
        url = f"/api/v1/orders/{first['id']}/receipt/"
        stamp = Order.objects.get(pk=first["id"]).updated_at
        events = AuditEvent.objects.count()
        copies = [client.get(url) for _ in range(2)]
        self.assertEqual(copies[0].data, copies[1].data)
        self.assertEqual((Order.objects.get(pk=first["id"]).updated_at, AuditEvent.objects.count()), (stamp, events),
                         "Reprinting changes nothing.")
        receipt = copies[0].data
        self.assertEqual((receipt["channel"], receipt["store"]["name"]), ("POS", "Test Phone Shop"))
        self.assertEqual(receipt["lines"][0]["devices"], ["•••• 5678"])
        self.assertNotIn("356789012345678", copies[0].content.decode())
        self.assertEqual(receipt["lines"][0]["warranty_months"], 12)
        self.assertEqual(receipt["payments"][0]["method"], "CASH")
        StoreProfile.objects.filter(pk=1).update(name="Moved Phone Shop", address="Street 9")
        self.assertEqual(client.get(url).data["store"], receipt["store"], "A reprint keeps the details it was issued with.")

        pending = self.api_sale(self.cashier, self.pos_data(self.variant(1, sku="QR"), key="r3", method="KHQR_MOCK")).data
        self.assertEqual(client.get(f"/api/v1/orders/{pending['id']}/receipt/").status_code, 409)
        self.assertEqual(self.client_for(self.customer).get(url).status_code, 404)

    def test_scanner_lookup_finds_sku_barcode_and_devices(self):
        accessory = self.variant(2, sku="CASE-1")
        accessory.barcode = "8801234567890"
        accessory.save(update_fields=["barcode"])
        phone = self.variant(2, serialized=True, sku="PHONE")
        damaged = DeviceUnit.objects.filter(variant=phone).last()
        DeviceUnit.objects.filter(pk=damaged.pk).update(status="DAMAGED")
        client, url = self.client_for(self.cashier), "/api/v1/pos/lookup/"
        by_barcode = client.post(url, {"code": "8801234567890"}, format="json")
        self.assertEqual((by_barcode.status_code, by_barcode.data["variant_id"], by_barcode.data["sellable"]),
                         (200, accessory.pk, True))
        self.assertEqual(client.post(url, {"code": "case-1"}, format="json").data["variant_id"], accessory.pk)
        device = client.post(url, {"code": damaged.serial_number}, format="json")
        self.assertEqual((device.data["unit"]["id"], device.data["sellable"]), (damaged.pk, False))
        self.assertIn("damaged", device.data["reason"])
        self.assertEqual(client.post(url, {"code": "NOPE"}, format="json").status_code, 404)
        self.assertEqual(self.client_for(self.customer).post(url, {"code": "CASE-1"}, format="json").status_code, 403)
        empty = self.variant(0, sku="EMPTY")
        self.assertEqual(client.post(url, {"code": "EMPTY"}, format="json").data["reason"], "Out of stock.")
        self.assertEqual(empty.pk, client.post(url, {"code": "EMPTY"}, format="json").data["variant_id"])

    def test_cashier_and_customer_privileges(self):
        cashier, customer = self.client_for(self.cashier), self.client_for(self.customer)
        self.assertEqual(cashier.get("/api/v1/admin/cash-shifts/").status_code, 403)
        self.assertEqual(cashier.get("/api/v1/admin/registers/").status_code, 403)
        self.assertEqual(cashier.get("/api/v1/admin/store-profile/").status_code, 403)
        self.assertEqual(customer.post("/api/v1/pos/sales/", {}, format="json").status_code, 403)
        self.assertEqual(customer.get("/api/v1/pos/sales/open/").status_code, 403)
        self.assertEqual(customer.post("/api/v1/pos/shifts/", {"register_id": self.till.pk, "opening_float": "0"},
                                       format="json").status_code, 403)
        self.assertEqual(customer.post("/api/v1/pos/lookup/", {"code": "X"}, format="json").status_code, 403)


class BarcodeTests(CatalogFixtures, TestCase):
    """Phase 11: a variant may carry one printed barcode; scanners look it up, so it must be unique."""

    def test_barcodes_are_normalized_unique_and_safe(self):
        payload = self.payload
        created = self.client.post("/api/v1/admin/products/", payload("Phone A", sku="ACM-A", barcode=" 8801234567890 "), format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(Variant.objects.get(sku="ACM-A").barcode, "8801234567890")
        duplicate = self.client.post("/api/v1/admin/products/", payload("Phone B", sku="ACM-B", barcode="8801234567890"), format="json")
        self.assertContains(duplicate, "already in use", status_code=400)
        unsafe = self.client.post("/api/v1/admin/products/", payload("Phone C", sku="ACM-C", barcode="88<script>"), format="json")
        self.assertEqual(unsafe.status_code, 400)
        blank = self.client.post("/api/v1/admin/products/", payload("Phone D", sku="ACM-D", barcode=""), format="json")
        self.assertEqual(blank.status_code, 201, blank.data)
        self.assertIsNone(Variant.objects.get(sku="ACM-D").barcode, "A blank barcode is stored as none, so many variants may have none.")


def race(*actions, timeout=30):
    gate = Barrier(len(actions), timeout=15)

    def wrapped(action):
        def run():
            gate.wait()
            try:
                return ("ok", action())
            except (Conflict, ValidationError, PermissionDenied) as error:
                return ("refused", error)
        return run_in_thread(run)

    with ThreadPoolExecutor(max_workers=len(actions)) as pool:
        return [future.result(timeout=timeout) for future in [pool.submit(wrapped, action) for action in actions]]


@skipUnless(connection.vendor == "mysql", "Requires MySQL row-level locking and independent connections.")
@override_settings(DEBUG=True, ENABLE_MOCK_PAYMENTS=True)
class POSConcurrencyTests(POSFixtures, TransactionTestCase):
    def test_the_till_and_the_shop_cannot_both_take_the_last_unit(self):
        variant = self.variant(1)
        open_shift(self.cashier, self.till, opening_float=Decimal("0.00"))
        outcomes = race(
            lambda: checkout(actor=self.cashier, data=self.pos_data(variant, key="race-till"), channel="POS"),
            lambda: checkout(actor=self.customer, data=self.checkout_data(variant, key="race-shop"), channel="ONLINE"),
        )
        self.assertEqual(sorted(kind for kind, _ in outcomes), ["ok", "refused"])
        self.assertIn(self.balance(variant), [(0, 0, 0), (1, 1, 0)])
        self.assertEqual(Order.objects.count(), 1)

    def test_a_sale_sent_three_times_at_once_completes_once(self):
        variant = self.variant(5)
        open_shift(self.cashier, self.till, opening_float=Decimal("0.00"))
        payload = self.pos_data(variant, key="race-same")
        outcomes = race(*[lambda: checkout(actor=self.cashier, data=dict(payload), channel="POS") for _ in range(3)])
        self.assertEqual([kind for kind, _ in outcomes], ["ok"] * 3)
        self.assertEqual(len({order.pk for _, (order, _) in outcomes}), 1)
        self.assertEqual((CashEntry.objects.count(), Receipt.objects.count()), (1, 1))
        self.assertEqual(self.balance(variant), (4, 0, 4))

    def test_two_cashiers_cannot_open_the_same_register(self):
        outcomes = race(
            lambda: open_shift(self.cashier, self.till, opening_float=Decimal("0.00")),
            lambda: open_shift(self.manager, self.till, opening_float=Decimal("0.00")),
        )
        self.assertEqual(sorted(kind for kind, _ in outcomes), ["ok", "refused"])
        self.assertEqual(CashShift.objects.filter(till=self.till, closed_at__isnull=True).count(), 1)
