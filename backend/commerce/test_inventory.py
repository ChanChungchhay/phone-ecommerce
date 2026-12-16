"""Phase 06 stock engine, purchasing and stock-keeping tests.

The SQLite tests check the rules. The classes marked MySQL run real concurrent
transactions on separate connections; SQLite cannot show those races.
"""

import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.db import DataError, IntegrityError, OperationalError, close_old_connections, connection, connections, transaction
from django.db.models import F
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APIClient

from operations.services import open_shift

from .inventory_services import (
    create_purchase, luhn_valid, receive_purchase, receive_purchase_safely, request_adjustment, review_adjustment,
    stock_action,
)
from .models import (
    AppendOnlyError, AuditEvent, DeviceUnit, Inventory, Order, OrderLine, PurchaseOrder, StockAction, StockAdjustment,
    StockMovement, Supplier, User, Variant,
)
from .services import checkout, expire_due_orders, order_action
from .stock import Conflict, apply_movement, reconcile, run_with_lock_retry, sale_cost
from .test_commerce import CommerceFixtures


def imei(body):
    """Return a 15-digit IMEI with a valid Luhn check digit for a 14-digit body."""
    for check in "0123456789":
        if luhn_valid(body + check):
            return body + check
    raise AssertionError("no check digit")


class InventoryFixtures(CommerceFixtures):
    def setUp(self):
        super().setUp()
        self.manager = User.objects.create(username="manager", role=User.Role.MANAGER)
        self.keeper = User.objects.create(username="keeper", role=User.Role.STOCK_KEEPER)
        self.supplier = Supplier.objects.create(name="Phnom Penh Distribution")

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def empty_variant(self, sku, *, serialized=False, currency="USD", cost="70.00"):
        variant = Variant.objects.create(
            product=self.product, sku=sku, name="Test", color=sku, track_serial=serialized, currency=currency,
            price=Decimal("100.00") if currency == "USD" else Decimal("400000"), cost=Decimal(cost),
            warranty_months=12, warranty_terms="Limited test warranty",
        )
        Inventory.objects.create(variant=variant, location=self.location)
        return variant

    def stock(self, variant):
        return Inventory.objects.get(variant=variant, location=self.location)

    def purchase(self, *lines):
        return create_purchase(actor=self.owner, supplier=self.supplier, lines=[
            {"variant": variant, "quantity": quantity, "unit_cost": Decimal(cost)} for variant, quantity, cost in lines
        ])

    def units(self, count, prefix, *, accepted=None):
        accepted = count if accepted is None else accepted
        return [
            {"serial_number": f"{prefix}-{index:03}", "imeis": [imei(f"35{zlib.crc32(prefix.encode()) % 10**8:08d}{index:04d}")],
             "accepted": index < accepted}
            for index in range(count)
        ]

    def receive(self, variant, quantity, cost="50.00", *, serialized=False, prefix=None, reference=None):
        purchase = self.purchase((variant, quantity, cost))
        line = purchase.lines.get()
        units = self.units(quantity, prefix or f"SN{variant.pk}") if serialized else []
        receive_purchase(purchase_id=purchase.pk, actor=self.owner, reference=reference or f"r-{purchase.pk}",
                         lines=[{"line": line.pk, "accepted": quantity, "rejected": 0, "units": units}])
        return purchase

    def receive_api(self, purchase, lines, *, reference="receipt-1", user=None):
        return self.client_for(user or self.keeper).post(
            f"/api/v1/admin/purchases/{purchase.pk}/receive/", {"reference": reference, "lines": lines}, format="json",
        )


