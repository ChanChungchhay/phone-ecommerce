from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.db import close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from operations.reports import sales_report

from .gateways import InvalidEvent, MockGateway
from .models import (
    AppendOnlyError, AuditEvent, MockTransaction, Order, PaymentAttempt, PaymentEvent, PaymentException, PaymentIntent,
    PaymentJob, RefundRecord, StockMovement, User,
)
from .payment_jobs import MAX_TRIES, drain, run_job
from .payments import digest, ingest_event, resolve, retry, simulate
from .services import Conflict, checkout, expire_due_orders, order_action
from .test_commerce import CommerceFixtures


class PaymentFixtures(CommerceFixtures):
    def setUp(self):
        super().setUp()
        self.item = self.variant(10, serialized=True)
        self.data = self.checkout_data(self.item, method="KHQR_MOCK")
        self.order, _ = checkout(actor=self.customer, data=self.data, channel="ONLINE")
        self.attempt = self.order.payment_attempts.get()
        self.reference = self.attempt.provider_reference
        self.gateway = MockGateway()

    def outcome(self, name, **kwargs):
        return simulate(self.order.pk, self.owner, {"outcome": name, "attempt_id": self.attempt.pk, **kwargs})

    def refund(self, reference="refund-1", **kwargs):
        return self.action(self.order, "refund", amount=Decimal("100.00"), reference=reference,
                           evidence="simulated approval reference", **kwargs)

    def due(self, **fields):
        PaymentJob.objects.exclude(state="DONE").update(due_at=timezone.now() - timedelta(seconds=1), **fields)


