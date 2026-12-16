from dataclasses import FrozenInstanceError, replace
from decimal import Decimal

from django.test import TestCase, override_settings

from .gateways import Gateway, GatewayError, InvalidEvent, MockGateway, PaymentRequest, RefundRequest
from .models import MockTransaction


@override_settings(DEBUG=True, SMCS_ENVIRONMENT="test", ENABLE_MOCK_PAYMENTS=True, SMCS_ENABLE_MOCK_PAYMENTS=True)
class MockGatewayTests(TestCase):
    def setUp(self):
        self.gateway = MockGateway()
        self.request = PaymentRequest("mock-7", Decimal("12.50"), "USD")
        self.reference = self.request.reference
        self.pending = self.gateway.create_payment(self.request)
        self.refund = RefundRequest(self.reference, Decimal("2.50"), "USD", "private-note@example.test")

    def test_contract_retries_create_without_overwriting_an_existing_charge(self):
        gateway: Gateway = self.gateway
        self.assertTrue(gateway.capabilities.simulated)
        self.assertTrue(gateway.capabilities.refunds)
        self.assertEqual(gateway.capabilities.currencies, {"USD", "KHR"})
        self.assertFalse(gateway.capabilities.mobile_handoff)
        self.assertEqual(self.pending.status, "PENDING")
        with self.assertRaises(FrozenInstanceError):
            self.pending.status = "SUCCESS"
        self.assertEqual(gateway.create_payment(self.request), self.pending)
        self.gateway.simulate(self.reference, "SUCCESS")
        self.assertEqual(MockGateway().create_payment(self.request).status, "SUCCESS")
        with self.assertRaises(GatewayError):
            gateway.create_payment(replace(self.request, amount=Decimal("10.00")))
        self.assertEqual(MockTransaction.objects.count(), 1)

    def test_invalid_money_and_non_mock_merchant_never_reach_the_ledger(self):
        changes = (
            {"amount": Decimal("0")}, {"amount": Decimal("-2")}, {"amount": Decimal("NaN")},
            {"amount": Decimal("1.005")}, {"amount": 12.5}, {"currency": "KHR"}, {"currency": "EUR"},
            {"merchant": "not-a-demo-merchant"},
        )
        for change in changes:
            with self.subTest(change=change), self.assertRaises(GatewayError):
                self.gateway.create_payment(replace(self.request, reference="mock-invalid", **change))
        request = PaymentRequest("mock-khr", Decimal("5000.00"), "KHR")
        self.assertEqual(self.gateway.create_payment(request).amount, request.amount)
        self.assertFalse(MockTransaction.objects.filter(reference="mock-invalid").exists())

    def test_invalid_event_has_no_effect_and_duplicate_replays_identical_signed_bytes(self):
        envelope = self.gateway.simulate(self.reference, "FAILED", event_id="a" * 64)
        self.assertEqual(self.gateway.simulate(self.reference, "DUPLICATE", event_id="b" * 64), envelope)
        receipt = self.gateway.authenticate_event(envelope)
        self.assertEqual(receipt.event_id, "a" * 64)
        self.assertEqual(receipt.status, "FAILED")
        for invalid in (b"", b"SUCCESS", b"\xff", b"x" * 1025, envelope[:-1], envelope.replace(b"FAILED", b"SUCCESS")):
            with self.subTest(size=len(invalid)), self.assertRaises(InvalidEvent):
                self.gateway.authenticate_event(invalid)
        self.assertEqual(MockGateway().verify_status(self.reference), receipt)

    def test_timeout_stays_uncertain_until_an_independent_query_can_succeed(self):
        self.assertEqual(self.gateway.normalize_status("UNRECOGNIZED"), "UNKNOWN")
        with self.assertRaises(GatewayError):
            self.gateway.verify_status("unknown-reference")
        notification = self.gateway.simulate(self.reference, "TIMEOUT")
        self.assertEqual(self.gateway.authenticate_event(notification).status, "UNKNOWN")
        with self.assertRaises(TimeoutError):
            MockGateway().verify_status(self.reference)
        self.gateway.simulate(self.reference, "PENDING")
        self.assertEqual(self.gateway.verify_status(self.reference).status, "PENDING")

    def test_event_ids_cannot_change_outcome_or_restore_an_earlier_state(self):
        first = self.gateway.simulate(self.reference, "PENDING", event_id="a" * 64)
        self.gateway.simulate(self.reference, "TIMEOUT", event_id="b" * 64)
        with self.assertRaises(GatewayError):
            MockGateway().simulate(self.reference, "SUCCESS", event_id="a" * 64)
        self.assertEqual(MockGateway().simulate(self.reference, "PENDING", event_id="a" * 64), first)
        self.assertEqual(MockGateway().simulate(self.reference, "DUPLICATE"), first)
        with self.assertRaises(TimeoutError):
            self.gateway.verify_status(self.reference)
        with self.assertRaises(GatewayError):
            self.gateway.simulate(self.reference, "SUCCESS", event_id="private-note@example.test")
        self.assertNotIn("private-note", str(MockTransaction.objects.get().events))

    def test_mismatches_persist_in_verification_until_corrected(self):
        for field in ("amount", "merchant", "currency", "reference"):
            with self.subTest(field=field):
                envelope = self.gateway.simulate(self.reference, "MISMATCH_" + field.upper())
                receipt = MockGateway().verify_status(self.reference)
                self.assertEqual(self.gateway.authenticate_event(envelope), receipt)
                self.assertEqual(receipt.status, "SUCCESS")
                self.assertNotEqual(getattr(receipt, field), getattr(self.request, field))
                with self.assertRaises(GatewayError):
                    self.gateway.refund(self.refund)
                self.gateway.simulate(self.reference, "PENDING")
                corrected = self.gateway.verify_status(self.reference)
                self.assertEqual(getattr(corrected, field), getattr(self.request, field))

    def test_expiry_can_be_followed_by_late_success_but_a_stale_failure_cannot_reverse_it(self):
        expired = self.gateway.simulate(self.reference, "EXPIRED")
        self.assertEqual(self.gateway.verify_status(self.reference).status, "EXPIRED")
        late = self.gateway.simulate(self.reference, "LATE")
        captured = self.gateway.authenticate_event(late)
        self.assertEqual(captured.status, "SUCCESS")
        self.assertEqual(self.gateway.authenticate_event(expired).status, "EXPIRED")
        failed = self.gateway.simulate(self.reference, "FAILED")
        self.assertEqual(self.gateway.authenticate_event(failed).status, "FAILED")
        self.assertEqual(MockGateway().simulate(self.reference, "DUPLICATE"), failed)
        self.assertEqual(MockGateway().verify_status(self.reference), captured)

    def test_refund_retry_is_durable_redacted_and_capped_per_charge(self):
        with self.assertRaises(GatewayError):
            self.gateway.refund(self.refund)
        self.gateway.simulate(self.reference, "SUCCESS")
        first = self.gateway.refund(self.refund)
        self.assertEqual(first.status, "SUCCESS")
        self.assertEqual(MockGateway().refund(self.refund, fail=True), first)
        with self.assertRaises(GatewayError):
            self.gateway.refund(replace(self.refund, amount=Decimal("1.00")))
        with self.assertRaises(GatewayError):
            self.gateway.refund(replace(self.refund, currency="KHR", amount=Decimal("2")))
        rest = replace(self.refund, refund_id="second", amount=Decimal("10.00"))
        self.assertEqual(self.gateway.refund(rest).status, "SUCCESS")
        with self.assertRaises(GatewayError):
            self.gateway.refund(replace(self.refund, refund_id="third"))
        refunds = MockTransaction.objects.get().refunds
        self.assertEqual(len(refunds), 2)
        self.assertNotIn(self.refund.refund_id, str(refunds))
        self.assertNotIn("second", str(refunds))

    def test_failed_refund_replays_failure_and_consumes_no_balance(self):
        self.gateway.simulate(self.reference, "SUCCESS")
        failed = self.gateway.refund(self.refund, fail=True)
        self.assertEqual(failed.status, "FAILED")
        self.assertEqual(MockGateway().refund(self.refund), failed)
        full = replace(self.refund, amount=self.request.amount, refund_id="retry")
        self.assertEqual(self.gateway.refund(full).status, "SUCCESS")

    def test_disabled_after_instantiation_blocks_every_operation(self):
        envelope = self.gateway.simulate(self.reference, "SUCCESS")
        for switch in (
            {"DEBUG": False}, {"SMCS_ENABLE_MOCK_PAYMENTS": False}, {"ENABLE_MOCK_PAYMENTS": False},
            {"SMCS_ENVIRONMENT": "production"}, {"SMCS_ENVIRONMENT": "staging"}, {"SMCS_ENVIRONMENT": "unknown"},
        ):
            with self.subTest(switch=switch), override_settings(**switch), self.assertNumQueries(0):
                for operation, args in (
                    (self.gateway.create_payment, (self.request,)),
                    (self.gateway.simulate, (self.reference, "SUCCESS")),
                    (self.gateway.authenticate_event, (envelope,)),
                    (self.gateway.verify_status, (self.reference,)),
                    (self.gateway.refund, (self.refund,)),
                ):
                    with self.assertRaises(GatewayError):
                        operation(*args)
