from datetime import datetime, time, timedelta
from decimal import Decimal

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from operations.models import CourierRemittance
from operations.services import close_shift, open_shift

from .models import AuditEvent, PaymentAttempt, PaymentEvent, PaymentException, RefundRecord, SettlementRecord, User
from .payments import digest
from .services import checkout, record_mock_payment
from .test_commerce import CommerceFixtures


LEDGER = "/api/v1/admin/payments/"
REMIT = "/api/v1/admin/courier-remittances/"
STATEMENT = {"reference": "STMT-168", "amount": "100.00", "currency": "USD", "evidence": "internal-ticket-123"}


@override_settings(DEBUG=True, ENABLE_MOCK_PAYMENTS=True)
class PaymentLedgerTests(CommerceFixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.client.force_authenticate(self.owner)
        self.item = self.variant(12)

    def attempt(self, key="A", *, result="SUCCESS"):
        order, _ = checkout(actor=self.customer, channel="ONLINE",
                            data=self.checkout_data(self.item, method="KHQR_MOCK", key=key))
        if result:
            record_mock_payment(order_id=order.pk, actor=self.owner, data={"outcome": result})
        return order.payment_attempts.get()

    def settle(self, attempt, **kwargs):
        return self.client.post(f"{LEDGER}{attempt.pk}/settlements/", STATEMENT | kwargs, format="json")

    def preview(self, **query):
        response = self.client.get(LEDGER, query)
        self.assertEqual(response.status_code, 200)
        return response.data

    def review(self, issue, evidence="internal-review-587"):
        return self.client.post(f"/api/v1/admin/payment-exceptions/{issue.pk}/acknowledge/",
                                {"evidence": evidence}, format="json")

    def test_capability_required_for_reads_writes_and_review(self):
        attempt = self.attempt(result="TIMEOUT")
        issue = attempt.exceptions.get()
        for user in (self.customer, self.cashier, User.objects.create(username="blocked", role=User.Role.MANAGER,
                                                                    permissions={"manage_payments": False})):
            self.client.force_authenticate(user)
            self.assertEqual(self.client.get(LEDGER).status_code, 403)
            self.assertEqual(self.client.get(f"{LEDGER}{attempt.pk}/").status_code, 403)
            self.assertEqual(self.settle(attempt).status_code, 403)
            self.assertEqual(self.review(issue).status_code, 403)
        self.assertFalse(SettlementRecord.objects.exists())
        self.assertFalse(PaymentException.objects.filter(status="RESOLVED").exists())

    def test_evidence_cannot_confirm_or_close_uncertain_funds(self):
        attempt = self.attempt(result="TIMEOUT")
        self.assertEqual(self.settle(attempt).status_code, 409)
        self.assertEqual(self.review(attempt.exceptions.get()).status_code, 409)
        self.assertEqual(self.preview(scope="open", day="2025-01-01")["open_count"], 1)
        self.assertEqual(self.preview(scope="pending")["results"][0]["id"], attempt.pk)
        self.assertEqual(self.preview()["balances"], [])
        self.assertEqual(self.balance(self.item), (12, 1, 11))
        self.assertEqual(attempt.order.payment_status, "PENDING")

    def test_variance_is_audited_and_replay_safe_without_exposing_payloads(self):
        attempt = self.attempt()
        PaymentEvent.objects.create(attempt=attempt, reference="private", kind="STALE", payload={"sensitive": "never-echo-this"})
        self.assertEqual(self.settle(attempt, amount="99.00").status_code, 201)
        self.assertEqual(self.settle(attempt, amount="99.00").status_code, 200)
        self.assertEqual(self.settle(attempt, amount="99.00", evidence="different").status_code, 409)
        self.assertEqual(self.settle(attempt, reference="other").status_code, 409)
        self.assertEqual(self.settle(self.attempt("B"), amount="99.00").status_code, 409)
        self.assertEqual(SettlementRecord.objects.get().evidence, digest(STATEMENT["evidence"]))
        self.assertEqual(AuditEvent.objects.filter(action="payment.settlement").count(), 1)
        self.assertEqual(self.preview(scope="open")["count"], 1)
        issue = PaymentException.objects.get(kind="SETTLEMENT_MISMATCH")
        self.assertEqual(self.review(issue).status_code, 200)
        self.assertEqual(self.review(issue).status_code, 200)
        self.assertEqual(self.review(issue, "other-proof").status_code, 409)
        self.assertEqual(AuditEvent.objects.filter(action="payment.exception_review").count(), 1)
        self.assertEqual(self.preview(scope="open")["count"], 0)
        detail = self.client.get(f"{LEDGER}{attempt.pk}/")
        self.assertEqual(detail["Cache-Control"], "no-store")
        self.assertTrue(detail.data["exceptions"][0]["evidence_recorded"])
        self.assertEqual(detail.data["settlements"][0]["reference"], STATEMENT["reference"])
        self.assertEqual(detail.data["payment_status"], "PAID")
        for private in [STATEMENT["evidence"], "internal-review-587", "never-echo-this", "012345678", "Test Customer"]:
            self.assertNotIn(private, str(detail.data))
            self.assertFalse(AuditEvent.objects.filter(action__startswith="payment.", details__icontains=private).exists())

    def test_unverified_wrong_currency_invalid_reference_and_duplicate_refund_rows_are_rejected(self):
        attempt = self.attempt()
        self.assertEqual(self.settle(attempt, currency="KHR").status_code, 400)
        self.assertEqual(self.settle(attempt, reference="1234-1234-1234-1234").status_code, 400)
        self.assertEqual(self.settle(attempt, amount="-1").status_code, 400)
        self.assertEqual(self.settle(attempt, evidence="").status_code, 400)
        self.assertEqual(self.settle(attempt, business_date="9999-01-01").status_code, 400)
        self.assertEqual(self.settle(attempt, refund_id=12345).status_code, 404)
        self.assertEqual(self.settle(self.attempt("C", result=None)).status_code, 409)
        self.assertFalse(SettlementRecord.objects.exists())
        refund = RefundRecord.objects.create(
            order=attempt.order, attempt=attempt, amount="24.00", currency="USD", status="FAILED",
            reference="refund-reference", actor=self.owner,
        )
        self.assertEqual(self.settle(attempt, refund_id=refund.pk, amount="24").status_code, 404)
        refund.status, refund.completed_at = "COMPLETED", timezone.now()
        refund.save()
        self.assertEqual(self.settle(attempt, refund_id=refund.pk, amount="24").status_code, 201)
        self.assertEqual(self.settle(attempt, refund_id=refund.pk, amount="24").status_code, 200)
        self.assertEqual(self.settle(attempt, refund_id=refund.pk, amount="24", reference="other").status_code, 409)
        self.assertEqual(self.settle(attempt, reference="incoming-transfer").status_code, 201)
        self.assertEqual(self.preview()["balances"][0], {
            "rail": "GATEWAY", "currency": "USD", "captured": "100.00", "refunded": "24.00",
            "net": "76.00", "recorded": "76.00", "difference": "0.00",
        })

    def test_daily_preview_separates_currencies_and_posting_dates(self):
        first = self.attempt()
        second = self.attempt("B")
        midnight = timezone.make_aware(datetime.combine(timezone.localdate(), time.min))
        yesterday = midnight - timedelta(seconds=1)
        PaymentAttempt.objects.filter(pk=first.pk).update(verified_at=yesterday)
        PaymentAttempt.objects.filter(pk=second.pk).update(verified_at=midnight, amount=400000, currency="KHR")
        self.assertEqual(self.settle(second, amount="400000.50", currency="KHR").status_code, 400)
        self.assertEqual(self.settle(first).status_code, 201)
        today = self.preview()["balances"]
        self.assertEqual([(row["currency"], row["difference"]) for row in today],
                         [("KHR", "-400000.00"), ("USD", "100.00")])
        self.assertEqual(self.preview(day=yesterday.date())["balances"][0]["difference"], "-100.00")
        self.assertEqual(self.preview(scope="all", search=first.order.number)["count"], 1)

    def test_cash_closing_balance_includes_float_and_is_not_a_provider_receipt(self):
        open_shift(self.cashier, "TILL-1", "USD", Decimal("40.00"))
        order, _ = checkout(actor=self.cashier, channel="POS", data=self.checkout_data(self.item, method="CASH"))
        self.assertEqual(self.settle(order.payment_attempts.get()).status_code, 400)
        close_shift(self.cashier, Decimal("137"))
        report = self.preview()
        self.assertEqual(report["shifts"][0]["discrepancy"], "-3.00")
        self.assertEqual(report["shifts"][0]["expected_count"], "140.00")
        self.assertEqual(report["balances"][0]["rail"], "CASH")
        self.assertIsNone(report["balances"][0]["difference"])

    def test_cod_requires_collection_and_counts_the_courier_once_across_both_routes(self):
        order, _ = checkout(actor=self.customer, channel="ONLINE",
                            data=self.deliver(self.checkout_data(self.item, method="COD")))
        payload = {"order_id": order.pk, "reference": "courier-771", "amount": "101.50"}
        self.assertEqual(self.client.post(REMIT, payload).status_code, 400)
        self.action(order, "advance", target_status="PROCESSING")
        self.action(order, "advance", target_status="SHIPPED")
        self.action(order, "collect", evidence="collection-46")
        self.assertEqual(self.preview()["balances"][0]["difference"], "-101.50")
        self.assertEqual(self.client.post(REMIT, payload).status_code, 201)
        self.assertEqual(self.client.post(REMIT, payload).status_code, 200)
        self.assertEqual(self.settle(order.payment_attempts.get()).status_code, 409)
        self.assertEqual(CourierRemittance.objects.count(), 1)
        self.assertEqual(SettlementRecord.objects.get().kind, "REMITTANCE")
        self.assertEqual(self.preview()["balances"][0]["difference"], "0.00")
