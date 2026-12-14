"""Phase 04: cookie sessions, CSRF, staff session limits, sign-in audit, login throttling and staff administration."""

import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.tokens import default_token_generator
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.test import APIClient

from .models import Address, AuditEvent, Order, User

PASSWORD = "Example-Heron-5521"


def sign_in(client, username, password=PASSWORD):
    return client.post("/api/v1/auth/login/", {"username": username, "password": password}, format="json")


def csrf_client():
    """A client that enforces CSRF like a browser, with the cookie already fetched."""
    client = APIClient(enforce_csrf_checks=True)
    client.get("/api/v1/auth/csrf/")
    return client


def csrf_header(client):
    return {"HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}


class AccountsMixin:
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(username="phase4-owner", email="owner@example.test", password=PASSWORD, role=User.Role.OWNER)
        cls.manager = User.objects.create_user(username="phase4-manager", password=PASSWORD, role=User.Role.MANAGER)
        cls.cashier = User.objects.create_user(username="phase4-cashier", password=PASSWORD, role=User.Role.CASHIER)
        cls.customer = User.objects.create_user(username="phase4-customer", email="customer@example.test", password=PASSWORD)
        cls.other_customer = User.objects.create_user(username="phase4-other", email="other@example.test", password=PASSWORD)

    def setUp(self):
        cache.clear()


class SessionCookieTests(AccountsMixin, TestCase):
    def test_sign_in_sets_an_httponly_lax_cookie_and_returns_no_secret(self):
        client = APIClient()
        response = sign_in(client, "phase4-customer")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.json()), {"user"})
        cookie = response.cookies["smcs_session"]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertEqual(client.get("/api/v1/auth/me/").json()["username"], "phase4-customer")

    def test_sign_in_replaces_a_planted_session_key(self):
        client = APIClient()
        client.cookies["smcs_session"] = "attacker-chosen-session-key-0001"
        response = sign_in(client, "phase4-customer")
        self.assertNotEqual(response.cookies["smcs_session"].value, "attacker-chosen-session-key-0001")

    def test_signed_out_requests_get_401_with_a_challenge(self):
        response = APIClient().get("/api/v1/auth/me/")
        self.assertEqual(response.status_code, 401)
        self.assertIn("Session", response["WWW-Authenticate"])

    def test_current_session_reports_the_user_or_null_and_sets_csrf(self):
        client = APIClient()
        anonymous = client.get("/api/v1/auth/session/")
        self.assertEqual((anonymous.status_code, anonymous.json()), (200, {"user": None}))
        self.assertIn("csrftoken", anonymous.cookies)
        self.assertIn("no-store", anonymous["Cache-Control"])
        sign_in(client, "phase4-customer")
        self.assertEqual(client.get("/api/v1/auth/session/").json()["user"]["username"], "phase4-customer")

    def test_staff_sign_in_refuses_customer_accounts(self):
        client = APIClient()
        body = {"username": "phase4-customer", "password": PASSWORD, "staff": True}
        self.assertEqual(client.post("/api/v1/auth/login/", body, format="json").status_code, 403)
        self.assertIsNone(client.get("/api/v1/auth/session/").json()["user"])
        self.assertFalse(AuditEvent.objects.filter(action="SIGN_IN").exists())
        body = {"username": "phase4-cashier", "password": PASSWORD, "staff": True}
        self.assertEqual(client.post("/api/v1/auth/login/", body, format="json").status_code, 200)

    def test_sign_out_ends_the_session(self):
        client = APIClient()
        sign_in(client, "phase4-customer")
        self.assertEqual(client.post("/api/v1/auth/logout/").status_code, 204)
        self.assertEqual(client.get("/api/v1/auth/me/").status_code, 401)

    def test_customer_and_staff_session_lifetimes(self):
        customer, staff = APIClient(), APIClient()
        sign_in(customer, "phase4-customer")
        sign_in(staff, "phase4-cashier")
        self.assertEqual(customer.cookies["smcs_session"]["max-age"], 14 * 24 * 3600)
        self.assertEqual(staff.cookies["smcs_session"]["max-age"], 30 * 60)

    def test_staff_session_ends_after_idle_time(self):
        client = APIClient()
        sign_in(client, "phase4-cashier")
        Session.objects.filter(session_key=client.cookies["smcs_session"].value).update(expire_date=timezone.now() - timedelta(seconds=1))
        self.assertEqual(client.get("/api/v1/auth/me/").status_code, 401)

    def test_staff_session_ends_after_its_absolute_lifetime_even_when_busy(self):
        client = APIClient()
        sign_in(client, "phase4-cashier")
        self.assertEqual(client.get("/api/v1/auth/me/").status_code, 200)
        later = timezone.now().timestamp() + 12 * 3600 + 60
        with patch("commerce.sessions.time.time", return_value=later):
            response = client.get("/api/v1/auth/me/")
        self.assertEqual(response.status_code, 401)
        self.assertTrue(AuditEvent.objects.filter(action="SESSION_EXPIRED", target=f"user:{self.cashier.pk}").exists())
        self.assertEqual(client.get("/api/v1/auth/me/").status_code, 401)


