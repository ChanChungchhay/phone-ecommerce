"""ABA PayWay adapter contract tests (Phase 10). No network: a fake transport answers with the documented shapes.

The merchant ID, key and template below are test placeholders, not credentials. Real sandbox runs live in
test_payway_sandbox.py and are skipped until the owner supplies sandbox credentials.
"""

import base64
import hashlib
import hmac
import json
import struct
import urllib.error
import zlib
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from . import payway
from .gateways import GatewayError, InvalidEvent, PaymentRequest, ProviderRejected, gateway_for
from .models import AuditEvent, Order, PaymentAttempt, PaymentEvent, PaymentHandoff, PaymentJob, RefundRecord, User
from .payment_jobs import MAX_TRIES, drain
from .payments import resolve, retry
from .payway import CHECK_TRANSACTION, CLOSE_TRANSACTION, GENERATE_QR, HOSTS, PayWayGateway, ProviderUnavailable
from .services import Conflict, checkout, expire_due_orders
from .test_commerce import CommerceFixtures

MERCHANT = "TESTMERCHANT"
KEY = "test-only-not-a-credential"
TEMPLATE = "TEST_TEMPLATE"
CALLBACK = "https://shop.example.test/api/v1/payments/payway/callback/"
PAYWAY = {
    "SMCS_ENVIRONMENT": "test", "SMCS_PAYWAY_ENABLED": True, "SMCS_PAYWAY_ENVIRONMENT": "sandbox",
    "SMCS_PAYWAY_LIVE_APPROVED": False, "SMCS_PAYWAY_MERCHANT_ID": MERCHANT, "SMCS_PAYWAY_API_KEY": KEY,
    "SMCS_PAYWAY_QR_TEMPLATE": TEMPLATE, "SMCS_PAYWAY_CALLBACK_URL": CALLBACK, "SMCS_PAYWAY_CALLBACK_SECRET": "",
    "SMCS_PAYWAY_TIMEOUT_SECONDS": 10, "SMCS_ENABLE_MOCK_PAYMENTS": False, "ENABLE_MOCK_PAYMENTS": False,
}
# The check-transaction-2 success example, exactly as published on the "Check transaction" page.
DOC_APPROVED = (
    '{"data":{"payment_status_code":0,"total_amount":0.1,"original_amount":0.1,"refund_amount":0,'
    '"discount_amount":0,"payment_amount":0.1,"payment_currency":"USD","apv":"753786","payment_status":"APPROVED",'
    '"transaction_date":"2025-02-13 13: 55: 25"},"status":{"code":"00","message":"Success!","tran_id":"17394277693"}}'
)
# The documented 403 reply to a wrong hash on the same page.
DOC_WRONG_HASH = '{"status":{"code":5,"message":"wrong hash","tran_id":"TRX0001"}}'
QR_STRING = "00020101021230510016abaakhppxxx@abaa0115TESTFIXTUREONLY52045999530384054061.005802KH6304ABCD"


def tiny_png():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    header = struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"\x00\x00")) + chunk(b"IEND", b"")


PNG = tiny_png()


def decoded(text):
    return json.loads(text, parse_float=Decimal)


