from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier
from unittest import skipUnless

from django.db import close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from .models import AuditEvent, DeviceUnit, Inventory, SerializedStockCount, StockMovement, User
from .serialized_counts import review_count, start_count, submit_count
from .services import Conflict, checkout
from .test_commerce import CommerceFixtures


class CountFixtures(CommerceFixtures):
    def setUp(self):
        super().setUp()
        self.keeper = User.objects.create(username="warehouse", role=User.Role.STOCK_KEEPER)
        self.manager = User.objects.create(username="manager", role=User.Role.MANAGER)
        self.serialized = self.variant(3, serialized=True)
        self.stock = Inventory.objects.get(variant=self.serialized, location=self.location)
        self.devices = list(DeviceUnit.objects.filter(variant=self.serialized).order_by("id"))
        self.count_path = reverse("serialized-count-inventory", args=[self.stock.pk])

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def extra_device(self, serial, status):
        return DeviceUnit.objects.create(variant=self.serialized, location=self.location, serial_number=serial, status=status)

    def request_data(self, snapshot, observed, reference="count-1"):
        return {
            "snapshot_token": snapshot["snapshot_token"], "reason": "Counted by serial at close",
            "reference": reference, "observed_unit_ids": [device.pk for device in observed],
        }

    def request_count(self, observed, *, actor=None, expected=201, reference="count-1"):
        client = self.client_for(actor or self.keeper)
        snapshot = client.get(self.count_path)
        self.assertEqual(snapshot.status_code, 200, snapshot.data)
        payload = self.request_data(snapshot.data, observed, reference)
        response = client.post(self.count_path, payload, format="json")
        self.assertEqual(response.status_code, expected, response.data)
        return client, payload, response.data

    def review(self, count, decision="APPROVED", actor=None):
        return self.client_for(actor or self.manager).post(
            reverse("review-serialized-count", args=[count["id"]]), {"decision": decision}, format="json",
        )