class CsrfTests(AccountsMixin, TestCase):
    def test_csrf_endpoint_sets_the_cookie(self):
        client = APIClient(enforce_csrf_checks=True)
        response = client.get("/api/v1/auth/csrf/")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.cookies["csrftoken"].value)
        self.assertFalse(response.cookies["csrftoken"]["httponly"])  # The app reads it to fill the header.
        # The body holds a masked copy of the same secret; either form is accepted in the header.
        masked = response.json()["csrf_token"]
        body = {"username": "phase4-customer", "password": PASSWORD}
        self.assertEqual(client.post("/api/v1/auth/login/", body, format="json", HTTP_X_CSRFTOKEN=masked).status_code, 200)

    def test_sign_in_registration_and_recovery_need_the_csrf_header(self):
        client = csrf_client()
        for path, body in [
            ("/api/v1/auth/login/", {"username": "phase4-customer", "password": PASSWORD}),
            ("/api/v1/auth/register/", {"username": "csrf-new", "email": "new@example.test", "password": PASSWORD}),
            ("/api/v1/auth/recovery/", {"email": "customer@example.test"}),
            ("/api/v1/auth/reset/", {"uid": "x", "token": "y", "password": PASSWORD}),
        ]:
            with self.subTest(path=path):
                response = client.post(path, body, format="json")
                self.assertEqual(response.status_code, 403)
                self.assertIn("CSRF", response.json()["detail"])
        self.assertEqual(sign_in_with_header(client).status_code, 200)

    def test_signed_in_unsafe_requests_need_the_rotated_token(self):
        client = csrf_client()
        before = client.cookies["csrftoken"].value
        self.assertEqual(sign_in_with_header(client).status_code, 200)
        self.assertNotEqual(client.cookies["csrftoken"].value, before)
        self.assertEqual(client.patch("/api/v1/auth/me/", {"first_name": "Dara"}, format="json").status_code, 403)
        self.assertEqual(client.patch("/api/v1/auth/me/", {"first_name": "Dara"}, format="json", HTTP_X_CSRFTOKEN=before).status_code, 403)
        self.assertEqual(client.patch("/api/v1/auth/me/", {"first_name": "Dara"}, format="json", **csrf_header(client)).status_code, 200)
        self.assertEqual(client.post("/api/v1/auth/logout/").status_code, 403)
        self.assertEqual(client.post("/api/v1/auth/logout/", **csrf_header(client)).status_code, 204)


def sign_in_with_header(client):
    return client.post(
        "/api/v1/auth/login/", {"username": "phase4-customer", "password": PASSWORD}, format="json", **csrf_header(client),
    )