class FakePayWay:
    """Stands in for urllib: records each call and answers like the documentation shows."""

    def __init__(self):
        self.calls = []
        self.queued = {GENERATE_QR: [], CHECK_TRANSACTION: [], CLOSE_TRANSACTION: []}
        self.state, self.amount, self.currency, self.discount = "PENDING", Decimal("100.00"), "USD", Decimal(0)

    def __call__(self, url, body, timeout):
        assert url.startswith(HOSTS["sandbox"]), url
        path = url[len(HOSTS["sandbox"]):]
        self.calls.append((path, body, timeout))
        reply = self.queued[path].pop(0) if self.queued[path] else getattr(self, "reply_" + path.rsplit("/", 1)[1].replace("-", "_"))(body)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def paths(self):
        return [path.rsplit("/", 1)[1] for path, _, _ in self.calls]

    def reply_generate_qr(self, body):
        return 200, {
            "qrString": QR_STRING, "qrImage": "data:image/png;base64," + base64.b64encode(PNG).decode(),
            "abapay_deeplink": "abamobilebank://ababank.com?type=payway&qrcode=TESTFIXTURE",
            "app_store": "https://itunes.apple.com/al/app/aba-mobile-bank/id968860649?mt=8",
            "play_store": "https://play.google.com/store/apps/details?id=com.paygo24.ibank",
            "amount": Decimal(body["amount"]), "currency": body["currency"],
            "status": {"code": "0", "message": "Success.", "trace_id": "trace-test"},
        }

    def reply_check_transaction_2(self, body):
        codes = {"APPROVED": 0, "PENDING": 2, "DECLINED": 3, "REFUNDED": 4, "CANCELLED": 7, "PRE-AUTH": 0}
        paid = self.amount - self.discount
        return 200, {"data": {
            "payment_status_code": codes[self.state], "total_amount": paid, "original_amount": self.amount,
            "refund_amount": Decimal(0), "discount_amount": self.discount, "payment_amount": paid,
            "payment_currency": self.currency if self.state == "APPROVED" else "", "apv": "123456",
            "payment_status": self.state, "transaction_date": "2026-12-16 10:00:00",
        }, "status": {"code": "00", "message": "Success!", "tran_id": body["tran_id"]}}

    def reply_close_transaction(self, body):
        if self.state == "PENDING":
            self.state = "CANCELLED"
        return 200, {"status": {"code": "00", "message": "Success!", "tran_id": body["tran_id"]}}


def expected_hash(*parts):
    return base64.b64encode(hmac.new(KEY.encode(), "".join(parts).encode(), hashlib.sha512).digest()).decode()


