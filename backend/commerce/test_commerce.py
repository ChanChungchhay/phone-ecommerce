from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.db import OperationalError, close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient

from operations.models import CashEntry
from operations.services import open_shift

from .models import (
    Brand, Category, DeliveryZone, DeviceUnit, Inventory, Location, Order, PaymentEvent, Product,
    StockMovement, User, Variant, WarrantyRecord,
)
from .payments import digest
from .services import (
    Conflict, checkout, expire_due_orders, expired_holds_awaiting_payment, order_action, record_mock_payment,
    resolve_mock_payment, retry_mock_payment,
)


class CommerceFixtures:
    def setUp(self):
        self.owner = User.objects.create(username="owner", role=User.Role.OWNER)
        self.cashier = User.objects.create(username="cashier", role=User.Role.CASHIER)
        self.customer = User.objects.create(username="customer", role=User.Role.CUSTOMER)
        self.location = Location.objects.create(code="MAIN", name="Store")
        brand = Brand.objects.create(name="Test Brand", slug="test-brand")
        category = Category.objects.create(name="Test Category", slug="test-category")
        self.product = Product.objects.create(
            title="Test Product", slug="test-product", brand=brand, category=category, published=True,
        )

    def variant(self, quantity, *, serialized=False, sku="TEST"):
        variant = Variant.objects.create(
            # Each fixture variant is its own configuration (variant attributes are unique per product).
            product=self.product, sku=sku, name="Test", color=sku, track_serial=serialized,
            price=Decimal("100.00"), cost=Decimal("70.00"), warranty_months=12,
            warranty_terms="Limited test warranty",
        )
        Inventory.objects.create(variant=variant, location=self.location, on_hand=quantity)
        if serialized:
            for index in range(quantity):
                DeviceUnit.objects.create(variant=variant, location=self.location, serial_number=f"{sku}-{index}")
        return variant

    def balance(self, variant):
        row = Inventory.objects.get(variant=variant, location=self.location)
        return row.on_hand, row.reserved, row.available

    def checkout_data(self, variant, *, key="request", quantity=1, method="PICKUP", unit_id=None):
        payload = {
            "idempotency_key": key,
            "items": [{"variant_id": variant.pk, "quantity": quantity}],
            "expected_total": Decimal("100.00") * quantity,
            "payment_method": method,
            "fulfillment": "PICKUP",
            "name": "Test Customer",
            "phone": "012345678",
        }
        if unit_id:
            payload["items"][0]["unit_id"] = unit_id
        if method == "CASH":
            payload.update(fulfillment="IN_STORE", cash_received=Decimal("100.00") * quantity)
        return payload

    def delivery_zone(self, code="phnom-penh"):
        # The migration seeds the demo zones; flush-based tests remove them, so recreate when needed.
        defaults = {"name": code.replace("-", " ").title(), "fee_usd": Decimal("1.50"), "fee_khr": 6000, "cod_allowed": code == "phnom-penh"}
        return DeliveryZone.objects.get_or_create(code=code, defaults=defaults)[0]

    def deliver(self, payload, code="phnom-penh", address="Street 1", zone=None):
        """Turn a pickup payload into a delivery to a zone, adding the zone's fee to the confirmed total."""
        zone = zone or self.delivery_zone(code)
        payload.update(fulfillment="DELIVERY", address=address, zone=zone.pk, expected_total=payload["expected_total"] + zone.fee_usd)
        return payload

    def action(self, order, action, **data):
        return order_action(order_id=order.pk, actor=self.owner, action=action, data=data)


