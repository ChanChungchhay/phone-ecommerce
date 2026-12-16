"""Real ABA PayWay sandbox runs (Phase 10). Skipped unless the owner opts in with sandbox credentials.

Run only against the sandbox, never production:
    set SMCS_PAYWAY_SANDBOX_TESTS=1 plus SMCS_PAYWAY_MERCHANT_ID, SMCS_PAYWAY_API_KEY and SMCS_PAYWAY_QR_TEMPLATE
    python manage.py test commerce.test_payway_sandbox
Paying a sandbox QR (happy path), refunds and callbacks need a person and a public HTTPS callback address;
docs/integrations/payment-provider.md lists those manual steps and the evidence to keep.
"""

import os
from decimal import Decimal
from unittest import skipUnless
from uuid import uuid4

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from .gateways import PaymentRequest, ProviderRejected
from .payway import PayWayConfig, PayWayGateway, ProviderUnavailable, config, new_reference

OPTED_IN = os.environ.get("SMCS_PAYWAY_SANDBOX_TESTS") == "1"


@skipUnless(OPTED_IN, "NOT RUN: PayWay sandbox credentials have not been provided (set SMCS_PAYWAY_SANDBOX_TESTS=1).")
@override_settings(SMCS_PAYWAY_ENVIRONMENT="sandbox")
class PayWaySandboxTests(SimpleTestCase):
    def setUp(self):
        self.cfg = config()
        if self.cfg.environment != "sandbox" or not (self.cfg.merchant_id and self.cfg.api_key and self.cfg.qr_template):
            self.skipTest("Sandbox merchant ID, API key and QR template are required.")
        self.gateway = PayWayGateway(self.cfg)

    def request(self, reference, amount=Decimal("0.01")):
        return PaymentRequest(reference, amount, "USD", self.cfg.merchant_id, lifetime_minutes=3)

    def test_qr_then_pending_then_close_then_cancelled(self):
        reference = new_reference()
        created = self.gateway.create_payment(self.request(reference))
        self.assertEqual(created.status, "PENDING")
        self.assertTrue(created.handoff["qr_string"].startswith("00020101"))
        self.assertEqual(self.gateway.verify_status(reference, expected=(Decimal("0.01"), "USD")).status, "PENDING")
        self.assertTrue(self.gateway.close_payment(reference))
        self.assertEqual(self.gateway.verify_status(reference, expected=(Decimal("0.01"), "USD")).status, "EXPIRED")

    def test_duplicate_reference_is_uncertain_not_a_second_payment(self):
        reference = new_reference()
        self.gateway.create_payment(self.request(reference))
        with self.assertRaises(ProviderUnavailable):
            self.gateway.create_payment(self.request(reference))
        self.gateway.close_payment(reference)

    def test_wrong_key_is_refused(self):
        wrong = PayWayGateway(PayWayConfig(**{**self.cfg.__dict__, "api_key": "wrong-" + uuid4().hex}))
        with self.assertRaises(ProviderRejected):
            wrong.create_payment(self.request(new_reference()))

    def test_unknown_reference_is_uncertain(self):
        with self.assertRaises(ProviderUnavailable):
            self.gateway.verify_status(new_reference())

    def test_never_production(self):
        self.assertNotEqual(settings.SMCS_PAYWAY_ENVIRONMENT, "production")
        self.assertEqual(self.cfg.host, "https://checkout-sandbox.payway.com.kh/")