@override_settings(**PAYWAY)
class PayWayContractTests(SimpleTestCase):
    def setUp(self):
        self.fake = FakePayWay()
        self.gateway = PayWayGateway(transport=self.fake)

    def request(self, amount=Decimal("100.00"), currency="USD", reference="SMTEST00000000000001", lifetime=13):
        return PaymentRequest(reference, amount, currency, MERCHANT, lifetime_minutes=lifetime)

    def test_signature_is_base64_hmac_sha512_on_a_published_vector(self):
        # RFC 4231 test case 1. ABA publishes no hash test vector, so the algorithm is checked on the standard one.
        digest = bytes.fromhex(
            "87aa7cdea5ef619d4ff0b4241a1d6cb02379f4e2ce4ec2787ad0b30545e17cde"
            "daa833b7d6b8a702038b274eaea3f4e4be9d914eeb61f1702e696c203a126854"
        )
        self.assertEqual(payway.sign(["Hi ", "There"], "\x0b" * 20), base64.b64encode(digest).decode())

    def test_generate_qr_sends_documented_fields_in_documented_hash_order(self):
        with patch.object(payway, "request_time", return_value="20261216100000"):
            result = self.gateway.create_payment(self.request())
        path, body, timeout = self.fake.calls[0]
        callback = base64.b64encode(CALLBACK.encode()).decode()
        self.assertEqual((path, timeout), (GENERATE_QR, 10))
        self.assertEqual(body, {
            "req_time": "20261216100000", "merchant_id": MERCHANT, "tran_id": "SMTEST00000000000001", "amount": "100.00",
            "currency": "USD", "payment_option": "abapay_khqr", "lifetime": 13, "qr_image_template": TEMPLATE,
            "callback_url": callback,
            # req_time + merchant_id + tran_id + amount + items + first_name + last_name + email + phone +
            # purchase_type + payment_option + callback_url + return_deeplink + currency + custom_fields +
            # return_params + payout + lifetime + qr_image_template + credit/debit narration + extra fields.
            "hash": expected_hash("20261216100000", MERCHANT, "SMTEST00000000000001", "100.00", "abapay_khqr", callback,
                                  "USD", "13", TEMPLATE),
        })
        self.assertNotIn("phone", body)  # No customer details leave SMCS.
        self.assertEqual((result.status, result.amount, result.merchant), ("PENDING", Decimal("100.00"), MERCHANT))
        self.assertEqual(base64.b64decode(result.handoff["qr_image"]), PNG)
        self.assertTrue(result.handoff["deeplink"].startswith("abamobilebank://"))

    def test_amounts_follow_currency_rules_and_minimums(self):
        self.assertEqual(payway.format_amount(Decimal("100.5"), "USD"), "100.50")
        self.assertEqual(payway.format_amount(Decimal("40000"), "KHR"), "40000")
        with self.assertRaises(GatewayError):
            payway.format_amount(Decimal("40000.5"), "KHR")
        with self.assertRaises(ProviderRejected):
            payway.format_amount(Decimal("99"), "KHR")
        with self.assertRaises(GatewayError):
            payway.format_amount(Decimal("1"), "EUR")
        self.gateway.create_payment(self.request(lifetime=1))
        self.assertEqual(self.fake.calls[-1][1]["lifetime"], 3)  # The documented minimum.

    def test_definite_refusals_fail_but_duplicates_and_garbled_replies_stay_uncertain(self):
        self.fake.queued[GENERATE_QR] = [
            (200, {"status": {"code": "23", "message": "Payment option is not enabled"}}),
            (403, {"status": {"code": "1", "message": "Wrong Hash"}}),
            (400, {"status": {"code": "04", "message": "The given data was invalid."}, "errors": {}}),
        ]
        for code in ("23", "1", "04"):
            with self.assertRaises(ProviderRejected) as refused:
                self.gateway.create_payment(self.request())
            self.assertEqual(refused.exception.code, code)
        good = self.fake.reply_generate_qr({"amount": "100.00", "currency": "USD"})[1]
        wrong_amount = self.fake.reply_generate_qr({"amount": "999.00", "currency": "USD"})[1]
        uncertain = [
            (200, {"status": {"code": "403", "message": "Duplicated Transaction ID"}}),
            (200, {"status": {"code": "8", "message": "Something went wrong"}}),
            (502, {"status": {}}),
            ProviderUnavailable("timeout"),
            (200, wrong_amount),
            (200, {**good, "qrString": "not a khqr"}),
        ]
        self.fake.queued[GENERATE_QR] = list(uncertain)
        for _ in uncertain:
            with self.assertRaises(ProviderUnavailable):
                self.gateway.create_payment(self.request())

    def test_status_matches_documented_example_and_maps_every_state(self):
        self.fake.queued[CHECK_TRANSACTION] = [(200, decoded(DOC_APPROVED))]
        result = self.gateway.verify_status("17394277693")
        self.assertEqual((result.status, result.amount, result.currency, result.merchant, result.reference),
                         ("SUCCESS", Decimal("0.1"), "USD", MERCHANT, "17394277693"))
        for state, normalized in (("PENDING", "PENDING"), ("DECLINED", "FAILED"), ("CANCELLED", "EXPIRED"),
                                  ("REFUNDED", "UNKNOWN"), ("PRE-AUTH", "UNKNOWN")):
            with self.subTest(state=state):
                self.fake.state = state
                result = self.gateway.verify_status("SMTEST1", expected=(Decimal("100.00"), "USD"))
                self.assertEqual((result.status, result.amount, result.currency), (normalized, Decimal("100.00"), "USD"))

    def test_disagreeing_or_discounted_status_cannot_match_an_order(self):
        reply = decoded(DOC_APPROVED)
        reply["data"]["payment_status_code"] = 2
        self.fake.queued[CHECK_TRANSACTION] = [(200, reply)]
        self.assertEqual(self.gateway.verify_status("SMTEST1").status, "UNKNOWN")
        self.fake.state, self.fake.discount = "APPROVED", Decimal("5.00")
        result = self.gateway.verify_status("SMTEST1", expected=(Decimal("100.00"), "USD"))
        self.assertEqual((result.status, result.amount), ("SUCCESS", Decimal("-1")))  # Goes to review, never paid.

    def test_status_errors_are_uncertain_never_unpaid(self):
        self.fake.queued[CHECK_TRANSACTION] = [
            (403, decoded(DOC_WRONG_HASH)), (200, {"status": {"code": "6", "message": "Transaction not found"}}),
            (200, {"status": {"code": "00"}}), ProviderUnavailable("timeout"),
        ]
        for _ in range(4):
            with self.assertRaises(ProviderUnavailable):
                self.gateway.verify_status("SMTEST1")
        with self.assertRaises(GatewayError):
            self.gateway.verify_status("not-valid-ref!")
        self.assertEqual(len(self.fake.calls), 4)

    def test_check_and_close_sign_time_merchant_and_reference(self):
        with patch.object(payway, "request_time", return_value="20261216100000"):
            self.gateway.verify_status("SMTEST1")
            self.assertTrue(self.gateway.close_payment("SMTEST1"))
        for path, body, _ in self.fake.calls:
            self.assertEqual(body, {"req_time": "20261216100000", "merchant_id": MERCHANT, "tran_id": "SMTEST1",
                                    "hash": expected_hash("20261216100000", MERCHANT, "SMTEST1")})
        self.fake.queued[CLOSE_TRANSACTION] = [(200, {"status": {"code": "5", "message": "Transaction not found"}}),
                                               (200, {"status": {"code": "26", "message": "Invalid merchant profile"}})]
        self.assertFalse(self.gateway.close_payment("SMTEST1"))
        with self.assertRaises(ProviderUnavailable):
            self.gateway.close_payment("SMTEST1")

    def test_settings_keep_sandbox_and_live_apart(self):
        self.assertTrue(payway.enabled())
        for changes, message in (
            ({"SMCS_PAYWAY_ENVIRONMENT": "production"}, "written approval"),
            ({"SMCS_PAYWAY_ENVIRONMENT": "production", "SMCS_PAYWAY_LIVE_APPROVED": True}, "SMCS_ENVIRONMENT is production"),
            ({"SMCS_ENVIRONMENT": "production"}, "refused in production"),
            ({"SMCS_PAYWAY_API_KEY": ""}, "API_KEY"),
            ({"SMCS_PAYWAY_QR_TEMPLATE": ""}, "QR_TEMPLATE"),
            ({"SMCS_PAYWAY_CALLBACK_URL": "http://shop.example.test/cb"}, "HTTPS"),
            ({"SMCS_PAYWAY_ENVIRONMENT": "staging"}, "'sandbox' or 'production'"),
            ({"SMCS_KHQR_HOLD_MINUTES": 4}, "at least 5"),
        ):
            with self.subTest(changes=changes), self.settings(**changes):
                self.assertFalse(payway.enabled())
                self.assertIn(message, " ".join(payway.problems()))
                with self.assertRaises(GatewayError):
                    gateway_for("payway")
        with self.settings(SMCS_PAYWAY_ENVIRONMENT="production", SMCS_PAYWAY_LIVE_APPROVED=True, SMCS_ENVIRONMENT="production"):
            self.assertEqual(payway.config().host, "https://checkout.payway.com.kh/")
        with self.settings(SMCS_PAYWAY_ENABLED=False):
            self.assertFalse(payway.enabled())
            self.assertEqual(payway.check_settings(), [])
        self.assertEqual(payway.config().host, "https://checkout-sandbox.payway.com.kh/")

    def test_logs_name_the_call_but_never_secrets_or_qr(self):
        with self.assertLogs("commerce.payway", "INFO") as logs:
            self.gateway.create_payment(self.request())
            self.gateway.verify_status("SMTEST00000000000001")
        text = "\n".join(logs.output)
        self.assertIn("generate-qr", text)
        self.assertIn("trace-test", text)
        for secret in (KEY, MERCHANT, QR_STRING[:30], self.fake.calls[0][1]["hash"][:20]):
            self.assertNotIn(secret, text)

    def test_callback_reading_and_optional_signature(self):
        body = json.dumps({"tran_id": "SMTEST1", "apv": "123", "status": "0", "original_amount": 100.0,
                           "return_params": None}).encode()
        self.assertEqual(payway.read_callback(body, "", ""), "SMTEST1")
        fields = json.loads(body, parse_float=str, parse_int=str)
        signature = payway.sign([payway._php_text(fields[key]) for key in sorted(fields)], "callback-test-secret")
        self.assertEqual(payway.read_callback(body, signature, "callback-test-secret"), "SMTEST1")
        for raw, header in ((body, ""), (body, "bad"), (b"[1]", ""), (b"{not json", ""),
                            (json.dumps({"tran_id": "../x"}).encode(), ""), (b"x" * 20000, "")):
            with self.subTest(raw=raw[:20]), self.assertRaises(InvalidEvent):
                payway.read_callback(raw, header, "callback-test-secret" if raw == body else "")

    def test_transport_uses_verified_tls_no_redirects_and_size_limits(self):
        class Reply:
            status = 200

            def __init__(self, raw):
                self.raw = raw

            def read(self, limit):
                return self.raw[:limit]

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        captured = {}

        def opener(*handlers):
            https = next(handler for handler in handlers if hasattr(handler, "_context"))
            captured["verify"] = https._context.verify_mode
            captured["hostname"] = https._context.check_hostname
            captured["redirects"] = any(handler is payway._NoRedirect for handler in handlers)

            class Opener:
                def open(self, request, timeout):
                    captured["timeout"] = timeout
                    captured["body"] = request.data
                    return replies.pop(0)
            return Opener()

        replies = [Reply(b'{"amount": 0.10, "status": {"code": "0"}}'), Reply(b"<html>"), Reply(b"{" + b" " * 1_000_001)]
        with patch("urllib.request.build_opener", side_effect=opener):
            status, payload = payway.post_json("https://checkout-sandbox.payway.com.kh/x", {"a": "1"}, 7)
            self.assertEqual((status, payload["amount"]), (200, Decimal("0.10")))
            for _ in range(2):
                with self.assertRaises(ProviderUnavailable):
                    payway.post_json("https://checkout-sandbox.payway.com.kh/x", {}, 7)
        self.assertEqual((captured["hostname"], captured["redirects"], captured["timeout"]), (True, True, 7))
        self.assertEqual(int(captured["verify"]), 2)  # ssl.CERT_REQUIRED

        def unreachable(*handlers):
            class Opener:
                def open(self, request, timeout):
                    raise urllib.error.URLError("offline")
            return Opener()
        with patch("urllib.request.build_opener", side_effect=unreachable), self.assertRaises(ProviderUnavailable):
            payway.post_json("https://checkout-sandbox.payway.com.kh/x", {}, 7)


