import json
import smtplib
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import StringIO
from threading import Event
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.db import OperationalError, close_old_connections, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from commerce.models import AuditEvent, Order, User

from .models import NotificationDelivery, OrderEmailPreference, OrderNotification
from .notifications import (
    CLAIM_TIMEOUT, MAX_ATTEMPTS, Channel, DeliveryResult, State, _delivery_destination,
    deliver_queued_notifications, destination_key, send_email, send_telegram,
)
from .services import enqueue_order_event


PREFIX = "/api/v1/"
PREFERENCES = f"{PREFIX}account/notification-preferences/"
DELIVERIES = f"{PREFIX}admin/notification-deliveries/"
TEST_BOT_TOKEN = "123456:example_test_bot_token_only"
TEST_CHAT_ID = "-1234567890"


@override_settings(
    SMCS_EMAIL_NOTIFICATIONS_ENABLED=True,
    SMCS_TELEGRAM_NOTIFICATIONS_ENABLED=False,
    SMCS_TELEGRAM_BOT_TOKEN=TEST_BOT_TOKEN,
    SMCS_TELEGRAM_CHAT_ID=TEST_CHAT_ID,
)
class NotificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = User.objects.create(username="notify-customer", email="customer@example.test", language="km")
        cls.manager = User.objects.create(username="notify-manager", role=User.Role.MANAGER)
        cls.order = Order.objects.create(
            number="SMCS-TEST-PRIVATE-NOTICE", channel="ONLINE", customer=cls.customer, actor=cls.customer,
            status="CONFIRMED", payment_status="UNPAID", fulfillment_method="PICKUP", payment_method="PICKUP",
            currency="USD", subtotal="20.00", total="20.00", idempotency_key="notify-private-order",
            request_hash="notification test", contact={"phone": "012345678", "name": "Private Shopper"},
        )

    def client_as(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def opt_in(self):
        result = self.client_as(self.customer).patch(PREFERENCES, {"email_enabled": True}, format="json")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json(), {"email_enabled": True, "email_available": True})

    @override_settings(SMCS_TELEGRAM_NOTIFICATIONS_ENABLED=True)
    def test_opt_in_and_staff_routing_are_durable_and_deduplicated(self):
        shopper = self.client_as(self.customer)
        self.assertEqual(shopper.get(PREFERENCES).json(), {"email_enabled": False, "email_available": True})
        with patch("operations.notifications.send_email") as smtp, patch("operations.notifications.send_telegram") as telegram:
            enqueue_order_event(self.order, "PENDING")
            self.opt_in()
            enqueue_order_event(self.order, "CONFIRMED")
            enqueue_order_event(self.order, "CONFIRMED")
        self.assertCountEqual(
            NotificationDelivery.objects.values_list("event", "channel"),
            [("PENDING", Channel.TELEGRAM), ("CONFIRMED", Channel.TELEGRAM), ("CONFIRMED", Channel.EMAIL)],
        )
        self.assertEqual(OrderNotification.objects.count(), 2)
        self.assertNotEqual(OrderEmailPreference.objects.get(user=self.customer).destination_key, self.customer.email)
        smtp.assert_not_called()
        telegram.assert_not_called()

    def test_notification_rows_rollback_with_the_order_transaction(self):
        self.opt_in()
        with self.assertRaises(RuntimeError), transaction.atomic():
            enqueue_order_event(self.order, "CONFIRMED")
            raise RuntimeError("Abort checkout")
        self.assertFalse(OrderNotification.objects.exists())
        self.assertFalse(NotificationDelivery.objects.exists())

    def test_opt_out_before_dispatch_suppresses_delivery(self):
        self.opt_in()
        enqueue_order_event(self.order, "CONFIRMED")
        self.client_as(self.customer).patch(PREFERENCES, {"email_enabled": False}, format="json")
        with patch("operations.notifications.send_email") as send:
            self.assertEqual(deliver_queued_notifications()[State.SUPPRESSED], 1)
        self.assertEqual(NotificationDelivery.objects.get().last_result, "destination_or_consent_changed")
        send.assert_not_called()

    def test_definite_transient_rejections_back_off_and_stop_at_limit(self):
        self.opt_in()
        enqueue_order_event(self.order, "CONFIRMED")
        with patch("operations.notifications.send_email", return_value=DeliveryResult(State.RETRY, "smtp_temporary_rejection")) as send:
            for attempts in range(1, MAX_ATTEMPTS):
                self.assertEqual(deliver_queued_notifications()[State.RETRY], 1)
                pending = NotificationDelivery.objects.get()
                self.assertEqual(pending.attempts, attempts)
                self.assertGreater(pending.available_at, timezone.now())
                self.assertEqual(deliver_queued_notifications()[State.RETRY], 0)
                NotificationDelivery.objects.update(available_at=timezone.now())
            self.assertEqual(deliver_queued_notifications()[State.FAILED], 1)
            self.assertEqual(send.call_count, MAX_ATTEMPTS)
        self.assertEqual(NotificationDelivery.objects.get().last_result, "retry_limit_reached")

    def test_ambiguous_delivery_moves_to_review_without_auto_retry(self):
        self.opt_in()
        enqueue_order_event(self.order, "CONFIRMED")
        with patch("operations.notifications.send_email", return_value=DeliveryResult(State.REVIEW, "smtp_outcome_unknown")) as send:
            self.assertEqual(deliver_queued_notifications()[State.REVIEW], 1)
            self.assertEqual(deliver_queued_notifications()[State.REVIEW], 0)
            self.assertEqual(send.call_count, 1)
        delivery = NotificationDelivery.objects.get()
        self.assertEqual(self.client_as(self.customer).get(DELIVERIES).status_code, 403)
        manager = self.client_as(self.manager)
        response = manager.get(f"{DELIVERIES}?state=REVIEW")
        self.assertEqual(response.json()["results"][0]["state"], "REVIEW")
        self.assertNotIn(self.customer.email, response.content.decode())
        self.assertNotIn("destination_key", response.content.decode())
        resolved = manager.post(f"{DELIVERIES}{delivery.pk}/resolve/", {"outcome": "DELIVERY_CONFIRMED"}, format="json")
        self.assertEqual(resolved.json()["state"], "DELIVERED")
        self.assertTrue(AuditEvent.objects.filter(actor=self.manager, action="notification.resolve").exists())

    def test_stale_claim_requires_review_without_a_new_send(self):
        self.opt_in()
        enqueue_order_event(self.order, "CONFIRMED")
        NotificationDelivery.objects.update(state=State.SENDING, attempts=1, claimed_at=timezone.now() - timedelta(minutes=6))
        with patch("operations.notifications.send_email") as send:
            self.assertEqual(deliver_queued_notifications()[State.REVIEW], 1)
        self.assertEqual(NotificationDelivery.objects.get().last_result, "worker_outcome_unknown")
        send.assert_not_called()

    def test_database_outage_before_transport_retries_abandoned_claim_after_restart(self):
        self.opt_in()
        enqueue_order_event(self.order, "CONFIRMED")
        delivered = DeliveryResult(State.DELIVERED, "smtp_accepted")
        with patch("operations.notifications.send_email", return_value=delivered) as send:
            with patch("operations.notifications._delivery_destination", side_effect=OperationalError("test database unavailable")):
                with self.assertRaisesMessage(CommandError, "Retry after recovery"):
                    call_command("deliver_smcs_notifications", stdout=StringIO())
            job = NotificationDelivery.objects.get()
            self.assertEqual((job.state, job.attempts), (State.CLAIMED, 0))
            send.assert_not_called()
            NotificationDelivery.objects.update(claimed_at=timezone.now() - CLAIM_TIMEOUT - timedelta(seconds=1))
            call_command("deliver_smcs_notifications", stdout=StringIO())
            call_command("deliver_smcs_notifications", stdout=StringIO())
        send.assert_called_once()
        job.refresh_from_db()
        self.assertEqual((job.state, job.attempts), (State.DELIVERED, 1))

    def test_worker_that_lost_its_unstarted_claim_never_sends(self):
        self.opt_in()
        enqueue_order_event(self.order, "CONFIRMED")

        def recover_in_another_worker(job):
            NotificationDelivery.objects.filter(pk=job.pk).update(
                claimed_at=timezone.now() - CLAIM_TIMEOUT - timedelta(seconds=1),
            )
            with patch("operations.notifications._delivery_destination", wraps=_delivery_destination):
                self.assertEqual(deliver_queued_notifications()[State.DELIVERED], 1)
            return _delivery_destination(job)

        delivered = DeliveryResult(State.DELIVERED, "smtp_accepted")
        with (
            patch("operations.notifications.send_email", return_value=delivered) as send,
            patch("operations.notifications._delivery_destination", side_effect=recover_in_another_worker),
        ):
            self.assertEqual(deliver_queued_notifications()[State.DELIVERED], 0)
        send.assert_called_once()
        job = NotificationDelivery.objects.get()
        self.assertEqual((job.state, job.attempts), (State.DELIVERED, 1))

    def test_database_outage_after_accepted_send_requires_review_after_restart(self):
        self.opt_in()
        enqueue_order_event(self.order, "CONFIRMED")
        delivered = DeliveryResult(State.DELIVERED, "smtp_accepted")
        with patch("operations.notifications.send_email", return_value=delivered) as send:
            with patch("operations.notifications._finish", side_effect=OperationalError("test database unavailable")):
                with self.assertRaisesMessage(CommandError, "Retry after recovery"):
                    call_command("deliver_smcs_notifications", stdout=StringIO())
            job = NotificationDelivery.objects.get()
            self.assertEqual((job.state, job.attempts), (State.SENDING, 1))
            self.assertEqual(deliver_queued_notifications()[State.REVIEW], 0)
            NotificationDelivery.objects.update(claimed_at=timezone.now() - CLAIM_TIMEOUT - timedelta(seconds=1))
            self.assertEqual(deliver_queued_notifications()[State.REVIEW], 1)
            self.assertEqual(deliver_queued_notifications()[State.REVIEW], 0)
        send.assert_called_once()
        job.refresh_from_db()
        self.assertEqual((job.state, job.attempts), (State.REVIEW, 1))

    @override_settings(SMCS_TELEGRAM_NOTIFICATIONS_ENABLED=True)
    def test_telegram_rate_limit_defers_other_pending_alerts(self):
        enqueue_order_event(self.order, "PENDING")
        enqueue_order_event(self.order, "CONFIRMED")
        result = DeliveryResult(State.RETRY, "telegram_rate_limited", retry_after=100)
        with patch("operations.notifications.send_telegram", return_value=result) as send:
            self.assertEqual(deliver_queued_notifications()[State.RETRY], 1)
        self.assertTrue(all(row.available_at > timezone.now() + timedelta(seconds=95) for row in NotificationDelivery.objects.all()))
        send.assert_called_once()

    @patch("operations.notifications.get_connection")
    @patch("operations.notifications.EmailMessage.send", autospec=True, return_value=1)
    def test_smtp_copy_and_transport_outcomes(self, send, get_connection):
        result = send_email(self.customer.email, "READY_FOR_PICKUP", "km")
        self.assertEqual((result.state, result.code), (State.DELIVERED, "smtp_accepted"))
        message = send.call_args.args[0]
        self.assertIn("មកទទួល", message.body)
        self.assertNotIn(self.order.number, message.body)
        self.assertNotIn(self.order.contact["phone"], message.body)
        send.side_effect = TimeoutError("timed out")
        self.assertEqual(send_email(self.customer.email, "READY_FOR_PICKUP", "en").state, State.REVIEW)
        send.side_effect = smtplib.SMTPDataError(451, b"temporary refusal")
        self.assertEqual(send_email(self.customer.email, "READY_FOR_PICKUP", "en").state, State.RETRY)
        get_connection.return_value.close.assert_called()

    @patch("operations.notifications.http.client.HTTPSConnection")
    def test_telegram_uses_official_contract_without_order_identifiers(self, make_connection):
        connection = make_connection.return_value
        response = connection.getresponse.return_value
        response.status = 429
        response.read.return_value = b'{"ok":false,"parameters":{"retry_after":75}}'
        result = send_telegram(TEST_CHAT_ID, "PAYMENT_REVIEW")
        self.assertEqual((result.state, result.retry_after), (State.RETRY, 75))
        connection.connect.assert_called_once()
        self.assertEqual(connection.request.call_args.args, ("POST", f"/bot{TEST_BOT_TOKEN}/sendMessage"))
        request = json.loads(connection.request.call_args.kwargs["body"])
        self.assertEqual(request["chat_id"], int(TEST_CHAT_ID))
        self.assertTrue(request["protect_content"])
        self.assertNotIn(self.order.number, request["text"])
        self.assertNotIn(TEST_BOT_TOKEN, request["text"])
        response.status = 200
        response.read.return_value = b'{"ok":true,"result":{"message_id":123}}'
        self.assertEqual(send_telegram(TEST_CHAT_ID, "PAYMENT_REVIEW").state, State.DELIVERED)
        connection.getresponse.side_effect = TimeoutError("timed out")
        self.assertEqual(send_telegram(TEST_CHAT_ID, "PAYMENT_REVIEW").state, State.REVIEW)