@override_settings(DEBUG=True, ENABLE_MOCK_PAYMENTS=True, SMCS_ENABLE_MOCK_PAYMENTS=True)
class PaymentCoreTests(PaymentFixtures, TestCase):
    def test_checkout_replay_initializes_one_intent_attempt_and_reservation(self):
        order, created = checkout(actor=self.customer, data=self.data, channel="ONLINE")
        self.assertFalse(created)
        self.assertEqual(PaymentIntent.objects.count(), 1)
        intent = order.payment_intent
        self.assertEqual((intent.reservation_reference, intent.method, intent.amount, intent.currency),
                         (order.number, "KHQR_MOCK", Decimal("100.00"), "USD"))
        self.assertEqual((Order.objects.count(), PaymentAttempt.objects.count(), MockTransaction.objects.count()), (1, 1, 1))
        self.assertEqual(self.balance(self.item), (10, 1, 9))
        self.assertEqual(PaymentJob.objects.get().kind, "VERIFY")
        for method in ("PICKUP", "COD"):
            data = self.checkout_data(self.item, method=method, key=method)
            order, _ = checkout(actor=self.customer, data=self.deliver(data) if method == "COD" else data, channel="ONLINE")
            self.assertEqual((order.payment_intent.method, order.payment_status, order.payment_attempts.count()),
                             (method, "UNPAID", 0))

    def test_invalid_callback_cannot_record_payment_and_signed_event_is_not_proof(self):
        envelope = self.gateway.simulate(self.reference, "PENDING")
        with self.assertRaises(InvalidEvent):
            ingest_event(self.attempt.pk, envelope + b"x")
        self.assertFalse(PaymentEvent.objects.exists())
        pending = self.gateway.verify_status(self.reference)
        signed = self.gateway.simulate(self.reference, "SUCCESS")
        with patch.object(MockGateway, "verify_status", return_value=pending):
            self.assertEqual(ingest_event(self.attempt.pk, signed).payment_status, "PENDING")
        self.due()
        self.assertEqual(drain(10), 1)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, "PAID")
        self.assertEqual(self.balance(self.item), (10, 1, 9))

    def test_mismatched_notification_or_independent_receipt_holds_stock(self):
        for field, value in (("amount", Decimal("999.00")), ("merchant", "unknown"),
                             ("reference", "wrong"), ("currency", "KHR")):
            with self.subTest(field=field):
                self.outcome(f"MISMATCH_{field.upper()}")
                self.assertEqual(self.attempt.events.latest("pk").kind, "MISMATCH")
                envelope = self.gateway.simulate(self.reference, "PENDING", event_id=digest("callback:" + field))
                receipt = replace(self.gateway.verify_status(self.reference), status="SUCCESS", **{field: value})
                with patch.object(MockGateway, "verify_status", return_value=receipt):
                    order = ingest_event(self.attempt.pk, envelope)
                self.assertEqual(order.payment_status, "PENDING")
                self.assertEqual(self.attempt.events.latest("pk").kind, "MISMATCH")
        self.assertEqual(self.attempt.exceptions.filter(status="OPEN").count(), 8)
        self.assertEqual(self.outcome("SUCCESS").payment_status, "PAID")
        self.assertFalse(PaymentException.objects.filter(status="OPEN").exists())
        self.assertEqual(self.balance(self.item), (10, 1, 9))

    def test_callback_replay_and_out_of_order_notifications_do_not_duplicate_sales(self):
        for scenario in ("PENDING", "SUCCESS", "DUPLICATE", "SUCCESS", "FAILED", "EXPIRED", "TIMEOUT"):
            order = self.outcome(scenario)
        self.assertEqual((order.status, order.payment_status), ("CONFIRMED", "PAID"))
        self.assertEqual(PaymentEvent.objects.filter(kind="SUCCESS").count(), 1)
        self.assertEqual(order.payment_attempts.count(), 1)
        self.assertEqual(order.status_changes.filter(to_status="PAID").count(), 1)
        self.assertEqual(StockMovement.objects.count(), 1)
        self.assertEqual(self.balance(self.item), (10, 1, 9))
        self.assertEqual(AuditEvent.objects.filter(action="payment.mock").count(), PaymentEvent.objects.count())
        with self.assertRaises(Conflict):
            self.outcome("FAILED", event_reference="SUCCESS")

    def test_timeout_backoff_lease_recovery_and_approved_manual_exception(self):
        self.outcome("TIMEOUT")
        self.assertEqual(self.attempt.exceptions.get().kind, "TIMEOUT")
        self.due(state="RUNNING", lease="lost")
        call_command("reconcile_payments", limit=1, stdout=StringIO())
        job = PaymentJob.objects.get()
        self.assertEqual((job.state, job.tries, job.lease), ("READY", 2, ""))
        self.assertGreater(job.due_at, timezone.now() + timedelta(seconds=25))
        self.assertEqual(drain(1), 0)
        self.due(tries=MAX_TRIES - 1)
        drain(1)
        self.assertEqual(PaymentJob.objects.get().state, "REVIEW")
        self.assertTrue(PaymentException.objects.filter(kind="UNRESOLVED", status="OPEN").exists())
        Order.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(expire_due_orders(), 0)
        self.assertEqual(self.balance(self.item), (10, 1, 9))
        data = dict(attempt_id=self.attempt.pk, resolution="UNPAID", evidence="independent check 443", reference="r1")
        with self.assertRaises(PermissionDenied):
            resolve(self.order.pk, self.cashier, data)
        for _ in range(2):
            resolved = resolve(self.order.pk, self.owner, data)
        self.assertEqual(resolved.status, "CANCELLED")
        self.assertEqual(self.balance(self.item), (10, 0, 10))
        self.assertEqual(StockMovement.objects.filter(kind="RELEASE").count(), 1)
        self.assertNotIn(data["evidence"], str(list(PaymentEvent.objects.values_list("payload", flat=True))))

    def test_pending_at_expiry_needs_provider_finality_and_late_capture_never_reopens_order(self):
        Order.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.due()
        drain(1)
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.status, "REVIEW")
        self.assertEqual(expire_due_orders(), 0)
        order = self.outcome("EXPIRED")
        self.assertEqual((order.status, order.payment_status), ("CANCELLED", "EXPIRED"))
        order = self.outcome("SUCCESS")
        self.assertEqual((order.status, order.payment_status), ("CANCELLED", "EXPIRED"))
        self.assertTrue(self.attempt.exceptions.filter(kind="LATE", status="OPEN").exists())
        self.assertEqual(self.balance(self.item), (10, 0, 10))
        self.assertFalse(StockMovement.objects.filter(kind="SALE").exists())

    def test_manual_unpaid_cannot_overrule_a_success_awaiting_ingestion(self):
        self.outcome("TIMEOUT")
        self.gateway.simulate(self.reference, "SUCCESS")
        with self.assertRaises(Conflict):
            resolve(self.order.pk, self.owner, dict(attempt_id=self.attempt.pk, resolution="UNPAID",
                                                    evidence="approval", reference="case"))
        self.due()
        drain(1)
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, "PAID")

    def test_double_charge_requires_separate_refund_and_does_not_reverse_first_payment(self):
        self.outcome("SUCCESS")
        for _ in range(2):
            order = self.outcome("DOUBLE_CHARGE", event_reference="second")
        self.assertEqual((order.payment_status, order.payment_attempts.count()), ("PAID", 2))
        extra = order.payment_attempts.get(status="REVIEW")
        self.assertEqual(extra.exceptions.get().kind, "DOUBLE_CHARGE")
        self.assertIsNotNone(extra.verified_at)
        data = dict(attempt_id=extra.pk, resolution="REFUNDED", reference="case", evidence="approval")
        for _ in range(2):
            resolved = resolve(order.pk, self.owner, data)
        self.assertEqual((resolved.status, resolved.payment_status), ("CONFIRMED", "PAID"))
        self.assertEqual(RefundRecord.objects.get().attempt_id, extra.pk)
        self.assertEqual(self.balance(self.item), (10, 1, 9))
        self.assertFalse(PaymentException.objects.filter(status="OPEN").exists())
        client = APIClient()
        client.force_authenticate(self.customer)
        detail = client.get(f"/api/v1/orders/{order.pk}/")
        self.assertIn("no-store", detail["Cache-Control"])
        self.assertEqual(detail.data["payment_balances"], [
            {"currency": "USD", "captured": "200.00", "refunded": "100.00", "net": "100.00"},
        ])
        today = timezone.localdate()
        report = sales_report({"start": today, "end": today, "group": "day"})
        self.assertEqual((report[0]["refunds"], report[0]["net_sales"]), ("0.00", "0.00"))

    def test_payment_snapshots_and_receipt_history_cannot_be_overwritten(self):
        self.outcome("SUCCESS")
        with self.assertRaises(AppendOnlyError):
            PaymentEvent.objects.all().update(kind="FAILED")
        with self.assertRaises(AppendOnlyError):
            self.order.payment_intent.delete()
        event = self.attempt.events.get()
        event.amount = Decimal("10.00")
        with self.assertRaises(AppendOnlyError):
            event.save()

    def test_partial_refund_is_limited_to_the_accepted_return(self):
        self.outcome("SUCCESS")
        self.action(self.order, "advance", target_status="PROCESSING")
        self.action(self.order, "advance", target_status="READY_FOR_PICKUP")
        self.action(self.order, "fulfill", pickup_code=self.order.pickup_code)
        line = self.order.lines.get()
        self.action(self.order, "return", line_id=line.pk, quantity=1, unit_id=line.sold_units.get().pk,
                    disposition="QUARANTINE", reason="Inspection", reference="return-1")
        returned = self.order.returns.get()
        self.action(self.order, "refund", return_id=returned.pk, amount=Decimal("40.00"),
                    reference="first-part", evidence="demo-1")
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, "PARTIALLY_REFUNDED")
        with self.assertRaises(Conflict):
            self.action(self.order, "refund", return_id=returned.pk, amount=Decimal("60.01"),
                        reference="too-much", evidence="demo-2")
        self.action(self.order, "refund", return_id=returned.pk, amount=Decimal("60.00"),
                    reference="remainder", evidence="demo-3")
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_status, "REFUNDED")
        self.assertEqual(self.balance(self.item), (9, 0, 9))

    def test_declined_refund_is_not_counted_replay_does_not_send_it_again(self):
        self.outcome("SUCCESS")
        self.action(self.order, "cancel")
        for _ in range(2):
            order = self.refund(mock_refund_failure=True)
        self.assertEqual(order.payment_status, "REFUND_DUE")
        self.assertEqual(RefundRecord.objects.get().status, "FAILED")
        self.assertEqual(PaymentException.objects.get().kind, "REFUND_FAILED")
        for _ in range(2):
            order = self.refund("approved-second-request")
        self.assertEqual(order.payment_status, "REFUNDED")
        self.assertEqual(RefundRecord.objects.filter(status="COMPLETED").count(), 1)
        self.assertEqual(len(MockTransaction.objects.get().refunds), 2)

    def test_refund_requires_a_cancelled_order_or_an_accepted_return(self):
        self.outcome("SUCCESS")
        with self.assertRaises(Conflict):
            self.refund()
        self.assertFalse(RefundRecord.objects.exists())
        self.assertEqual(self.balance(self.item), (10, 1, 9))

    def test_exhausted_refund_can_be_rechecked_without_another_request(self):
        self.outcome("SUCCESS")
        self.action(self.order, "cancel")
        with patch.object(MockGateway, "refund", side_effect=TimeoutError):
            self.refund(mock_refund_failure=True)
            self.due(tries=MAX_TRIES - 1)
            drain(1)
        job = PaymentJob.objects.get(kind="REFUND")
        self.assertEqual(job.state, "REVIEW")
        call_command("reconcile_payments", resume=job.pk, stdout=StringIO())
        self.assertEqual(RefundRecord.objects.get().status, "FAILED")
        self.assertEqual(PaymentException.objects.get(kind="REFUND_UNKNOWN").status, "RESOLVED")
        self.assertEqual(PaymentException.objects.get(kind="REFUND_FAILED").status, "OPEN")
        self.assertEqual(len(MockTransaction.objects.get().refunds), 1)
        with self.assertRaises(CommandError):
            call_command("reconcile_payments", resume=job.pk, stdout=StringIO())

    def test_contradictory_final_receipts_keep_the_reservation(self):
        Order.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
        envelope = self.gateway.simulate(self.reference, "SUCCESS")
        expired = replace(self.gateway.verify_status(self.reference), status="EXPIRED")
        with patch.object(MockGateway, "verify_status", return_value=expired):
            order = ingest_event(self.attempt.pk, envelope)
        self.assertEqual(order.payment_status, "PENDING")
        self.assertEqual(self.attempt.exceptions.get().kind, "MISMATCH")
        self.assertEqual(self.balance(self.item), (10, 1, 9))

    def test_repeat_extra_charge_simulation_without_an_attempt_id(self):
        self.outcome("SUCCESS")
        for _ in range(2):
            simulate(self.order.pk, self.owner, {"outcome": "DOUBLE_CHARGE", "event_reference": "extra-charge"})
        self.assertEqual(self.order.payment_attempts.count(), 2)
        self.assertEqual(PaymentException.objects.filter(kind="DOUBLE_CHARGE").count(), 1)

    def test_lost_refund_response_reuses_provider_key_and_preserves_balance(self):
        self.outcome("SUCCESS")
        self.action(self.order, "cancel")
        refund = self.gateway.refund

        def lose_response(request):
            refund(request)
            raise TimeoutError

        with patch.object(MockGateway, "refund", side_effect=lose_response):
            self.refund()
        self.assertEqual(RefundRecord.objects.get().status, "PENDING")
        self.assertEqual(PaymentException.objects.get().kind, "REFUND_UNKNOWN")
        with self.assertRaises(Conflict):
            self.refund("different")
        self.due()
        drain(10)
        self.assertEqual(RefundRecord.objects.get().status, "COMPLETED")
        self.assertEqual(len(MockTransaction.objects.get().refunds), 1)
        self.assertFalse(PaymentException.objects.filter(status="OPEN").exists())

    def test_retry_bound_to_current_attempt_and_idempotency_key(self):
        self.outcome("FAILED")
        url = f"/api/v1/orders/{self.order.pk}/payments/retry/"
        client = APIClient()
        client.force_authenticate(self.customer)
        body = {"attempt_id": self.attempt.pk, "idempotency_key": "request-1"}
        for _ in range(2):
            response = client.post(url, body, format="json")
            self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["payment_status"], "PENDING")
        self.assertFalse(response.data["can_retry_payment"])
        last = self.order.payment_attempts.latest("pk")
        self.assertEqual(last.retry_of_id, self.attempt.pk)
        simulate(self.order.pk, self.owner, {"outcome": "EXPIRED", "attempt_id": last.pk})
        self.assertEqual(client.post(url, body, format="json").status_code, 200)
        self.assertEqual(client.post(url, {**body, "attempt_id": last.pk}, format="json").status_code, 409)
        self.assertEqual(client.post(url, {**body, "idempotency_key": "another"}, format="json").status_code, 409)
        self.assertEqual(PaymentAttempt.objects.count(), 2)
        self.assertEqual(self.balance(self.item), (10, 1, 9))

    def test_client_claims_and_production_settings_cannot_confirm_payments(self):
        client = APIClient()
        path = "/api/v1/payments/mock/confirm/"
        data = {"outcome": "SUCCESS", "order_id": self.order.pk}
        for actor in (self.customer, self.cashier):
            client.force_authenticate(actor)
            self.assertEqual(client.post(path, data, format="json").status_code, 403)
            with self.assertRaises(PermissionDenied):
                simulate(self.order.pk, actor, data)
        client.force_authenticate(self.owner)
        self.assertEqual(client.post(path, {**data, "amount": "100.00"}, format="json").status_code, 400)
        for env in ("production", "staging", "unknown"):
            with override_settings(SMCS_ENVIRONMENT=env, DEBUG=True, SMCS_ENABLE_MOCK_PAYMENTS=True, ENABLE_MOCK_PAYMENTS=True):
                self.assertEqual(client.post(path, data, format="json").status_code, 403)
                self.assertFalse(client.get("/api/v1/capabilities/").data["mock_khqr_enabled"])
                with self.assertRaises(CommandError):
                    call_command("reconcile_payments")
                with self.assertRaises(PermissionDenied):
                    retry(self.order.pk, self.customer, {})
        self.assertFalse(PaymentEvent.objects.exists())