@override_settings(SMCS_LOGIN_FAILURE_LIMIT=3)
class LoginThrottleTests(AccountsMixin, TestCase):
    def test_repeated_failures_lock_the_account_for_a_while(self):
        client = APIClient()
        for _ in range(3):
            self.assertEqual(sign_in(client, "phase4-customer", "wrong-password").status_code, 401)
        locked = sign_in(client, "phase4-customer")
        self.assertEqual(locked.status_code, 429)
        self.assertIn("Retry-After", locked)
        # The same account by email shares the limit; another account does not.
        self.assertEqual(sign_in(client, "customer@example.test").status_code, 429)
        self.assertEqual(sign_in(client, "phase4-other").status_code, 200)

    def test_unknown_accounts_answer_like_known_ones(self):
        client = APIClient()
        for _ in range(3):
            self.assertEqual(sign_in(client, "nobody-here", "wrong-password").status_code, 401)
        self.assertEqual(sign_in(client, "nobody-here", "wrong-password").status_code, 429)

    def test_success_clears_the_failure_count(self):
        client = APIClient()
        for _ in range(2):
            sign_in(client, "phase4-customer", "wrong-password")
        self.assertEqual(sign_in(client, "phase4-customer").status_code, 200)
        for _ in range(2):
            self.assertEqual(sign_in(client, "phase4-customer", "wrong-password").status_code, 401)


class SignInAuditTests(AccountsMixin, TestCase):
    def actions(self):
        return list(AuditEvent.objects.order_by("id").values_list("action", "target"))

    def test_sign_in_events_name_the_account_only(self):
        client = APIClient()
        sign_in(client, "phase4-customer", "Wrong-Guess-77")
        sign_in(client, "unknown-person", "Wrong-Guess-78")
        sign_in(client, "phase4-customer")
        client.post("/api/v1/auth/logout/")
        self.assertEqual(self.actions(), [
            ("SIGN_IN_FAILED", f"user:{self.customer.pk}"),
            ("SIGN_IN_FAILED", "user:unknown"),
            ("SIGN_IN", f"user:{self.customer.pk}"),
            ("SIGN_OUT", f"user:{self.customer.pk}"),
        ])
        stored = json.dumps(list(AuditEvent.objects.values("target", "details")))
        for secret in ["Wrong-Guess", PASSWORD, "unknown-person", "customer@example.test"]:
            self.assertNotIn(secret, stored)

    @patch("commerce.account_views.send_mail")
    def test_recovery_and_reset_are_audited(self, send_mail):
        client = APIClient()
        client.post("/api/v1/auth/recovery/", {"email": "customer@example.test"}, format="json")
        client.post("/api/v1/auth/recovery/", {"email": "nobody@example.test"}, format="json")
        uid = urlsafe_base64_encode(force_bytes(self.customer.pk))
        client.post("/api/v1/auth/reset/", {"uid": uid, "token": "not-a-real-token", "password": "Example-Kestrel-6610"}, format="json")
        token = default_token_generator.make_token(self.customer)
        self.assertEqual(client.post("/api/v1/auth/reset/", {"uid": uid, "token": token, "password": "Example-Kestrel-6610"}, format="json").status_code, 204)
        self.assertEqual(self.actions(), [
            ("PASSWORD_RESET_REQUESTED", f"user:{self.customer.pk}"),
            ("PASSWORD_RESET_REJECTED", f"user:{self.customer.pk}"),
            ("PASSWORD_RESET_COMPLETED", f"user:{self.customer.pk}"),
        ])

    def test_password_change_keeps_this_device_and_ends_the_others(self):
        this_device, other_device = APIClient(), APIClient()
        sign_in(this_device, "phase4-customer")
        sign_in(other_device, "phase4-customer")
        url = "/api/v1/auth/password/"
        self.assertEqual(this_device.post(url, {"current_password": "Wrong-Guess-1", "new_password": "Example-Kestrel-6610"}, format="json").status_code, 400)
        self.assertEqual(this_device.post(url, {"current_password": PASSWORD, "new_password": "12345678"}, format="json").status_code, 400)
        self.assertEqual(this_device.post(url, {"current_password": PASSWORD, "new_password": "Example-Kestrel-6610"}, format="json").status_code, 204)
        self.assertEqual(this_device.get("/api/v1/auth/me/").status_code, 200)
        self.assertEqual(other_device.get("/api/v1/auth/me/").status_code, 401)
        self.assertEqual(sign_in(APIClient(), "phase4-customer").status_code, 401)
        self.assertEqual(sign_in(APIClient(), "phase4-customer", "Example-Kestrel-6610").status_code, 200)
        self.assertTrue(AuditEvent.objects.filter(action="PASSWORD_CHANGED", actor=self.customer).exists())
        self.assertEqual(AuditEvent.objects.filter(action="SIGN_IN").count(), 3)  # The change itself is not a sign-in.
        self.assertEqual(APIClient().post(url, {"current_password": PASSWORD, "new_password": "Example-Kestrel-6611"}, format="json").status_code, 401)

    def test_expired_and_reused_reset_links_are_rejected(self):
        client = APIClient()
        uid = urlsafe_base64_encode(force_bytes(self.customer.pk))
        token = default_token_generator.make_token(self.customer)
        later = default_token_generator._now() + timedelta(minutes=31)
        with patch.object(type(default_token_generator), "_now", return_value=later):
            expired = client.post("/api/v1/auth/reset/", {"uid": uid, "token": token, "password": "Example-Kestrel-6610"}, format="json")
        self.assertEqual(expired.status_code, 400)
        self.assertEqual(client.post("/api/v1/auth/reset/", {"uid": uid, "token": token, "password": "Example-Kestrel-6610"}, format="json").status_code, 204)
        reused = client.post("/api/v1/auth/reset/", {"uid": uid, "token": token, "password": "Example-Osprey-7721"}, format="json")
        self.assertEqual(reused.status_code, 400)