@override_settings(SMCS_EMAIL_NOTIFICATIONS_ENABLED=True, SMCS_TELEGRAM_NOTIFICATIONS_ENABLED=False)
class NotificationWorkerOverlapTests(TransactionTestCase):
    def test_second_database_connection_does_not_send_an_inflight_delivery(self):
        customer = User.objects.create(username="overlap-shopper", email="overlap@example.test")
        OrderEmailPreference.objects.create(user=customer, destination_key=destination_key(Channel.EMAIL, customer.email))
        order = Order.objects.create(
            number="SMCS-TEST-OVERLAP", channel="ONLINE", customer=customer, actor=customer,
            fulfillment_method="PICKUP", payment_method="PICKUP", currency="USD", subtotal="20.00", total="20.00",
            idempotency_key="overlap-worker-test", request_hash="notification overlap test",
        )
        enqueue_order_event(order, "CONFIRMED")
        transport_entered = Event()
        allow_completion = Event()

        def stalled_transport(*args):
            transport_entered.set()
            if not allow_completion.wait(timeout=10):
                raise TimeoutError("Test transport did not resume.")
            return DeliveryResult(State.DELIVERED, "smtp_accepted")

        def other_connection():
            close_old_connections()
            try:
                return deliver_queued_notifications()
            finally:
                connections.close_all()

        with (
            ThreadPoolExecutor(max_workers=1) as workers,
            patch("operations.notifications.send_email", side_effect=stalled_transport) as send,
        ):
            first = workers.submit(other_connection)
            try:
                self.assertTrue(transport_entered.wait(timeout=10))
                self.assertEqual(NotificationDelivery.objects.get().state, State.SENDING)
                self.assertEqual(deliver_queued_notifications()[State.DELIVERED], 0)
            finally:
                allow_completion.set()
            self.assertEqual(first.result(timeout=10)[State.DELIVERED], 1)
        send.assert_called_once()
        delivery = NotificationDelivery.objects.get()
        self.assertEqual((delivery.state, delivery.attempts), (State.DELIVERED, 1))