@override_settings(DEBUG=True, ENABLE_MOCK_PAYMENTS=True)
class CommerceTests(CommerceFixtures, TestCase):
    def test_payment_capabilities_expose_only_the_configured_mock_gateway(self):
        client = APIClient()
        url = "/api/v1/capabilities/"
        enabled = client.get(url)
        # Phase 08: the hold lengths (D-21, D-22) travel with the capabilities so the shop can state them.
        # Phase 10: khqr_method names the KHQR choice (simulator here; ABA PayWay when configured).
        self.assertEqual(enabled.data, {"mock_khqr_enabled": True, "khqr_method": "KHQR_MOCK", "khqr_sandbox": False,
                                        "khqr_hold_minutes": 15, "pickup_hold_hours": 48})
        self.assertEqual(enabled.headers["Cache-Control"], "no-store")
        with override_settings(ENABLE_MOCK_PAYMENTS=False):
            self.assertEqual(client.get(url).data["mock_khqr_enabled"], False)
            self.assertEqual(client.get(url).data["khqr_method"], None)

    def test_reservation_idempotency_serialized_fulfillment_and_refund(self):
        variant = self.variant(10, serialized=True)
        device = DeviceUnit.objects.filter(variant=variant).first()
        data = self.checkout_data(variant, quantity=1, unit_id=device.pk)
        order, created = checkout(actor=self.customer, data=data, channel="ONLINE")
        self.assertTrue(created)
        duplicate, created = checkout(actor=self.customer, data=data, channel="ONLINE")
        self.assertFalse(created)
        self.assertEqual(order.pk, duplicate.pk)
        self.assertEqual(self.balance(variant), (10, 1, 9))

        open_shift(self.cashier, "REGISTER-1", "USD", Decimal("50.00"))
        cash_data = self.checkout_data(variant, key="pos", quantity=9, method="CASH")
        sale, created = checkout(actor=self.cashier, data=cash_data, channel="POS")
        self.assertEqual(sale.status, "COMPLETED")
        duplicate, created = checkout(actor=self.cashier, data=cash_data, channel="POS")
        self.assertFalse(created)
        self.assertEqual(duplicate.pk, sale.pk)
        self.assertEqual(CashEntry.objects.count(), 1)
        self.assertEqual(self.balance(variant), (1, 1, 0))
        self.assertEqual(DeviceUnit.objects.get(pk=device.pk).status, "RESERVED")
        with self.assertRaises(Conflict):
            checkout(actor=self.cashier, data={**cash_data, "idempotency_key": "another"}, channel="POS")

        open_shift(self.owner, "REGISTER-2", "USD", Decimal("50.00"))
        self.action(order, "advance", target_status="PROCESSING")
        self.action(order, "advance", target_status="PROCESSING")
        self.action(order, "advance", target_status="READY_FOR_PICKUP")
        with self.assertRaises(ValidationError):
            self.action(order, "collect", pickup_code="WRONG", cash_received=Decimal("100.00"))
        self.action(order, "collect", pickup_code=order.pickup_code, cash_received=Decimal("100.00"))
        self.action(order, "collect", pickup_code=order.pickup_code, cash_received=Decimal("100.00"))
        self.action(order, "fulfill", pickup_code=order.pickup_code)
        self.action(order, "fulfill", pickup_code=order.pickup_code)
        self.assertEqual(self.balance(variant), (0, 0, 0))
        self.assertEqual(CashEntry.objects.count(), 2)
        self.assertTrue(WarrantyRecord.objects.filter(unit=device, terms="Limited test warranty").exists())

        return_data = {
            "line_id": order.lines.get().pk, "quantity": 1, "unit_id": device.pk,
            "disposition": "RESTOCK", "reference": "return-1", "reason": "Inspected and approved",
        }
        self.action(order, "return", **return_data)
        self.action(order, "return", **return_data)
        self.assertEqual(self.balance(variant), (1, 0, 1))
        self.assertEqual(order.returns.count(), 1)
        refund_data = {"amount": Decimal("100.00"), "reference": "refund-1", "return_id": order.returns.get().pk}
        self.action(order, "refund", **refund_data)
        self.action(order, "refund", **refund_data)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "REFUNDED")
        self.assertEqual(order.refunds.count(), 1)
        self.assertEqual(CashEntry.objects.filter(kind="REFUND").count(), 1)

    def test_failed_pos_rolls_back_order_and_inventory(self):
        variant = self.variant(1)
        data = self.checkout_data(variant, method="CASH")
        with self.assertRaises(ValidationError):
            checkout(actor=self.cashier, data=data, channel="POS")
        self.assertEqual(Order.objects.count(), 0)
        self.assertEqual(StockMovement.objects.count(), 0)
        self.assertEqual(self.balance(variant), (1, 0, 1))

    def test_pos_discount_permission_and_refund_amounts(self):
        variant = self.variant(2)
        data = self.checkout_data(variant, quantity=2, method="CASH")
        data.update(discount=Decimal("3.33"), discount_reason="Approved sale", expected_total=Decimal("196.67"))
        with self.assertRaises(PermissionDenied):
            checkout(actor=self.cashier, data=data, channel="POS")
        open_shift(self.owner, "REGISTER-1", "USD", Decimal("0.00"))
        order, _ = checkout(actor=self.owner, data=data, channel="POS")
        line = order.lines.get()
        self.assertEqual((line.discount, order.discount, order.total), (Decimal("3.33"), Decimal("3.33"), Decimal("196.67")))
        for index, eligible in enumerate((Decimal("98.34"), Decimal("98.33"))):
            self.action(
                order, "return", line_id=line.pk, quantity=1, disposition="RESTOCK",
                reason="Inspected", reference=f"return-{index}",
            )
            returned = order.returns.get(reference=f"return-{index}")
            with self.assertRaises(Conflict):
                self.action(order, "refund", amount=eligible + Decimal("0.01"), reference=f"refund-{index}", return_id=returned.pk)
            self.action(order, "refund", amount=eligible, reference=f"refund-{index}", return_id=returned.pk)
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "REFUNDED")

    def test_payment_verification_retry_and_duplicate_events(self):
        variant = self.variant(1)
        order, _ = checkout(actor=self.customer, data=self.checkout_data(variant, method="KHQR_MOCK"), channel="ONLINE")
        event = {"outcome": "MISMATCH_AMOUNT", "event_reference": "mismatch"}
        self.assertEqual(record_mock_payment(order_id=order.pk, actor=self.owner, data=event).payment_status, "PENDING")
        self.assertEqual(order.payment_attempts.get().status, "REVIEW")
        with self.assertRaises(Conflict):
            self.action(order, "cancel")
        attempt = order.payment_attempts.get()
        record_mock_payment(order_id=order.pk, actor=self.owner, data={"outcome": "FAILED"})
        retry_mock_payment(order_id=order.pk, actor=self.customer)
        self.assertEqual(order.payment_attempts.count(), 2)
        success = {"outcome": "SUCCESS", "event_reference": "success"}
        self.assertEqual(record_mock_payment(order_id=order.pk, actor=self.owner, data=success).payment_status, "PAID")
        record_mock_payment(order_id=order.pk, actor=self.owner, data=success)
        record_mock_payment(order_id=order.pk, actor=self.owner, data={"outcome": "EXPIRED"})
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "PAID")
        self.assertEqual(PaymentEvent.objects.filter(kind="SUCCESS").count(), 1)
        self.assertEqual(PaymentEvent.objects.filter(attempt=attempt).count(), 2)
        self.assertEqual(self.balance(variant), (1, 1, 0))

    def test_expiry_releases_unpaid_stock_and_preserves_ambiguous_payment(self):
        variant = self.variant(2)
        data = self.checkout_data(variant)
        unpaid, _ = checkout(actor=self.customer, data=data, channel="ONLINE")
        staged, _ = checkout(
            actor=self.customer, data=self.checkout_data(variant, key="mock", method="KHQR_MOCK"), channel="ONLINE",
        )
        Order.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        record_mock_payment(order_id=staged.pk, actor=self.owner, data={"outcome": "TIMEOUT"})
        self.assertEqual(expire_due_orders(), 1)
        self.assertEqual(expire_due_orders(), 0)
        self.assertEqual(expired_holds_awaiting_payment(), 1)
        unpaid.refresh_from_db()
        self.assertEqual((unpaid.status, unpaid.payment_status), ("CANCELLED", "EXPIRED"))
        self.assertEqual(self.balance(variant), (2, 1, 1))
        record_mock_payment(order_id=staged.pk, actor=self.owner, data={"outcome": "SUCCESS"})
        staged.refresh_from_db()
        self.assertEqual(staged.payment_status, "PENDING")
        self.assertTrue(PaymentEvent.objects.filter(attempt__order=staged, kind="LATE").exists())
        self.assertEqual(self.balance(variant), (2, 1, 1))
        record_mock_payment(order_id=staged.pk, actor=self.owner, data={"outcome": "EXPIRED"})
        self.assertEqual(expire_due_orders(), 0)
        attempt = staged.payment_attempts.get()
        review = {"attempt_id": attempt.pk, "reference": "resolution-123", "evidence": "mock refund receipt"}
        with self.assertRaises(Conflict):
            resolve_mock_payment(order_id=staged.pk, actor=self.owner, data={**review, "resolution": "UNPAID"})
        for _ in range(2):
            resolve_mock_payment(order_id=staged.pk, actor=self.owner, data={**review, "resolution": "REFUNDED"})
        staged.refresh_from_db()
        self.assertEqual((staged.status, staged.payment_status), ("CANCELLED", "REFUNDED"))
        self.assertEqual(staged.refunds.count(), 1)
        self.assertEqual(self.balance(variant), (2, 0, 2))
        self.assertEqual(expired_holds_awaiting_payment(), 0)

    def test_expiry_command_can_retry_after_an_interrupted_stock_release(self):
        variant = self.variant(1, serialized=True)
        order, _ = checkout(actor=self.customer, data=self.checkout_data(variant), channel="ONLINE")
        Order.objects.filter(pk=order.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        with patch("commerce.services._audit", side_effect=OperationalError("test database unavailable")):
            with self.assertRaisesMessage(CommandError, "Retry after recovery"):
                call_command("expire_smcs_orders", stdout=StringIO())
        order.refresh_from_db()
        self.assertEqual(order.status, "CONFIRMED")
        self.assertEqual(self.balance(variant), (1, 1, 0))
        self.assertEqual(variant.units.get().status, "RESERVED")
        for _ in range(2):
            call_command("expire_smcs_orders", stdout=StringIO())
        order.refresh_from_db()
        self.assertEqual((order.status, order.payment_status), ("CANCELLED", "EXPIRED"))
        self.assertEqual(self.balance(variant), (1, 0, 1))
        self.assertEqual(variant.units.get().status, "AVAILABLE")
        self.assertEqual(StockMovement.objects.filter(reference=order.number, kind="RELEASE").count(), 1)

    def test_order_objects_and_payment_visibility_are_scoped(self):
        variant = self.variant(2)
        other = User.objects.create(username="other", role=User.Role.CUSTOMER)
        data = self.checkout_data(variant, method="KHQR_MOCK")
        order, _ = checkout(actor=self.customer, data=data, channel="ONLINE")
        client = APIClient()
        client.force_authenticate(user=other)
        base = "/api/v1/"
        self.assertEqual(client.get(f"{base}orders/{order.pk}/").status_code, 404)
        denied = client.post(f"{base}payments/mock/confirm/", {"order_id": order.pk, "outcome": "SUCCESS"}, format="json")
        self.assertEqual(denied.status_code, 404)
        client.force_authenticate(user=self.customer)
        detail = client.get(f"{base}orders/{order.pk}/")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.data["pickup_code"], order.pickup_code)
        self.assertEqual(detail.data["payment_status"], "PENDING")
        client.force_authenticate(user=self.cashier)
        visible = client.get(f"{base}orders/{order.pk}/")
        self.assertEqual(visible.status_code, 200)
        self.assertEqual(visible.data["pickup_code"], "")

    def test_checkout_api_reconfirms_price_and_keeps_receipt_reprints_read_only(self):
        variant = self.variant(1)
        client = APIClient()
        client.force_authenticate(user=self.customer)
        body = {
            "items": [{"variant_id": variant.pk, "quantity": 1}], "name": "Test Customer",
            "idempotency_key": "online-verified", "phone": "០១២ ៣៤៥ ៦៧៨",
            "payment_method": "KHQR_MOCK", "fulfillment": "PICKUP", "expected_total": "98.00",
        }
        endpoint = "/api/v1/orders/"
        changed = client.post(endpoint, body, format="json")
        self.assertEqual((changed.status_code, changed.data["total"]), (409, "100.00"))
        self.assertEqual(Order.objects.count(), 0)
        body["expected_total"] = "100.00"
        submitted = client.post(endpoint, body, format="json")
        self.assertEqual(submitted.status_code, 201)
        self.assertEqual(client.post(endpoint, body, format="json").status_code, 200)
        order_id = submitted.data["id"]
        receipt_url = f"{endpoint}{order_id}/receipt/"
        self.assertEqual(client.get(receipt_url).status_code, 409)
        denied = client.post(
            "/api/v1/payments/mock/confirm/", {"order_id": order_id, "outcome": "SUCCESS"}, format="json",
        )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(client.get(receipt_url).status_code, 409)
        client.force_authenticate(user=self.owner)
        payment = client.post(
            "/api/v1/payments/mock/confirm/", {"order_id": order_id, "outcome": "SUCCESS"}, format="json",
        )
        self.assertEqual((payment.status_code, payment.data["payment_status"]), (200, "PAID"))
        client.force_authenticate(user=self.customer)
        reprints = [client.get(receipt_url) for _ in range(2)]
        self.assertEqual([reprint.status_code for reprint in reprints], [200, 200])
        self.assertEqual(reprints[0].data, reprints[1].data, "A reprint reads the same receipt.")
        self.assertRegex(reprints[0].data["number"], r"^R-\d{6}$")
        self.assertEqual(reprints[0].data["order_number"], submitted.data["number"])
        self.assertEqual(client.get(f"{endpoint}{order_id}/").data["receipt_number"], reprints[0].data["number"])
        self.assertEqual(StockMovement.objects.count(), 1)
        self.assertEqual(PaymentEvent.objects.count(), 1)

    def test_cod_collection_and_nonserialized_quarantine_are_independent(self):
        variant = self.variant(2)
        data = self.checkout_data(variant, method="COD")
        self.deliver(data)
        order, _ = checkout(actor=self.customer, data=data, channel="ONLINE")
        self.action(order, "advance", target_status="PROCESSING")
        self.action(order, "advance", target_status="SHIPPED")
        with self.assertRaises(Conflict):
            self.action(order, "fulfill")
        with self.assertRaises(ValidationError):
            self.action(order, "collect")
        self.action(order, "collect", evidence="courier collection ABC")
        self.action(order, "fulfill")
        event = order.payment_attempts.get().events.get()
        self.assertEqual(event.payload, {"evidence_hash": digest("courier collection ABC")})
        self.assertEqual(self.balance(variant), (1, 0, 1))
        self.action(
            order, "return", line_id=order.lines.get().pk, quantity=1, disposition="QUARANTINE",
            reason="Damaged in use", reference="quarantine-1",
        )
        self.assertEqual(self.balance(variant), (1, 0, 1))
        self.assertEqual(Inventory.objects.get(variant=variant).quarantined, 1)
        self.assertTrue(StockMovement.objects.filter(kind="RETURN_QUARANTINE").exists())

    def test_paid_refused_shipment_can_be_returned_and_refunded(self):
        variant = self.variant(2, serialized=True)
        data = self.checkout_data(variant, quantity=2, method="KHQR_MOCK")
        # A zone without a fee, so refunding both returned devices refunds the whole payment.
        self.deliver(data, zone=DeliveryZone.objects.create(code="no-fee", name="No fee", fee_usd=0, fee_khr=0))
        order, _ = checkout(actor=self.customer, data=data, channel="ONLINE")
        record_mock_payment(order_id=order.pk, actor=self.owner, data={"outcome": "SUCCESS"})
        self.action(order, "advance", target_status="PROCESSING")
        self.action(order, "advance", target_status="SHIPPED")
        line = order.lines.get()
        returned_units = list(line.reserved_units.order_by("pk"))
        for index, disposition in enumerate(("RESTOCK", "QUARANTINE")):
            self.action(
                order, "return", line_id=line.pk, quantity=1, unit_id=returned_units[index].pk,
                reason="Parcel refused and returned", disposition=disposition, reference=f"shipment-return-{index}",
            )
            with self.assertRaises(Conflict):
                self.action(order, "fulfill")
        order.refresh_from_db()
        self.assertEqual((order.status, order.fulfillment_status), ("RETURNED", "RETURNED"))
        self.assertEqual(self.balance(variant), (1, 0, 1))
        self.assertCountEqual(variant.units.values_list("status", flat=True), ["AVAILABLE", "QUARANTINED"])
        for returned in order.returns.all():
            self.action(
                order, "refund", amount=Decimal("100.00"), return_id=returned.pk,
                reference=f"provider-refund-{returned.pk}", evidence="Simulated gateway refund receipt",
            )
        order.refresh_from_db()
        self.assertEqual(order.payment_status, "REFUNDED")