@override_settings(**PAYWAY)
class PayWayOrderTests(CommerceFixtures, TestCase):
    def setUp(self):
        super().setUp()
        self.manager = User.objects.create(username="manager", role=User.Role.MANAGER)
        self.fake = FakePayWay()
        patcher = patch.object(payway, "post_json", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.item = self.variant(10, serialized=True)
        self.order, _ = checkout(actor=self.customer, data=self.checkout_data(self.item, method="KHQR"), channel="ONLINE")
        self.attempt = self.order.payment_attempts.get()
        self.client = APIClient()
        self.client.force_authenticate(self.customer)

    def due(self):
        PaymentJob.objects.exclude(state="DONE").update(due_at=timezone.now() - timedelta(seconds=1))

    def callback(self, **fields):
        body = {"tran_id": self.attempt.provider_reference, "apv": "123456", "status": "0", **fields}
        return APIClient().post("/api/v1/payments/payway/callback/", body, format="json")

    def refresh(self):
        self.order.refresh_from_db()
        self.attempt.refresh_from_db()

    def test_checkout_creates_one_qr_and_shows_it_without_claiming_payment(self):
        self.assertEqual((self.order.status, self.order.payment_status), ("PENDING", "PENDING"))
        self.assertEqual((self.attempt.provider, self.attempt.method, len(self.attempt.provider_reference)), ("payway", "KHQR", 20))
        self.assertEqual(self.order.payment_intent.merchant, MERCHANT)
        self.assertEqual(self.fake.paths(), ["generate-qr", "check-transaction-2"])
        self.assertEqual(self.fake.calls[0][1]["tran_id"], self.attempt.provider_reference)
        self.assertEqual(self.balance(self.item), (10, 1, 9))
        lifetime = self.fake.calls[0][1]["lifetime"]
        self.assertTrue(3 <= lifetime <= 13, lifetime)  # Closes before the 15-minute hold ends.
        handoff = PaymentHandoff.objects.get(attempt=self.attempt)
        self.assertLessEqual(handoff.expires_at, self.order.expires_at)
        shown = self.client.get(f"/api/v1/orders/{self.order.pk}/").json()
        self.assertEqual(shown["payment_handoff"]["attempt_id"], self.attempt.pk)
        self.assertTrue(shown["payment_handoff"]["has_qr_image"] and shown["payment_handoff"]["sandbox"])
        self.assertTrue(shown["khqr_enabled"] and shown["payment_sandbox"])
        self.assertNotIn(QR_STRING, json.dumps(shown))
        image = self.client.get(f"/api/v1/orders/{self.order.pk}/payments/qr/")
        self.assertEqual((image.status_code, image["Content-Type"], image.content), (200, "image/png", PNG))
        self.assertEqual(image["Cache-Control"], "private, no-store")
        stranger = APIClient()
        stranger.force_authenticate(User.objects.create(username="other", role=User.Role.CUSTOMER))
        self.assertEqual(stranger.get(f"/api/v1/orders/{self.order.pk}/payments/qr/").status_code, 404)
        caps = APIClient().get("/api/v1/capabilities/").json()
        self.assertEqual((caps["khqr_method"], caps["khqr_sandbox"], caps["mock_khqr_enabled"]), ("KHQR", True, False))

    def test_callback_only_triggers_verification_and_replays_do_nothing(self):
        self.assertEqual(self.callback().status_code, 200)
        self.refresh()
        self.assertEqual(self.order.payment_status, "PENDING")  # PayWay still says PENDING: a callback proves nothing.
        self.fake.state = "APPROVED"
        self.assertEqual(self.callback(apv="999").status_code, 200)
        self.refresh()
        self.assertEqual((self.order.status, self.order.payment_status, self.attempt.status), ("CONFIRMED", "PAID", "PAID"))
        checks = self.fake.paths().count("check-transaction-2")
        self.assertEqual(self.callback(apv="999").status_code, 200)  # Same body again.
        self.assertEqual(self.fake.paths().count("check-transaction-2"), checks)
        self.assertEqual(PaymentEvent.objects.filter(kind="NOTIFIED").count(), 2)
        self.assertTrue(AuditEvent.objects.filter(action="payment.verify", target=self.order.number).exists())
        self.assertEqual(self.callback(tran_id="SMUNKNOWN0000000000").status_code, 200)
        self.assertEqual(self.client.get(f"/api/v1/orders/{self.order.pk}/").json()["payment_handoff"], None)
        self.assertEqual(self.balance(self.item), (10, 1, 9))  # Paid; still reserved until staff fulfil it.

    def test_callback_rejects_bad_input_and_signature(self):
        url = "/api/v1/payments/payway/callback/"
        self.assertEqual(APIClient().post(url, "x" * 20000, content_type="application/json").status_code, 400)
        self.assertEqual(APIClient().post(url, "{bad", content_type="application/json").status_code, 400)
        with self.settings(SMCS_PAYWAY_CALLBACK_SECRET="callback-test-secret"):
            self.assertEqual(self.callback().status_code, 401)
            fields = {"tran_id": self.attempt.provider_reference, "status": "0"}
            signature = payway.sign([fields[key] for key in sorted(fields)], "callback-test-secret")
            signed = APIClient().post(url, fields, format="json", HTTP_X_PAYWAY_HMAC_SHA512=signature)
            self.assertEqual(signed.status_code, 200)
        with self.settings(SMCS_PAYWAY_ENABLED=False):
            self.assertEqual(self.callback().status_code, 404)
        self.assertEqual(APIClient().get(url).status_code, 405)
        self.refresh()
        self.assertEqual(self.order.payment_status, "PENDING")

    def test_create_timeout_checks_the_same_reference_and_never_creates_twice(self):
        self.fake.queued[GENERATE_QR] = [ProviderUnavailable("timeout")]
        self.fake.queued[CHECK_TRANSACTION] = [
            (200, {"status": {"code": "6", "message": "Transaction not found"}}), ProviderUnavailable("offline"),
        ]
        order, _ = checkout(actor=self.customer, data=self.checkout_data(self.item, method="KHQR", key="second"),
                            channel="ONLINE")
        attempt = order.payment_attempts.get()
        job = attempt.jobs.get()
        self.assertEqual((job.kind, job.state, job.tries), ("VERIFY", "READY", 1))
        self.assertFalse(PaymentHandoff.objects.filter(attempt=attempt).exists())
        self.due()
        drain(10)
        self.fake.state = "APPROVED"
        self.due()
        drain(10)
        order.refresh_from_db()
        mine = [body["tran_id"] for path, body, _ in self.fake.calls if path == GENERATE_QR]
        self.assertEqual(mine.count(attempt.provider_reference), 1)
        self.assertEqual(order.payment_status, "PAID")

    def test_refused_qr_fails_the_attempt_and_retry_uses_a_new_reference(self):
        self.fake.queued[GENERATE_QR] = [(200, {"status": {"code": "23", "message": "Payment option is not enabled"}})]
        order, _ = checkout(actor=self.customer, data=self.checkout_data(self.item, method="KHQR", key="refused"),
                            channel="ONLINE")
        first = order.payment_attempts.get()
        self.assertEqual((order.payment_status, first.status), ("FAILED", "FAILED"))
        self.assertTrue(self.client.get(f"/api/v1/orders/{order.pk}/").json()["can_retry_payment"])
        response = self.client.post(f"/api/v1/orders/{order.pk}/payments/retry/",
                                    {"attempt_id": first.pk, "idempotency_key": "retry-1"}, format="json")
        self.assertEqual(response.status_code, 200)
        second = order.payment_attempts.latest("pk")
        self.assertNotEqual(second.provider_reference, first.provider_reference)
        self.assertEqual(self.fake.calls[-2][1]["tran_id"], second.provider_reference)
        self.assertEqual(response.json()["payment_handoff"]["attempt_id"], second.pk)
        self.fake.queued[GENERATE_QR] = [(200, {"status": {"code": "23", "message": "Payment option is not enabled"}})]
        late, _ = checkout(actor=self.customer, data=self.checkout_data(self.item, method="KHQR", key="late-retry"),
                           channel="ONLINE")
        Order.objects.filter(pk=late.pk).update(expires_at=timezone.now() + timedelta(minutes=4))
        # Under five minutes left: a new QR could outlive the hold, so no retry is offered.
        self.assertFalse(self.client.get(f"/api/v1/orders/{late.pk}/").json()["can_retry_payment"])

    def test_hold_end_closes_the_qr_before_the_final_check_then_releases_stock(self):
        Order.objects.filter(pk=self.order.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(expire_due_orders(), 0)  # Uncertain: the provider has not answered yet.
        self.due()
        drain(10)
        self.assertEqual(self.fake.paths()[-2:], ["close-transaction", "check-transaction-2"])
        self.refresh()
        # Verified unpaid after the hold: the order is cancelled and its stock released at once.
        self.assertEqual((self.attempt.status, self.order.payment_status, self.order.status),
                         ("EXPIRED", "EXPIRED", "CANCELLED"))
        self.assertEqual(expire_due_orders(), 0)
        self.assertEqual(self.balance(self.item), (10, 0, 10))

    def test_payment_inside_the_qr_lifetime_counts_even_when_checked_after_the_hold(self):
        Order.objects.filter(pk=self.order.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        PaymentHandoff.objects.filter(attempt=self.attempt).update(expires_at=timezone.now() - timedelta(minutes=1))
        self.fake.state = "APPROVED"
        self.due()
        drain(10)
        self.refresh()
        self.assertEqual((self.order.status, self.order.payment_status), ("CONFIRMED", "PAID"))

    def test_late_mismatched_and_unreachable_payments_hold_stock_for_review(self):
        PaymentHandoff.objects.filter(attempt=self.attempt).update(expires_at=timezone.now() + timedelta(hours=1))
        Order.objects.filter(pk=self.order.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.fake.state = "APPROVED"
        self.fake.queued[CLOSE_TRANSACTION] = [(200, {"status": {"code": "26"}})]
        self.due()
        drain(10)
        self.refresh()
        self.assertEqual((self.attempt.status, self.attempt.events.latest("pk").kind), ("REVIEW", "LATE"))
        self.assertEqual(expire_due_orders(), 0)
        self.fake.state = "PENDING"
        other, _ = checkout(actor=self.customer, data=self.checkout_data(self.item, method="KHQR", key="mismatch"),
                            channel="ONLINE")
        self.fake.state, self.fake.amount = "APPROVED", Decimal("1.00")
        mismatch = other.payment_attempts.get()
        self.due()
        drain(10)
        mismatch.refresh_from_db()
        self.assertEqual((mismatch.status, mismatch.events.latest("pk").kind), ("REVIEW", "MISMATCH"))
        self.fake.state, self.fake.amount = "PENDING", Decimal("100.00")
        third, _ = checkout(actor=self.customer, data=self.checkout_data(self.item, method="KHQR", key="offline"),
                            channel="ONLINE")
        unreachable = third.payment_attempts.get()
        for _ in range(MAX_TRIES + 1):
            self.fake.queued[CHECK_TRANSACTION] = [ProviderUnavailable("offline")]
            self.due()
            drain(10)
        job = unreachable.jobs.get()
        self.assertEqual(job.state, "REVIEW")
        self.assertLessEqual(job.tries, MAX_TRIES)
        unreachable.refresh_from_db()
        self.assertEqual(unreachable.status, "REVIEW")
        self.assertEqual(self.balance(self.item), (10, 3, 7))

    def test_only_the_owner_settles_a_khqr_review_with_evidence(self):
        Order.objects.filter(pk=self.order.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.fake.queued[CLOSE_TRANSACTION] = [ProviderUnavailable("offline")]
        self.fake.queued[CHECK_TRANSACTION] = [ProviderUnavailable("offline")] * MAX_TRIES
        while self.attempt.jobs.get().state != "REVIEW":
            self.due()
            drain(10)
        self.fake.queued[CHECK_TRANSACTION].clear()
        self.refresh()
        self.assertEqual(self.attempt.status, "REVIEW")
        data = {"attempt_id": self.attempt.pk, "resolution": "UNPAID", "reference": "case-1", "evidence": "ABA statement 16 Dec"}
        with self.assertRaises(PermissionDenied):
            resolve(self.order.pk, self.manager, data)
        manager = APIClient()
        manager.force_authenticate(self.manager)
        self.assertEqual(manager.post("/api/v1/payments/resolve/", {"order_id": self.order.pk, **data}, format="json").status_code, 403)
        self.fake.state = "APPROVED"
        with self.assertRaises(Conflict):  # PayWay now reports money: the owner may not write it off.
            resolve(self.order.pk, self.owner, data)
        self.fake.state = "PENDING"
        owner = APIClient()
        owner.force_authenticate(self.owner)
        response = owner.post("/api/v1/payments/resolve/", {"order_id": self.order.pk, **data}, format="json")
        self.assertEqual(response.status_code, 200, response.content)
        self.refresh()
        self.assertEqual((self.attempt.status, self.order.status), ("FAILED", "CANCELLED"))
        self.assertEqual(self.fake.paths()[-2:], ["close-transaction", "check-transaction-2"])
        self.assertTrue(AuditEvent.objects.filter(action="payment.resolve", target=self.order.number).exists())
        self.assertEqual(self.balance(self.item), (10, 0, 10))

    def test_khqr_refunds_are_manual_with_owner_approval_and_evidence(self):
        self.fake.state = "APPROVED"
        self.callback()
        self.refresh()
        self.assertEqual(self.order.payment_status, "PAID")
        from .services import order_action

        order_action(order_id=self.order.pk, actor=self.owner, action="cancel", data={"reason": "Customer changed mind"})
        refund = {"amount": Decimal("100.00"), "reference": "refund-1", "evidence": "ABA refund slip 7781"}
        with self.assertRaises(PermissionDenied):
            order_action(order_id=self.order.pk, actor=self.manager, action="refund", data=refund)
        order_action(order_id=self.order.pk, actor=self.owner, action="refund", data=refund)
        record = RefundRecord.objects.get()
        self.assertEqual((record.status, record.amount), ("COMPLETED", Decimal("100.00")))
        self.assertNotIn("refund", " ".join(self.fake.paths()))  # Nothing was sent to PayWay.
        with self.assertRaises(GatewayError):
            gateway_for("payway").refund(None)

    def test_customer_check_now_asks_payway_and_khqr_is_refused_when_off(self):
        self.fake.state = "APPROVED"
        response = self.client.post(f"/api/v1/orders/{self.order.pk}/payments/check/")
        self.assertEqual((response.status_code, response.json()["payment_status"]), (200, "PAID"))
        with self.settings(SMCS_PAYWAY_ENABLED=False):
            refused = self.client.post("/api/v1/orders/", {**self.checkout_data(self.item, method="KHQR", key="off"),
                                                          "expected_total": "100.00"}, format="json")
            self.assertEqual(refused.status_code, 400)
            self.assertIn("payment_method", refused.json())
            self.assertEqual(APIClient().get("/api/v1/capabilities/").json()["khqr_method"], None)
            self.assertEqual(self.client.post(f"/api/v1/orders/{self.order.pk}/payments/check/").status_code, 403)

    def test_worker_command_runs_due_payway_checks(self):
        self.fake.state = "APPROVED"
        self.due()
        call_command("reconcile_payments", limit=5, stdout=StringIO())
        self.refresh()
        self.assertEqual(self.order.payment_status, "PAID")
        self.assertEqual(PaymentAttempt.objects.filter(provider="payway").count(), 1)

    def test_retry_is_refused_while_payment_is_uncertain(self):
        with self.assertRaises(Conflict):
            retry(self.order.pk, self.customer, {"attempt_id": self.attempt.pk, "idempotency_key": "early"})