@override_settings(DEBUG=True, ENABLE_MOCK_PAYMENTS=True, SMCS_ENABLE_MOCK_PAYMENTS=True)
class PaymentBoundaryTests(CommerceFixtures, TransactionTestCase):
    def test_create_timeout_is_outside_locks_and_recovery_queries_same_transaction(self):
        data = self.checkout_data(self.variant(1), method="KHQR_MOCK")
        gateway = MockGateway()
        create = gateway.create_payment

        def accept_then_timeout(request):
            self.assertFalse(connection.in_atomic_block)
            self.assertEqual(PaymentAttempt.objects.get().provider_reference, request.reference)
            self.assertEqual(PaymentJob.objects.get().state, "RUNNING")
            create(request)
            raise TimeoutError

        with patch.object(MockGateway, "create_payment", side_effect=accept_then_timeout) as create_call:
            order, _ = checkout(actor=self.customer, data=data, channel="ONLINE")
            self.assertEqual(order.payment_attempts.get().status, "REVIEW")
            gateway.simulate(order.payment_attempts.get().provider_reference, "SUCCESS")
            PaymentJob.objects.update(due_at=timezone.now())
            drain(5)
            self.assertEqual(create_call.call_count, 1)
        order.refresh_from_db()
        self.assertEqual((order.payment_status, order.payment_attempts.count()), ("PAID", 1))

    @skipUnless(connection.vendor == "mysql", "Requires independent InnoDB row locks")
    def test_simultaneous_workers_only_lease_one_check(self):
        data = self.checkout_data(self.variant(1), method="KHQR_MOCK")
        checkout(actor=self.customer, data=data, channel="ONLINE")
        job = PaymentJob.objects.get()
        PaymentJob.objects.filter(pk=job.pk).update(due_at=timezone.now())
        barrier = Barrier(2, timeout=10)

        def run():
            close_old_connections()
            try:
                barrier.wait()
                return run_job(job.pk)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(run) for _ in range(2)]
            self.assertCountEqual([f.result(timeout=20) for f in futures], [True, False])
        job.refresh_from_db()
        self.assertEqual((job.tries, job.state), (2, "READY"))

    @skipUnless(connection.vendor == "mysql", "Requires independent InnoDB row locks")
    def test_simultaneous_verified_callbacks_and_refund_replays(self):
        data = self.checkout_data(self.variant(1), method="KHQR_MOCK")
        order, _ = checkout(actor=self.customer, data=data, channel="ONLINE")
        attempt = order.payment_attempts.get()
        envelope = MockGateway().simulate(attempt.provider_reference, "SUCCESS")

        def concurrent(operation):
            barrier = Barrier(2, timeout=10)

            def run():
                close_old_connections()
                try:
                    actor = User.objects.get(pk=self.owner.pk)
                    barrier.wait()
                    operation(actor)
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=2) as pool:
                for future in [pool.submit(run) for _ in range(2)]:
                    future.result(timeout=20)

        concurrent(lambda actor: ingest_event(attempt.pk, envelope, actor=actor))
        self.assertEqual(PaymentEvent.objects.filter(kind="SUCCESS").count(), 1)
        self.assertEqual(StockMovement.objects.count(), 1)
        self.action(order, "cancel")
        concurrent(lambda actor: order_action(order_id=order.pk, actor=actor, action="refund", data={
            "amount": Decimal("100.00"), "evidence": "reference", "reference": "same",
        }))
        self.assertEqual(RefundRecord.objects.get().status, "COMPLETED")
        self.assertEqual(len(MockTransaction.objects.get().refunds), 1)