class SerializedStockCountTests(CountFixtures, TestCase):
    def test_review_reconciles_missing_and_recovered_units_preserving_reservations(self):
        available, lost, reserved = self.devices
        order, _ = checkout(actor=self.customer, channel="ONLINE", data=self.checkout_data(self.serialized, unit_id=reserved.pk))
        found = self.extra_device("RECOVERED", DeviceUnit.Status.MISSING)
        unavailable = self.extra_device("QUARANTINED", DeviceUnit.Status.QUARANTINED)
        sold = self.extra_device("SOLD", DeviceUnit.Status.SOLD)

        keeper, payload, count = self.request_count([available, reserved, found])
        self.assertSetEqual({unit["id"] for unit in count["discrepancies"]["missing"]}, {lost.pk, unavailable.pk})
        self.assertEqual(count["discrepancies"]["found"][0]["id"], found.pk)
        self.assertEqual(self.balance(self.serialized), (3, 1, 2))
        self.assertEqual(self.review(count, actor=self.keeper).status_code, 403)

        result = self.review(count)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["status"], SerializedStockCount.Status.APPROVED)
        self.assertEqual(self.balance(self.serialized), (2, 1, 1))
        for device, expected in [(lost, "MISSING"), (unavailable, "MISSING"), (found, "QUARANTINED"), (sold, "SOLD"), (reserved, "RESERVED")]:
            device.refresh_from_db()
            self.assertEqual(device.status, expected)
        self.assertEqual(reserved.reserved_line.order_id, order.pk)
        self.assertEqual(keeper.post(self.count_path, payload, format="json").status_code, 200)
        self.assertEqual(self.review(count).status_code, 200)
        self.assertEqual(self.balance(self.serialized), (2, 1, 1))
        movement = StockMovement.objects.get(reference=f"serialized-count:{count['id']}")
        self.assertEqual((movement.before_on_hand, movement.after_on_hand, movement.quantity), (3, 2, -1))
        self.assertEqual(AuditEvent.objects.filter(target=movement.reference).count(), 2)

    def test_stale_snapshot_rejected_at_submission_and_after_net_zero_stock_change(self):
        keeper, first_payload, count = self.request_count(self.devices[1:])
        order, _ = checkout(actor=self.customer, channel="ONLINE", data=self.checkout_data(self.serialized))
        first_payload["reference"] = "different-request"
        result = keeper.post(self.count_path, first_payload, format="json")
        self.assertEqual(result.status_code, 409, result.data)
        self.action(order, "cancel", reason="Customer cancelled before pickup")
        self.assertEqual(self.balance(self.serialized), (3, 0, 3))
        result = self.review(count)
        self.assertEqual(result.status_code, 409, result.data)
        self.assertEqual(self.review(count, "REJECTED").data["status"], "REJECTED")
        self.assertEqual(self.balance(self.serialized), (3, 0, 3))
        self.assertFalse(StockMovement.objects.filter(kind="SERIAL_COUNT").exists())

    def test_rejects_wrong_units_and_self_review(self):
        sold = self.extra_device("OWNED-BY-CUSTOMER", DeviceUnit.Status.SOLD)
        other_variant = self.variant(1, serialized=True, sku="OTHER")
        wrong_unit = DeviceUnit.objects.get(variant=other_variant)
        keeper = self.client_for(self.keeper)
        snapshot = keeper.get(self.count_path).data
        for devices in ([sold], [wrong_unit], [self.devices[0], self.devices[0]]):
            response = keeper.post(self.count_path, self.request_data(snapshot, devices), format="json")
            self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(SerializedStockCount.objects.exists())
        self.assertEqual(self.client_for(self.cashier).get(self.count_path).status_code, 403)
        # Phase 06 owner decision: a second person reviews a count; only the owner may review their own.
        _, _, count = self.request_count(self.devices, actor=self.manager)
        self.assertEqual(self.review(count, actor=self.manager).status_code, 403)
        self.assertEqual(keeper.get(reverse("serialized-counts")).data["count"], 0)
        self.assertEqual(self.client_for(self.manager).get(reverse("serialized-counts")).data["count"], 1)
        self.assertEqual(self.review(count, actor=self.owner).data["status"], "APPROVED")

    @override_settings(SMCS_DELIVERY_FEES={"USD": Decimal("0")})
    def test_reservation_discrepancy_requires_order_resolution_and_shipped_device_is_not_in_store(self):
        reserved, *physical_devices = self.devices
        payload = self.checkout_data(self.serialized, method="COD", unit_id=reserved.pk)
        payload.update(fulfillment="DELIVERY", address="Demo address")
        order, _ = checkout(actor=self.customer, channel="ONLINE", data=payload)
        _, _, count = self.request_count(physical_devices)
        self.assertEqual(count["discrepancies"]["reservation_conflicts"][0]["id"], reserved.pk)
        self.assertEqual(self.review(count).status_code, 409)
        self.action(order, "advance", target_status="PROCESSING")
        self.action(order, "advance", target_status="SHIPPED")
        _, _, shipped = self.request_count(physical_devices, reference="shipped")
        self.assertFalse(shipped["discrepancies"]["reservation_conflicts"])
        self.assertEqual(self.review(shipped).status_code, 200)
        self.assertEqual(self.balance(self.serialized), (3, 1, 2))
        self.assertEqual(DeviceUnit.objects.get(pk=reserved.pk).status, "RESERVED")

    def test_inspection_review_releases_one_known_unit_and_replays_safely(self):
        unit = self.extra_device("IN-QUARANTINE", DeviceUnit.Status.QUARANTINED)
        path = reverse("inspect-serialized-unit", args=[self.stock.pk, unit.pk])
        payload = {"disposition": "AVAILABLE", "reason": "Verified charge and display", "reference": "inspection-1"}
        self.assertEqual(self.client_for(self.keeper).post(path, payload, format="json").status_code, 403)
        manager = self.client_for(self.manager)
        self.assertEqual(manager.post(path, payload, format="json").status_code, 200)
        self.assertEqual(manager.post(path, payload, format="json").status_code, 200)
        self.assertEqual(manager.post(path, {**payload, "disposition": "DAMAGED"}, format="json").status_code, 409)
        self.assertEqual(self.balance(self.serialized), (4, 0, 4))
        unit.refresh_from_db()
        self.assertEqual(unit.status, "AVAILABLE")
        self.assertEqual(unit.inspection["stock_review"]["reason"], payload["reason"])
        self.assertEqual(StockMovement.objects.filter(kind="SERIAL_INSPECTION", quantity=1).count(), 1)


@skipUnless(connection.vendor == "mysql", "InnoDB row locks are required for this concurrency test")
class SerializedCountConcurrencyTests(CountFixtures, TransactionTestCase):
    def test_checkout_and_count_approval_cannot_both_remove_the_last_unit(self):
        variant = self.variant(1, serialized=True, sku="LAST")
        stock = Inventory.objects.get(variant=variant)
        count, _ = submit_count(
            inventory_id=stock.pk, actor=self.keeper, token=start_count(stock.pk)["snapshot_token"],
            reference="missing-last", observed_unit_ids=[], reason="Not seen in count",
        )
        start = Barrier(2, timeout=10)

        def run(operation):
            close_old_connections()
            try:
                start.wait()
                operation()
            except Conflict:
                return False
            finally:
                connections.close_all()
            return True

        with ThreadPoolExecutor(max_workers=2) as pool:
            checked_out = pool.submit(run, lambda: checkout(actor=self.customer, channel="ONLINE", data=self.checkout_data(variant)))
            approved = pool.submit(run, lambda: review_count(count_id=count.pk, actor=self.manager, decision="APPROVED"))
            self.assertEqual(int(checked_out.result()) + int(approved.result()), 1)
        stock.refresh_from_db()
        self.assertEqual(stock.available, 0)
        self.assertEqual(stock.on_hand, stock.reserved)
