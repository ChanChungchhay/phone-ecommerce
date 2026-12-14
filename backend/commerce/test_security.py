import os
import runpy
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.core.management import CommandError, call_command
from django.core.management.utils import get_random_secret_key
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from .models import Order, User
from .services import mock_payments_enabled


SETTINGS = Path(__file__).resolve().parents[1] / "smcs" / "settings.py"


def configured_settings(**environment):
    with patch.dict(os.environ, environment, clear=True):
        return runpy.run_path(str(SETTINGS))


class DeploymentSecurityTests(SimpleTestCase):
    def test_production_mock_switches_cannot_enable_simulation(self):
        production = configured_settings(
            DJANGO_DEBUG="0", DJANGO_SECRET_KEY=get_random_secret_key(), STOREFRONT_ORIGIN="https://shop.example.test",
            SMCS_ENABLE_MOCK_PAYMENTS="1", ENABLE_MOCK_PAYMENTS="1",
        )
        self.assertFalse(production["SMCS_ENABLE_MOCK_PAYMENTS"])
        self.assertFalse(production["ENABLE_MOCK_PAYMENTS"])

    def test_production_rejects_local_secret_and_http_recovery_origin(self):
        with self.assertRaisesMessage(ImproperlyConfigured, "deployment-specific DJANGO_SECRET_KEY"):
            configured_settings(DJANGO_DEBUG="0", DJANGO_SECRET_KEY="development-key")
        with self.assertRaisesMessage(ImproperlyConfigured, "storefront HTTPS origin"):
            configured_settings(
                DJANGO_DEBUG="0", DJANGO_SECRET_KEY=get_random_secret_key(), STOREFRONT_ORIGIN="http://shop.example.test",
            )

    def test_proxy_headers_require_explicit_trust(self):
        # Settings default to debug off since Phase 03, so the local-development case names it.
        self.assertEqual(configured_settings(DJANGO_DEBUG="1")["REST_FRAMEWORK"]["NUM_PROXIES"], 0)
        trusted = configured_settings(DJANGO_DEBUG="1", DJANGO_TRUST_CLIENT_PROXY="1")
        self.assertEqual(trusted["REST_FRAMEWORK"]["NUM_PROXIES"], 1)

    @override_settings(DEBUG=False, ENABLE_MOCK_PAYMENTS=True)
    def test_runtime_mock_guard_remains_off_outside_debug(self):
        self.assertFalse(mock_payments_enabled())


class IdentitySecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="security-shopper", email="shopper@example.test", password="Example-Antler-934",
        )

    def setUp(self):
        cache.clear()

    @override_settings(STOREFRONT_ORIGIN="https://shop.example.test")
    @patch("commerce.account_views.send_mail")
    def test_recovery_fragment_credentials_reset_and_revoke_sessions(self, send_mail):
        # Phase 04: sessions are cookies. A device signed in before the reset must be signed out by it.
        other_device = APIClient()
        signed_in = other_device.post("/api/v1/auth/login/", {"username": self.user.email, "password": "Example-Antler-934"}, format="json")
        self.assertEqual(signed_in.status_code, 200)
        self.assertEqual(other_device.get("/api/v1/auth/me/").status_code, 200)
        client = APIClient()
        response = client.post("/api/v1/auth/recovery/", {"email": self.user.email}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        email_url = send_mail.call_args.args[1].removeprefix("Use this link to reset your password: ")
        link = urlsplit(email_url)
        self.assertEqual((link.scheme, link.netloc, link.path, link.query), ("https", "shop.example.test", "/reset-password", ""))
        credentials = {key: values[0] for key, values in parse_qs(link.fragment).items()}
        self.assertEqual(set(credentials), {"uid", "token"})
        response = client.post("/api/v1/auth/reset/", {**credentials, "password": "Example-Raptor-208"}, format="json")
        self.assertEqual(response.status_code, 204)
        self.assertEqual(other_device.get("/api/v1/auth/me/").status_code, 401)
        replay = client.post("/api/v1/auth/reset/", {**credentials, "password": "Example-Seafoam-304"}, format="json")
        self.assertEqual(replay.status_code, 400)
        rejected = client.post("/api/v1/auth/login/", {"username": self.user.email, "password": "Example-Antler-934"}, format="json")
        self.assertEqual(rejected.status_code, 401)

    def test_login_session_and_authenticated_profile_are_not_cacheable(self):
        client = APIClient()
        response = client.post("/api/v1/auth/login/", {"username": self.user.email, "password": "Example-Antler-934"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertNotIn("token", response.json())
        profile = client.get("/api/v1/auth/me/")
        self.assertEqual(profile.status_code, 200)
        self.assertIn("no-store", profile.headers["Cache-Control"])

    def test_profile_updates_preserve_new_password_and_role_with_stale_user_snapshot(self):
        account = User.objects.get(pk=self.user.pk)
        account.set_password("Example-Updated-901")
        account.role = User.Role.STOCK_KEEPER
        account.save(update_fields=["password", "role"])
        client = APIClient()
        client.force_authenticate(self.user)
        response = client.patch("/api/v1/auth/me/", {"first_name": "Casey"}, format="json")
        self.assertEqual(response.status_code, 200)
        actual = User.objects.get(pk=self.user.pk)
        self.assertEqual((actual.first_name, actual.role, actual.password), ("Casey", account.role, account.password))

    @override_settings(DEBUG=False, ENABLE_MOCK_PAYMENTS=True)
    def test_production_mock_capture_is_closed_to_authenticated_users(self):
        client = APIClient()
        self.assertFalse(client.get("/api/v1/capabilities/").json()["mock_khqr_enabled"])
        client.force_authenticate(self.user)
        response = client.post("/api/v1/payments/mock/confirm/", {"order_id": 1, "outcome": "SUCCESS"}, format="json")
        self.assertEqual(response.status_code, 403)

    @override_settings(DEBUG=False)
    def test_demo_credentials_cannot_be_seeded_in_staging_mode(self):
        with self.assertRaisesMessage(CommandError, "only be created in debug mode"):
            call_command("seed_demo")
        self.assertEqual(User.objects.count(), 1)

    def test_read_order_and_manage_returns_do_not_imply_financial_mutations(self):
        manager = User.objects.create(
            username="restricted-manager", role=User.Role.MANAGER,
            permissions={"cancel_orders": False, "refund_orders": False},
        )
        order = Order.objects.create(
            number="SMCS-TEST-AUTHORITY", channel="ONLINE", customer=self.user, actor=self.user,
            status="CONFIRMED", payment_status="UNPAID", fulfillment_method="DELIVERY", payment_method="COD",
            currency="USD", subtotal="20.00", total="20.00", idempotency_key="security-test-order",
            request_hash="security test",
        )
        client = APIClient()
        client.force_authenticate(manager)
        base = f"/api/v1/orders/{order.pk}/"
        self.assertEqual(client.get(base).status_code, 200)
        cancel = client.post(f"{base}actions/", {"action": "cancel"}, format="json")
        refund = client.post(f"{base}actions/", {"action": "refund", "reference": "review-1", "amount": "1.00"}, format="json")
        self.assertEqual((cancel.status_code, refund.status_code), (403, 403))
        order.refresh_from_db()
        self.assertEqual(order.status, "CONFIRMED")
