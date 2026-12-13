from datetime import timedelta
from io import StringIO
import json

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from commerce.models import DeviceUnit, Inventory, Order
from commerce.services import checkout
from commerce.test_commerce import CommerceFixtures

from .models import NotificationDelivery
from .notifications import CLAIM_TIMEOUT


@override_settings(DEBUG=True, ENABLE_MOCK_PAYMENTS=True)
class OpsStatusTests(CommerceFixtures, TestCase):
    def snapshot(self):
        output = StringIO()
        call_command("smcs_ops_status", stdout=output)
        return json.loads(output.getvalue())

    def test_reports_expired_holds_and_reserves_uncertain_receipt(self):
        variant = self.variant(2, serialized=True)
        first, _ = checkout(actor=self.customer, data=self.checkout_data(variant, key="expired-cash"), channel="ONLINE")
        second, _ = checkout(actor=self.customer, data=self.checkout_data(variant, key="unknown-qr", method="KHQR_MOCK"), channel="ONLINE")
        Order.objects.filter(pk__in=[first.pk, second.pk]).update(expires_at=timezone.now() - timedelta(minutes=5))
        result = self.snapshot()
        self.assertTrue(result["integrity_ok"])
        self.assertEqual(result["queues"]["expired_holds_pending_payment_resolution"], 1)
        self.assertEqual(result["queues"]["expired_holds_eligible_for_release"], 1)
        self.assertEqual(Order.objects.count(), 2)
        self.assertEqual(Inventory.objects.get(variant=variant).reserved, 2)

    def test_integrity_failure_counts_never_expose_identifiers(self):
        variant = self.variant(1, serialized=True)
        order, _ = checkout(actor=self.customer, data=self.checkout_data(variant), channel="ONLINE")
        device = DeviceUnit.objects.get(variant=variant)
        DeviceUnit.objects.filter(pk=device.pk).update(reserved_line=None, status=DeviceUnit.Status.AVAILABLE)
        Order.objects.filter(pk=order.pk).update(payment_status="PAID")
        output = StringIO()
        with self.assertRaises(CommandError):
            call_command("smcs_ops_status", strict=True, stdout=output)
        result = json.loads(output.getvalue())
        self.assertFalse(result["integrity_ok"])
        self.assertEqual(result["integrity"]["serialized_balance_mismatches"], 1)
        self.assertEqual(result["integrity"]["settled_orders_without_verified_receipt"], 1)
        self.assertNotIn(device.serial_number, output.getvalue())
        self.assertNotIn(order.number, output.getvalue())

    def test_separates_expired_claims_from_uncertain_transport(self):
        order, _ = checkout(actor=self.customer, data=self.checkout_data(self.variant(1)), channel="ONLINE")
        claimed_at = timezone.now() - CLAIM_TIMEOUT - timedelta(seconds=5)
        for state, event in ((NotificationDelivery.State.CLAIMED, "CONFIRMED"),
                             (NotificationDelivery.State.SENDING, "READY_FOR_PICKUP")):
            NotificationDelivery.objects.create(order=order, event=event, channel=NotificationDelivery.Channel.EMAIL,
                                                destination_key="fixture", state=state, claimed_at=claimed_at,
                                                available_at=claimed_at)
        queues = self.snapshot()["queues"]
        self.assertEqual(queues["notification_claims_expired_before_send"], 1)
        self.assertEqual(queues["notification_deliveries_stalled"], 1)