class EngineInvariantTests(InventoryFixtures, TestCase):
    def test_fulfilling_one_of_three_reservations_gives_9_2_7_and_releases_reconcile(self):
        variant = self.empty_variant("TEN")
        self.receive(variant, 10)
        orders = [
            checkout(actor=self.customer, data=self.checkout_data(variant, key=f"hold-{index}"), channel="ONLINE")[0]
            for index in range(3)
        ]
        self.assertEqual(self.balance(variant), (10, 3, 7))
        open_shift(self.owner, "REGISTER-2", "USD", Decimal("0.00"))
        first = orders[0]
        self.action(first, "advance", target_status="PROCESSING")
        self.action(first, "advance", target_status="READY_FOR_PICKUP")
        self.action(first, "collect", pickup_code=first.pickup_code, cash_received=Decimal("100.00"))
        self.action(first, "fulfill", pickup_code=first.pickup_code)
        self.action(first, "fulfill", pickup_code=first.pickup_code)  # A repeated fulfilment changes nothing.
        self.assertEqual(self.balance(variant), (9, 2, 7))
        self.assertEqual(StockMovement.objects.filter(variant=variant, kind="SALE").count(), 1)

        self.action(orders[1], "cancel", reason="Customer changed their mind")
        self.assertEqual(self.balance(variant), (9, 1, 8))
        Order.objects.filter(pk=orders[2].pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(expire_due_orders(), 1)
        self.assertEqual(self.balance(variant), (9, 0, 9))

        # A damaged return goes to quarantine and never becomes sellable.
        self.action(first, "return", line_id=first.lines.get().pk, quantity=1, disposition="QUARANTINE",
                    reason="Cracked screen", reference="return-1")
        self.assertEqual(self.balance(variant), (9, 0, 9))
        self.assertEqual(self.stock(variant).quarantined, 1)
        self.assertEqual(reconcile(full=True), [])

    def test_multi_item_checkout_is_all_or_nothing(self):
        plenty = self.empty_variant("PLENTY")
        scarce = self.empty_variant("SCARCE")
        self.receive(plenty, 5)
        self.receive(scarce, 1)
        before = StockMovement.objects.count()
        data = self.checkout_data(plenty, quantity=2)
        data["items"].append({"variant_id": scarce.pk, "quantity": 2})
        data["expected_total"] = Decimal("400.00")
        with self.assertRaises(Conflict):
            checkout(actor=self.customer, data=data, channel="ONLINE")
        self.assertEqual((self.balance(plenty), self.balance(scarce)), ((5, 0, 5), (1, 0, 1)))
        self.assertEqual((Order.objects.count(), StockMovement.objects.count()), (0, before))

    def test_engine_and_database_refuse_negative_or_over_reserved_stock(self):
        variant = self.empty_variant("GUARD")
        self.receive(variant, 2)
        with transaction.atomic():
            balance = Inventory.objects.select_for_update().get(variant=variant)
            with self.assertRaises(Conflict):
                apply_movement(balance, on_hand=-3, kind="TEST", quantity=-3, reference="t", reason="t", actor=self.owner)
            with self.assertRaises(Conflict):
                apply_movement(balance, reserved=3, kind="TEST", quantity=3, reference="t", reason="t", actor=self.owner)
        for change in ({"on_hand": -1}, {"reserved": 3}, {"quarantined": -1}):
            # MySQL rejects a negative value at the unsigned column before checking constraints.
            unsigned = connection.vendor == "mysql" and next(iter(change.values())) < 0
            with self.subTest(change=change):
                with self.assertRaises(DataError if unsigned else IntegrityError) as rejected, transaction.atomic():
                    Inventory.objects.filter(variant=variant).update(**change)
                if unsigned:
                    self.assertEqual(rejected.exception.args[0], 1264)
                self.assertEqual(Inventory.objects.get(variant=variant).quarantined, 0)
        self.assertEqual(self.balance(variant), (2, 0, 2))

    def test_movements_are_append_only(self):
        variant = self.empty_variant("LEDGER")
        self.receive(variant, 1)
        movement = StockMovement.objects.get(variant=variant)
        movement.reason = "Edited"
        with self.assertRaises(AppendOnlyError):
            movement.save()
        with self.assertRaises(AppendOnlyError):
            movement.delete()
        with self.assertRaises(AppendOnlyError):
            StockMovement.objects.filter(pk=movement.pk).update(reason="Edited")
        with self.assertRaises(AppendOnlyError):
            StockMovement.objects.filter(pk=movement.pk).delete()
        movement.refresh_from_db()
        self.assertEqual((movement.before_on_hand, movement.after_on_hand, movement.after_quarantined), (0, 1, 0))

    def test_catalog_editor_cannot_change_stock(self):
        variant = self.empty_variant("EDITOR")
        self.receive(variant, 3)
        movements = StockMovement.objects.count()
        client = self.client_for(self.owner)
        response = client.patch(f"/api/v1/admin/products/{self.product.slug}/", {"variants": [
            {"id": variant.pk, "on_hand": 99, "reserved": 0, "quarantined": 0, "average_cost": "1.00"},
        ]}, format="json")
        self.assertIn(response.status_code, {200, 400}, response.data)
        self.assertEqual(self.balance(variant), (3, 0, 3))
        self.assertEqual(StockMovement.objects.count(), movements)
        for path in ("/api/v1/admin/inventory/", f"/api/v1/admin/inventory/{self.stock(variant).pk}/units/"):
            self.assertEqual(client.post(path, {"on_hand": 99}, format="json").status_code, 405)


class PurchasingTests(InventoryFixtures, TestCase):
    def test_partial_receipts_quarantine_costs_and_idempotency(self):
        cases = self.empty_variant("CASE")
        phone = self.empty_variant("PHONE", serialized=True)
        purchase = self.purchase((cases, 10, "5.00"), (phone, 3, "300.00"))
        lines = {line.variant_id: line.pk for line in purchase.lines.all()}
        units = self.units(2, "PH", accepted=1)
        payload = [
            {"line": lines[cases.pk], "accepted": 4, "rejected": 1},
            {"line": lines[phone.pk], "accepted": 1, "rejected": 1, "units": units},
        ]
        first = self.receive_api(purchase, payload)
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(first.data["status"], "PARTIAL")
        repeat = self.receive_api(purchase, payload)
        self.assertEqual(repeat.status_code, 200)
        changed = self.receive_api(purchase, [{"line": lines[cases.pk], "accepted": 5, "rejected": 0}])
        self.assertEqual(changed.status_code, 409)

        self.assertEqual(self.balance(cases), (4, 0, 4))
        self.assertEqual((self.stock(cases).quarantined, self.stock(cases).average_cost), (1, Decimal("5.0000")))
        self.assertEqual(self.balance(phone), (1, 0, 1))
        devices = {device.serial_number: device for device in DeviceUnit.objects.filter(variant=phone)}
        self.assertEqual(devices["PH-000"].status, "AVAILABLE")
        self.assertEqual(devices["PH-001"].status, "QUARANTINED")
        self.assertEqual({device.unit_cost for device in devices.values()}, {Decimal("300.00")})
        self.assertEqual(StockMovement.objects.filter(kind="RECEIPT").count(), 2)

        over = self.receive_api(purchase, [{"line": lines[cases.pk], "accepted": 6, "rejected": 0}], reference="receipt-2")
        self.assertEqual(over.status_code, 400)
        rest = self.receive_api(purchase, [
            {"line": lines[cases.pk], "accepted": 5, "rejected": 0},
        ], reference="receipt-3")
        self.assertEqual(rest.data["status"], "PARTIAL")
        self.assertEqual(self.client_for(self.manager).post(
            f"/api/v1/admin/purchases/{purchase.pk}/close/", {"reason": "Supplier is out of the phone"}, format="json",
        ).data["status"], "CLOSED")
        closed = self.receive_api(purchase, [
            {"line": lines[phone.pk], "accepted": 1, "rejected": 0, "units": self.units(1, "LATE")},
        ], reference="r-4")
        self.assertEqual(closed.status_code, 400)
        self.assertIn("closed", str(closed.data))
        self.assertEqual(reconcile(full=True), [])

    def test_identifier_rules(self):
        phone = self.empty_variant("IDS", serialized=True)
        self.receive(phone, 1, prefix="KNOWN", serialized=True)
        known_imei = DeviceUnit.objects.get(variant=phone).imeis[0]
        purchase = self.purchase((phone, 5, "300.00"))
        line = purchase.lines.get().pk

        def attempt(units, reference):
            return self.receive_api(purchase, [{"line": line, "accepted": len(units), "rejected": 0, "units": units}], reference=reference)

        bad_check_digit = known_imei[:-1] + str((int(known_imei[-1]) + 1) % 10)
        cases = {
            "luhn": [{"serial_number": "NEW-1", "imeis": [bad_check_digit]}],
            "short": [{"serial_number": "NEW-1", "imeis": ["12345"]}],
            "serial": [{"serial_number": "bad serial!", "imeis": []}],
            "repeat in receipt": [{"serial_number": "NEW-1", "imeis": []}, {"serial_number": "new-1", "imeis": []}],
            "dual imei repeat": [{"serial_number": "NEW-1", "imeis": [imei("35000000000001")] * 2}],
            "known imei": [{"serial_number": "NEW-1", "imeis": [known_imei]}],
            "known serial": [{"serial_number": "known-000", "imeis": []}],
        }
        for name, units in cases.items():
            with self.subTest(name):
                response = attempt(units, f"bad-{len(name)}-{name}")
                self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(self.balance(phone), (1, 0, 1))
        dual = [{"serial_number": "DUAL-1", "imeis": [imei("35111111111111"), imei("35222222222222")]}]
        self.assertEqual(attempt(dual, "good").status_code, 201)
        self.assertEqual(self.balance(phone), (2, 0, 2))

    def test_supplier_and_purchase_permissions(self):
        keeper = self.client_for(self.keeper)
        manager = self.client_for(self.manager)
        self.assertEqual(keeper.post("/api/v1/admin/suppliers/", {"name": "Other"}, format="json").status_code, 403)
        self.assertEqual(keeper.patch(f"/api/v1/admin/suppliers/{self.supplier.pk}/", {"active": False}, format="json").status_code, 403)
        response = manager.patch(f"/api/v1/admin/suppliers/{self.supplier.pk}/", {"phone": "012 000 111"}, format="json")
        self.assertEqual(response.data["phone"], "012 000 111")
        self.assertTrue(AuditEvent.objects.filter(action="SUPPLIER_UPDATED").exists())
        variant = self.empty_variant("PERM")
        body = {"supplier": self.supplier.pk, "lines": [{"variant": variant.pk, "quantity": 2, "unit_cost": "4.00"}]}
        self.assertEqual(keeper.post("/api/v1/admin/purchases/", body, format="json").status_code, 403)
        created = manager.post("/api/v1/admin/purchases/", body, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertNotIn("unit_cost", keeper.get(f"/api/v1/admin/purchases/{created.data['id']}/").data["lines"][0])
        self.assertEqual(created.data["lines"][0]["unit_cost"], "4.00")
        cancel = manager.post(f"/api/v1/admin/purchases/{created.data['id']}/close/", {"reason": "Ordered by mistake"}, format="json")
        self.assertEqual(cancel.data["status"], "CANCELLED")
        self.assertEqual(self.client_for(self.cashier).get("/api/v1/admin/purchases/").status_code, 403)


class CostTests(InventoryFixtures, TestCase):
    def test_moving_average_and_sale_cost_snapshot(self):
        cases = self.empty_variant("AVG")
        self.receive(cases, 4, "5.00")
        self.receive(cases, 6, "6.00")
        self.assertEqual(self.stock(cases).average_cost, Decimal("5.6000"))
        open_shift(self.cashier, "REGISTER-1", "USD", Decimal("0.00"))
        sale, _ = checkout(actor=self.cashier, data=self.checkout_data(cases, key="pos-avg", method="CASH"), channel="POS")
        self.assertEqual(sale.lines.get().unit_cost, Decimal("5.60"))
        self.receive(cases, 1, "9.00")  # A later, dearer receipt does not change a finished sale.
        self.assertEqual(OrderLine.objects.get(order=sale).unit_cost, Decimal("5.60"))
        self.assertEqual(self.stock(cases).average_cost, Decimal("5.9400"))  # (9 x 5.60 + 9.00) / 10

        phone = self.empty_variant("COSTPH", serialized=True)
        self.receive(phone, 1, "300.00", serialized=True, prefix="CHEAP")
        self.receive(phone, 1, "320.00", serialized=True, prefix="DEAR")
        dear = DeviceUnit.objects.get(serial_number="DEAR-000")
        sale, _ = checkout(actor=self.cashier, data=self.checkout_data(phone, key="pos-ph", method="CASH", unit_id=dear.pk), channel="POS")
        self.assertEqual(sale.lines.get().unit_cost, Decimal("320.00"))

    def test_riel_average_rounds_to_whole_riel_and_legacy_stock_uses_catalog_cost(self):
        riel = self.empty_variant("RIEL", currency="KHR", cost="900")
        self.assertEqual(sale_cost(riel, self.stock(riel)), Decimal("900"))
        self.receive(riel, 3, "1000")
        self.receive(riel, 1, "1001")
        stock = self.stock(riel)
        self.assertEqual(stock.average_cost, Decimal("1000.2500"))
        self.assertEqual(sale_cost(riel, stock), Decimal("1000"))
        legacy = self.variant(2, serialized=True, sku="LEGACY")
        self.assertEqual(sale_cost(legacy, units=list(DeviceUnit.objects.filter(variant=legacy))), Decimal("70.00"))

    def test_cost_is_hidden_without_cost_access(self):
        cases = self.empty_variant("HIDDEN")
        self.receive(cases, 2, "4.00")
        rows = self.client_for(self.cashier).get("/api/v1/admin/inventory/?search=HIDDEN").data["results"]
        self.assertNotIn("average_cost", rows[0])
        rows = self.client_for(self.manager).get("/api/v1/admin/inventory/?search=HIDDEN").data["results"]
        self.assertEqual(rows[0]["average_cost"], "4.0000")
        public = APIClient().get(f"/api/v1/catalog/products/{self.product.slug}/")
        self.assertNotIn("average_cost", str(public.content))
        self.assertNotIn("unit_cost", str(public.content))


class StockKeepingTests(InventoryFixtures, TestCase):
    def test_counts_need_a_second_person_except_the_owner_and_are_idempotent(self):
        cases = self.empty_variant("COUNT")
        self.receive(cases, 5)
        stock = self.stock(cases)
        keeper = self.client_for(self.keeper)
        body = {"inventory": stock.pk, "counted_available": 4, "reason": "Shelf count", "reference": "count-1"}
        first = keeper.post("/api/v1/admin/adjustments/", body, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        again = keeper.post("/api/v1/admin/adjustments/", body, format="json")
        self.assertEqual((again.status_code, again.data["id"]), (200, first.data["id"]))
        self.assertEqual(keeper.post("/api/v1/admin/adjustments/", {**body, "counted_available": 3}, format="json").status_code, 409)
        review = f"/api/v1/admin/adjustments/{first.data['id']}/review/"
        self.assertEqual(keeper.post(review, {"decision": "APPROVED"}, format="json").status_code, 403)

        own, _ = request_adjustment(actor=self.manager, inventory_id=stock.pk, counted_available=6, reason="Found one", reference="m-1")
        with self.assertRaises(PermissionDenied):
            review_adjustment(adjustment_id=own.pk, actor=self.manager, decision="APPROVED")
        self.assertEqual(self.client_for(self.manager).post(review, {"decision": "APPROVED"}, format="json").data["status"], "APPROVED")
        self.assertEqual(self.balance(cases), (4, 0, 4))
        stale = review_adjustment(adjustment_id=own.pk, actor=self.owner, decision="REJECTED")
        self.assertEqual(stale.status, "REJECTED")
        mine, _ = request_adjustment(actor=self.owner, inventory_id=stock.pk, counted_available=2, reason="Owner count", reference="o-1")
        self.assertEqual(review_adjustment(adjustment_id=mine.pk, actor=self.owner, decision="APPROVED").status, "APPROVED")
        self.assertEqual(self.balance(cases), (2, 0, 2))
        self.assertEqual(StockMovement.objects.filter(variant=cases, kind="ADJUSTMENT").count(), 2)
        self.assertEqual(reconcile(full=True), [])

    def test_quarantine_restock_and_write_off(self):
        cases = self.empty_variant("CUSTODY")
        self.receive(cases, 5)
        checkout(actor=self.customer, data=self.checkout_data(cases, key="hold", quantity=2), channel="ONLINE")
        stock = self.stock(cases)
        path = f"/api/v1/admin/inventory/{stock.pk}/actions/"
        keeper = self.client_for(self.keeper)
        manager = self.client_for(self.manager)
        body = {"kind": "QUARANTINE", "quantity": 3, "reason": "Water damage", "reference": "q-1"}
        self.assertEqual(keeper.post(path, body, format="json").status_code, 201)
        self.assertEqual(keeper.post(path, body, format="json").status_code, 200)
        self.assertEqual(keeper.post(path, {**body, "quantity": 2}, format="json").status_code, 409)
        self.assertEqual(keeper.post(path, {**body, "quantity": 1, "reference": "q-2"}, format="json").status_code, 409)
        stock.refresh_from_db()
        self.assertEqual((stock.on_hand, stock.reserved, stock.quarantined), (2, 2, 3))
        restock = {"kind": "RESTOCK", "quantity": 1, "reason": "Dried and tested", "reference": "r-1"}
        self.assertEqual(keeper.post(path, restock, format="json").status_code, 403)
        self.assertEqual(manager.post(path, restock, format="json").status_code, 201)
        write_off = {"kind": "WRITE_OFF", "quantity": 2, "reason": "Beyond repair", "reference": "w-1"}
        self.assertEqual(manager.post(path, write_off, format="json").status_code, 201)
        self.assertEqual(manager.post(path, {**write_off, "reference": "w-2", "quantity": 1}, format="json").status_code, 409)
        stock.refresh_from_db()
        self.assertEqual((stock.on_hand, stock.reserved, stock.quarantined), (3, 2, 0))
        self.assertEqual(len(manager.get(path).data["results"]), 3)
        self.assertEqual(reconcile(full=True), [])

    def test_serialized_quarantine_moves_one_available_device(self):
        phone = self.empty_variant("QPHONE", serialized=True)
        self.receive(phone, 2, serialized=True, prefix="Q")
        reserved = DeviceUnit.objects.get(serial_number="Q-000")
        checkout(actor=self.customer, data=self.checkout_data(phone, key="dev", unit_id=reserved.pk), channel="ONLINE")
        stock = self.stock(phone)
        free = DeviceUnit.objects.get(serial_number="Q-001")
        with self.assertRaises(Conflict):
            stock_action(actor=self.keeper, inventory_id=stock.pk, kind="QUARANTINE", quantity=1, unit_id=reserved.pk,
                         reason="Scratched", reference="sq-0")
        with self.assertRaises(ValidationError):
            stock_action(actor=self.manager, inventory_id=stock.pk, kind="RESTOCK", quantity=1, unit_id=free.pk,
                         reason="Fine", reference="sq-x")
        stock_action(actor=self.keeper, inventory_id=stock.pk, kind="QUARANTINE", quantity=1, unit_id=free.pk,
                     reason="Scratched", reference="sq-1")
        free.refresh_from_db()
        self.assertEqual(free.status, "QUARANTINED")
        self.assertEqual(self.balance(phone), (1, 1, 0))
        self.assertEqual(StockAction.objects.count(), 1)
        self.assertEqual(reconcile(full=True), [])


class ReconciliationTests(InventoryFixtures, TestCase):
    def test_reconciliation_reports_each_kind_of_mismatch(self):
        cases = self.empty_variant("RECON")
        phone = self.empty_variant("RECONPH", serialized=True)
        self.receive(cases, 3)
        self.receive(phone, 2, serialized=True, prefix="R")
        output = StringIO()
        call_command("check_stock", "--full", stdout=output)
        self.assertIn("Stock reconciles", output.getvalue())

        Inventory.objects.filter(variant=phone).update(on_hand=F("on_hand") + 1)
        Inventory.objects.filter(variant=cases).update(on_hand=F("on_hand") + 1, reserved=F("reserved") + 1)
        StockMovement.objects.create(
            variant=cases, location=self.location, kind="ROGUE", quantity=1, before_on_hand=7, after_on_hand=4,
            before_reserved=0, after_reserved=1, before_quarantined=0, after_quarantined=0, reference="x", reason="x",
        )
        checks = {(problem["sku"], problem["check"]) for problem in reconcile(full=True)}
        self.assertTrue({
            ("RECONPH", "devices_on_hand"), ("RECONPH", "ledger"), ("RECON", "order_reservations"), ("RECON", "ledger_chain"),
        } <= checks, checks)
        with self.assertRaises(CommandError):
            call_command("check_stock", stdout=StringIO())
        api = self.client_for(self.manager).get("/api/v1/admin/inventory/reconciliation/?full=true")
        self.assertTrue(api.data["problems"])
        self.assertEqual(self.client_for(self.keeper).get("/api/v1/admin/inventory/reconciliation/").status_code, 403)

    def test_inventory_filters_units_and_masking(self):
        cases = self.empty_variant("LOWCASE")
        self.receive(cases, 2)
        phone = self.empty_variant("MASKPH", serialized=True)
        self.receive(phone, 2, serialized=True, prefix="MASK")
        sold = DeviceUnit.objects.get(serial_number="MASK-001")
        open_shift(self.cashier, "REGISTER-1", "USD", Decimal("0.00"))
        checkout(actor=self.cashier, data=self.checkout_data(phone, key="sell", method="CASH", unit_id=sold.pk), channel="POS")
        manager = self.client_for(self.manager)
        low = {row["sku"] for row in manager.get("/api/v1/admin/inventory/?low=true").data["results"]}
        self.assertIn("LOWCASE", low)
        self.assertEqual({row["sku"] for row in manager.get("/api/v1/admin/inventory/?tracking=serial").data["results"]}, {"MASKPH"})
        detail = manager.get(f"/api/v1/admin/units/{sold.pk}/").data
        self.assertEqual(detail["serial_number"], "MASK-001")
        self.assertEqual(detail["purchase"], PurchaseOrder.objects.filter(lines__variant=phone).latest("id").number)
        self.assertTrue(detail["order"])
        self.assertEqual(detail["unit_cost"], "50.00")
        cashier = self.client_for(self.cashier)
        self.assertEqual(cashier.get(f"/api/v1/admin/units/{sold.pk}/").status_code, 404)
        available = cashier.get(f"/api/v1/admin/units/{DeviceUnit.objects.get(serial_number='MASK-000').pk}/").data
        self.assertNotIn("unit_cost", available)
        self.assertIsNone(available["order"])
        self.assertEqual(self.client_for(self.customer).get(f"/api/v1/admin/units/{sold.pk}/").status_code, 403)


class LockRetryTests(SimpleTestCase):
    def test_lock_errors_are_replayed_then_reported_as_busy(self):
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) < 3:
                raise OperationalError(1213, "Deadlock found when trying to get lock")
            return "done"

        with patch("commerce.stock.time.sleep"):
            self.assertEqual(run_with_lock_retry(flaky), "done")
            self.assertEqual(len(calls), 3)

            def always_locked():
                raise OperationalError(1205, "Lock wait timeout exceeded")

            with self.assertRaises(Conflict):
                run_with_lock_retry(always_locked)

            def broken():
                raise OperationalError(2006, "MySQL server has gone away")

            with self.assertRaises(OperationalError):
                run_with_lock_retry(broken)


@override_settings(DEBUG=True)
class SeedReconcilesTests(TestCase):
    def test_demo_seed_stock_reconciles(self):
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(reconcile(full=True), [])
        self.assertTrue(Inventory.objects.filter(average_cost__isnull=False).exists())


def run_in_thread(action):
    """Run one action on its own database connection and report its outcome."""
    close_old_connections()
    try:
        return action()
    finally:
        connections.close_all()


@skipUnless(connection.vendor == "mysql", "Requires MySQL row-level locking and independent connections.")
class InventoryConcurrencyTests(InventoryFixtures, TransactionTestCase):
    def race(self, *actions, timeout=30):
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

    def test_quarantine_and_checkout_cannot_both_take_the_last_unit(self):
        cases = self.empty_variant("LAST")
        self.receive(cases, 1)
        stock = self.stock(cases)
        data = self.checkout_data(cases, key="race-last")
        outcomes = self.race(
            lambda: checkout(actor=self.customer, data=data, channel="ONLINE"),
            lambda: stock_action(actor=self.keeper, inventory_id=stock.pk, kind="QUARANTINE", quantity=1,
                                 reason="Damaged", reference="race-q"),
        )
        self.assertEqual(sorted(kind for kind, _ in outcomes), ["ok", "refused"])
        stock.refresh_from_db()
        self.assertEqual(stock.on_hand - stock.reserved, 0)
        self.assertGreaterEqual(stock.on_hand, stock.reserved)
        self.assertEqual(reconcile(full=True), [])

    def test_repeated_receipt_and_fulfilment_apply_once(self):
        cases = self.empty_variant("ONCE")
        purchase = self.purchase((cases, 10, "5.00"))
        lines = [{"line": purchase.lines.get().pk, "accepted": 10, "rejected": 0, "units": []}]
        outcomes = self.race(*[
            lambda: receive_purchase(purchase_id=purchase.pk, actor=self.owner, reference="same", lines=lines)
            for _ in range(4)
        ])
        self.assertEqual([kind for kind, _ in outcomes], ["ok"] * 4)
        self.assertEqual(sum(created for _, (_, created) in outcomes), 1)
        self.assertEqual(self.balance(cases), (10, 0, 10))

        order, _ = checkout(actor=self.customer, data=self.checkout_data(cases, key="paid"), channel="ONLINE")
        open_shift(self.owner, "REGISTER-2", "USD", Decimal("0.00"))
        for target in ("PROCESSING", "READY_FOR_PICKUP"):
            order_action(order_id=order.pk, actor=self.owner, action="advance", data={"target_status": target})
        order_action(order_id=order.pk, actor=self.owner, action="collect",
                     data={"pickup_code": order.pickup_code, "cash_received": Decimal("100.00")})
        self.race(*[
            lambda: order_action(order_id=order.pk, actor=self.owner, action="fulfill", data={"pickup_code": order.pickup_code})
            for _ in range(3)
        ])
        self.assertEqual(self.balance(cases), (9, 0, 9))
        self.assertEqual(StockMovement.objects.filter(variant=cases, kind="SALE").count(), 1)
        self.assertEqual(reconcile(full=True), [])

    def test_identifier_collision_between_two_receipts(self):
        phone = self.empty_variant("COLLIDE", serialized=True)
        first, second = self.purchase((phone, 1, "300.00")), self.purchase((phone, 1, "300.00"))
        shared = imei("35999999999999")

        def receive(purchase, serial):
            return receive_purchase_safely(purchase_id=purchase.pk, actor=self.owner, reference=f"c-{purchase.pk}", lines=[{
                "line": purchase.lines.get().pk, "accepted": 1, "rejected": 0,
                "units": [{"serial_number": serial, "imeis": [shared], "accepted": True}],
            }])

        outcomes = self.race(lambda: receive(first, "COLLIDE-A"), lambda: receive(second, "COLLIDE-B"))
        self.assertEqual(sorted(kind for kind, _ in outcomes), ["ok", "refused"])
        self.assertEqual(self.balance(phone), (1, 0, 1))
        self.assertEqual(DeviceUnit.objects.filter(variant=phone).count(), 1)
        self.assertEqual(reconcile(full=True), [])

    def test_opposite_order_carts_do_not_deadlock_or_oversell(self):
        first = self.empty_variant("CART-A")
        second = self.empty_variant("CART-B")
        self.receive(first, 3)
        self.receive(second, 3)
        open_shift(self.cashier, "REGISTER-1", "USD", Decimal("0.00"))
        actions = []
        for index in range(8):
            items = [{"variant_id": first.pk, "quantity": 1}, {"variant_id": second.pk, "quantity": 1}]
            data = {**self.checkout_data(first, key=f"cart-{index}"), "items": items if index % 2 else items[::-1],
                    "expected_total": Decimal("200.00")}
            actor = User.objects.create(username=f"buyer-{index}", role=User.Role.CUSTOMER)
            actions.append(lambda data=data, actor=actor: checkout(actor=actor, data=data, channel="ONLINE"))
        outcomes = self.race(*actions)
        self.assertEqual([kind for kind, _ in outcomes].count("ok"), 3)
        self.assertEqual((self.balance(first), self.balance(second)), ((3, 3, 0), (3, 3, 0)))
        self.assertEqual(reconcile(full=True), [])

    def test_count_approval_and_checkout_keep_the_invariant(self):
        cases = self.empty_variant("APPROVE")
        self.receive(cases, 2)
        stock = self.stock(cases)
        change, _ = request_adjustment(actor=self.keeper, inventory_id=stock.pk, counted_available=0, reason="Empty shelf", reference="a-1")
        outcomes = self.race(
            lambda: review_adjustment(adjustment_id=change.pk, actor=self.manager, decision="APPROVED"),
            lambda: checkout(actor=self.customer, data=self.checkout_data(cases, key="buy-1"), channel="ONLINE"),
        )
        stock.refresh_from_db()
        self.assertGreaterEqual(stock.on_hand, stock.reserved)
        approved = StockAdjustment.objects.get(pk=change.pk).status == "APPROVED"
        if approved:
            self.assertEqual((stock.on_hand, stock.reserved), (0, 0))
            self.assertEqual(outcomes[1][0], "refused")
        else:
            self.assertEqual((stock.on_hand, stock.reserved), (2, 1))
        self.assertEqual(reconcile(full=True), [])

    def test_deadlock_victim_is_replayed(self):
        first = self.empty_variant("LOCK-A")
        second = self.empty_variant("LOCK-B")
        rows = [self.stock(first).pk, self.stock(second).pk]
        gate = Barrier(2, timeout=15)
        attempts = []

        def opposite(order):
            @transaction.atomic
            def work():
                attempts.append(order)
                Inventory.objects.select_for_update().get(pk=order[0])
                if attempts.count(order) == 1:
                    gate.wait()
                Inventory.objects.select_for_update().get(pk=order[1])
                return order
            return run_in_thread(lambda: run_with_lock_retry(work))

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [future.result(timeout=60) for future in [pool.submit(opposite, rows), pool.submit(opposite, rows[::-1])]]
        self.assertEqual(sorted(results), sorted([rows, rows[::-1]]))
        self.assertGreater(len(attempts), 2)  # InnoDB chose a victim, and it was replayed.