@skipUnless(connection.vendor == "mysql", "Requires MySQL row-level locking.")
class CommerceInventoryRaceTests(CommerceFixtures, TransactionTestCase):
    def test_online_and_pos_cannot_both_sell_the_last_unit(self):
        open_shift(self.cashier, "REGISTER-1", "USD", Decimal("0.00"))
        for serialized in (False, True):
            with self.subTest(serialized=serialized):
                variant = self.variant(1, serialized=serialized, sku=f"RACE-{serialized}")
                starting_gate = Barrier(2, timeout=10)

                def run_checkout(actor_id, data, channel):
                    close_old_connections()
                    try:
                        actor = User.objects.get(pk=actor_id)
                        starting_gate.wait()
                        try:
                            checkout(actor=actor, data=data, channel=channel)
                        except Conflict:
                            return False
                        return True
                    finally:
                        connections.close_all()

                online = self.checkout_data(variant, key=f"online-{serialized}")
                pos = self.checkout_data(variant, key=f"pos-{serialized}", method="CASH")
                with ThreadPoolExecutor(max_workers=2) as pool:
                    futures = [
                        pool.submit(run_checkout, self.customer.pk, online, "ONLINE"),
                        pool.submit(run_checkout, self.cashier.pk, pos, "POS"),
                    ]
                    self.assertCountEqual([future.result(timeout=20) for future in futures], [True, False])
                self.assertEqual(self.balance(variant)[2], 0)

    def test_parallel_mixed_carts_leave_consistent_balances(self):
        bulk = self.variant(7, sku="QA-ACCESSORY")
        serialized = self.variant(5, serialized=True, sku="QA-PHONE")
        workers = 12
        gate = Barrier(workers, timeout=15)
        requests = []
        for index in range(workers):
            pos = index % 2 == 0
            actor = User.objects.create(username=f"qa-race-{index}", role=User.Role.CASHIER if pos else User.Role.CUSTOMER)
            if pos:
                open_shift(actor, f"QA-{index}", "USD", Decimal("0.00"))
            payload = self.checkout_data(bulk, key=f"mix-{index}", method="CASH" if pos else "PICKUP")
            payload["items"].append({"variant_id": serialized.pk, "quantity": 1})
            payload["expected_total"] = Decimal("200.00")
            if pos:
                payload["cash_received"] = payload["expected_total"]
            requests.append((actor.pk, payload, "POS" if pos else "ONLINE"))

        def attempt(request):
            actor_id, payload, channel = request
            close_old_connections()
            try:
                actor = User.objects.get(pk=actor_id)
                gate.wait()
                try:
                    _, created = checkout(actor=actor, data=payload, channel=channel)
                except Conflict:
                    return None
                return channel if created else None
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=workers) as pool:
            outcomes = list(pool.map(attempt, requests, timeout=30))
        sold = outcomes.count("POS")
        held = outcomes.count("ONLINE")
        self.assertEqual(sold + held, 5)
        self.assertEqual(outcomes.count(None), 7)
        self.assertEqual(self.balance(bulk), (7 - sold, held, 2))
        self.assertEqual(self.balance(serialized), (5 - sold, held, 0))
        self.assertEqual(CashEntry.objects.count(), sold)
        self.assertEqual(Order.objects.count(), 5)