class StaffAdministrationTests(AccountsMixin, TestCase):
    def owner_client(self):
        client = APIClient()
        self.assertEqual(sign_in(client, "phase4-owner").status_code, 200)
        return client

    def new_staff(self, client, **changes):
        body = {"username": "new-cashier", "first_name": "Sokha", "email": "Sokha@Example.test", "role": "CASHIER", "password": "Example-Mynah-4410", **changes}
        return client.post("/api/v1/admin/staff/", body, format="json")

    def test_owner_creates_a_restricted_cashier(self):
        owner = self.owner_client()
        response = self.new_staff(owner, permissions={"read_inventory": False})
        self.assertEqual(response.status_code, 201, response.content)
        created = User.objects.get(username="new-cashier")
        self.assertEqual((created.role, created.email, created.permissions), ("CASHIER", "sokha@example.test", {"read_inventory": False}))
        self.assertNotIn("password", response.json())
        event = AuditEvent.objects.get(action="STAFF_CREATED")
        self.assertEqual((event.actor, event.target), (self.owner, f"user:{created.pk}"))
        self.assertNotIn("Mynah", json.dumps(event.details))

        cashier = APIClient()
        self.assertEqual(sign_in(cashier, "new-cashier", "Example-Mynah-4410").status_code, 200)
        self.assertFalse(cashier.get("/api/v1/auth/me/").json()["permissions"]["read_inventory"])
        self.assertEqual(cashier.get("/api/v1/admin/inventory/").status_code, 403)
        self.assertEqual(cashier.get("/api/v1/admin/staff/").status_code, 403)
        self.assertEqual(self.new_staff(cashier, username="sneaky").status_code, 403)
        self.assertEqual(cashier.get("/api/v1/admin/reports/sales/?start=2026-12-01&end=2026-12-14").status_code, 403)

    def test_password_rules_roles_and_duplicates_are_enforced(self):
        owner = self.owner_client()
        self.assertEqual(self.new_staff(owner, password="12345678").status_code, 400)
        self.assertEqual(self.new_staff(owner, role="OWNER").status_code, 400)
        self.assertEqual(self.new_staff(owner, role="CUSTOMER").status_code, 400)
        self.assertEqual(self.new_staff(owner, permissions={"manage_roles": True}).status_code, 400)
        self.assertEqual(self.new_staff(owner, username="phase4-manager").status_code, 400)
        self.assertEqual(self.new_staff(owner, email="OWNER@example.test").status_code, 400)
        self.assertFalse(User.objects.filter(username="new-cashier").exists())

    def test_only_the_owner_manages_staff(self):
        manager = APIClient()
        sign_in(manager, "phase4-manager")
        self.assertEqual(manager.get("/api/v1/admin/staff/").status_code, 403)
        self.assertEqual(self.new_staff(manager).status_code, 403)
        self.assertEqual(manager.patch(f"/api/v1/admin/staff/{self.cashier.pk}/", {"role": "MANAGER"}, format="json").status_code, 403)
        self.assertEqual(self.new_staff(APIClient()).status_code, 401)
        customer = APIClient()
        sign_in(customer, "phase4-customer")
        self.assertEqual(customer.get("/api/v1/admin/staff/").status_code, 403)

    def test_owner_accounts_cannot_be_changed_through_the_api(self):
        owner = self.owner_client()
        self.assertEqual(owner.get(f"/api/v1/admin/staff/{self.owner.pk}/").status_code, 404)
        self.assertEqual(owner.patch(f"/api/v1/admin/staff/{self.owner.pk}/", {"is_active": False}, format="json").status_code, 404)
        self.assertEqual(owner.patch(f"/api/v1/admin/staff/{self.cashier.pk}/", {"role": "OWNER"}, format="json").status_code, 400)

    def test_deactivating_staff_signs_them_out(self):
        cashier = APIClient()
        sign_in(cashier, "phase4-cashier")
        self.assertEqual(cashier.get("/api/v1/auth/me/").status_code, 200)
        owner = self.owner_client()
        self.assertEqual(owner.patch(f"/api/v1/admin/staff/{self.cashier.pk}/", {"is_active": False}, format="json").status_code, 200)
        self.assertEqual(cashier.get("/api/v1/auth/me/").status_code, 401)
        self.assertEqual(sign_in(APIClient(), "phase4-cashier").status_code, 401)
        self.assertTrue(AuditEvent.objects.filter(action="STAFF_DEACTIVATED", target=f"user:{self.cashier.pk}", actor=self.owner).exists())
        # Saving the same role and permissions again records nothing new.
        owner.patch(f"/api/v1/admin/staff/{self.cashier.pk}/", {"role": "CASHIER", "permissions": {}, "is_active": False}, format="json")
        self.assertFalse(AuditEvent.objects.filter(action="STAFF_PERMISSIONS_UPDATED").exists())
        self.assertEqual(AuditEvent.objects.filter(action="STAFF_DEACTIVATED").count(), 1)

    def test_staff_list_shows_staff_unless_customers_are_asked_for(self):
        owner = self.owner_client()
        staff = {row["username"] for row in owner.get("/api/v1/admin/staff/").json()["results"]}
        self.assertEqual(staff, {"phase4-manager", "phase4-cashier"})
        customers = {row["username"] for row in owner.get("/api/v1/admin/staff/?role=CUSTOMER").json()["results"]}
        self.assertEqual(customers, {"phase4-customer", "phase4-other"})


