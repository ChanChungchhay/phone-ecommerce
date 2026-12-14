"""Cookie sessions for the API (ADR-0003, Phase 04).

Customers and staff sign in through the same API. The session cookie is HttpOnly, so page scripts cannot
read it, and every unsafe request must carry the CSRF header. Staff sessions end after an idle period and
after an absolute lifetime; customer sessions last a fixed number of days.
"""

import time

from django.conf import settings
from django.contrib.auth import login, logout
from drf_spectacular.authentication import SessionScheme
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import AuthenticationFailed

from .models import AuditEvent, User

SIGNED_IN_AT = "smcs_signed_in_at"


def is_staff_account(user):
    return user.is_superuser or user.is_staff or user.role != User.Role.CUSTOMER


def start_session(request, user):
    """Signs the user in on this device. Django issues a new session key and a new CSRF token."""
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    request.session[SIGNED_IN_AT] = int(time.time())
    if is_staff_account(user):
        request.session.set_expiry(settings.SMCS_STAFF_IDLE_MINUTES * 60)
    else:
        request.session.set_expiry(settings.SMCS_CUSTOMER_SESSION_DAYS * 24 * 3600)


def end_session(request):
    logout(request)


def enforce_csrf(request):
    """CSRF check for endpoints that run before anyone is signed in (sign-in, registration, recovery)."""
    SessionAuthentication().enforce_csrf(request)


class AppSessionAuthentication(SessionAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)  # Also rejects unsafe requests without a valid CSRF token.
        if result is None:
            return None
        user = result[0]
        if is_staff_account(user):
            session = request._request.session
            if time.time() - session.get(SIGNED_IN_AT, 0) > settings.SMCS_STAFF_SESSION_HOURS * 3600:
                session.flush()
                AuditEvent.objects.create(actor=user, action="SESSION_EXPIRED", target=f"user:{user.pk}", details={"reason": "absolute_lifetime"})
                raise AuthenticationFailed("Your session has ended. Sign in again.", code="session_expired")
            # Each request restarts the staff idle timer. This also applies the staff limit after a customer is promoted.
            session.set_expiry(settings.SMCS_STAFF_IDLE_MINUTES * 60)
        return result

    def authenticate_header(self, request):
        # A header makes DRF answer 401 (not 403) when no one is signed in, so the app can tell "signed out" from "not allowed".
        return 'Session realm="SMCS"'


class AppSessionScheme(SessionScheme):
    """Describes the session cookie in the OpenAPI schema (registered when this module is imported)."""

    target_class = "commerce.sessions.AppSessionAuthentication"