class ObjectAccessTests(AccountsMixin, TestCase):
    def test_customers_reach_only_their_own_records(self):
        address = Address.objects.create(customer=self.other_customer, name="Other", phone="012000000", line1="Street 1", city="Phnom Penh")
        order = Order.objects.create(
            number="SMCS-PHASE4-OWN", channel="ONLINE", customer=self.other_customer, actor=self.other_customer,
            status="CONFIRMED", payment_status="UNPAID", fulfillment_method="DELIVERY", payment_method="COD",
            currency="USD", subtotal="20.00", total="20.00", idempotency_key="phase4-own-order", request_hash="phase4",
        )
        client = APIClient()
        sign_in(client, "phase4-customer")
        self.assertEqual(client.get(f"/api/v1/account/addresses/{address.pk}/").status_code, 404)
        self.assertEqual(client.patch(f"/api/v1/account/addresses/{address.pk}/", {"city": "Siem Reap"}, format="json").status_code, 404)
        self.assertEqual(client.get(f"/api/v1/orders/{order.pk}/").status_code, 404)
        self.assertEqual(client.get("/api/v1/admin/inventory/").status_code, 403)
        self.assertEqual(client.get("/api/v1/admin/audit/").status_code, 403)

    def test_profile_updates_cannot_raise_privileges(self):
        client = APIClient()
        sign_in(client, "phase4-customer")
        response = client.patch("/api/v1/auth/me/", {"role": "OWNER", "permissions": {"manage_roles": True}, "is_staff": True}, format="json")
        self.assertEqual(response.status_code, 200)
        account = User.objects.get(pk=self.customer.pk)
        self.assertEqual((account.role, account.permissions, account.is_staff), ("CUSTOMER", {}, False))


class CashierLimitTests(AccountsMixin, TestCase):
    """BR-02: a cashier sells, but cannot see costs, change roles or refund without permission."""

    def setUp(self):
        super().setUp()
        from decimal import Decimal

        from .models import Brand, Category, Inventory, Location, Product, Variant

        location = Location.objects.create(code="MAIN", name="Store")
        product = Product.objects.create(
            title="Phase 4 Phone", slug="phase-4-phone", published=True,
            brand=Brand.objects.create(name="Brand", slug="brand"), category=Category.objects.create(name="Phones", slug="phones"),
        )
        variant = Variant.objects.create(product=product, sku="P4-COST", name="128 GB", price=Decimal("300.00"), cost=Decimal("217.45"))
        Inventory.objects.create(variant=variant, location=location, on_hand=3)
        self.order = Order.objects.create(
            number="SMCS-PHASE4-REFUND", channel="POS", customer=None, actor=self.cashier,
            status="COMPLETED", payment_status="PAID", fulfillment_method="PICKUP", payment_method="CASH",
            currency="USD", subtotal="300.00", total="300.00", idempotency_key="phase4-refund", request_hash="phase4",
        )
        self.client = APIClient()
        sign_in(self.client, "phase4-cashier")

    def test_cashier_responses_never_include_cost(self):
        for path in ["/api/v1/catalog/products/", "/api/v1/admin/inventory/", f"/api/v1/orders/{self.order.pk}/"]:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("217.45", response.content.decode())
                self.assertNotIn('"cost"', response.content.decode())
        for path in ["/api/v1/admin/products/", "/api/v1/admin/reports/sales/?start=2026-12-01&end=2026-12-14"]:
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 403)

    def test_cashier_cannot_refund_or_change_access(self):
        refund = self.client.post(f"/api/v1/orders/{self.order.pk}/actions/", {"action": "refund", "reference": "r-1", "amount": "1.00"}, format="json")
        self.assertEqual(refund.status_code, 403)
        self.assertEqual(self.client.patch(f"/api/v1/admin/staff/{self.cashier.pk}/", {"role": "MANAGER"}, format="json").status_code, 403)
        self.assertEqual(self.client.patch("/api/v1/auth/me/", {"role": "MANAGER"}, format="json").status_code, 200)
        self.assertEqual(User.objects.get(pk=self.cashier.pk).role, User.Role.CASHIER)
