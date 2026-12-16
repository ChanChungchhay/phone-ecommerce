"""Phase 04 consistency checks: authentication, RBAC and account security.

Usage:
    python -I docs/phase-status/checks/check_phase04.py [repo_root]

Read-only. Prints one line per check (PASS / FAIL) and exits 1 if any check fails. Standard library only.
It checks that the sign-in design is wired up as recorded in ADR-0003 and that no browser-stored sign-in
secret is left. The behaviour itself is proven by backend/commerce/test_auth.py and the frontend unit tests.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]
results: list[tuple[bool, str, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((bool(ok), name, detail))


def text(relative: str) -> str:
    path = ROOT / relative
    return path.read_text(encoding="utf-8") if path.exists() else ""


# Backend settings and routes
settings = text("backend/smcs/settings.py")
check("settings: session authentication is the only API authenticator",
      '"DEFAULT_AUTHENTICATION_CLASSES": ["commerce.sessions.AppSessionAuthentication"]' in settings)
check("settings: DRF token app removed", "rest_framework.authtoken" not in settings)
for name in ["SESSION_COOKIE_NAME = \"smcs_session\"", "SESSION_COOKIE_HTTPONLY = True", 'SESSION_COOKIE_SAMESITE = "Lax"',
             "SESSION_COOKIE_SECURE = True", "CSRF_COOKIE_SECURE = True"]:
    check(f"settings: {name}", name in settings)
for name, default in [("SMCS_STAFF_IDLE_MINUTES", "30"), ("SMCS_STAFF_SESSION_HOURS", "12"), ("SMCS_CUSTOMER_SESSION_DAYS", "14"),
                      ("SMCS_LOGIN_FAILURE_LIMIT", "5"), ("SMCS_LOGIN_FAILURE_MINUTES", "15")]:
    check(f"settings: {name} defaults to {default}", f'env_positive_int("{name}", "{default}")' in settings)
    check(f".env.example and development.md list {name}", name in text(".env.example") and name in text("docs/development.md"))
check("settings: password reset links expire after 30 minutes by default", 'env_positive_int("DJANGO_PASSWORD_RESET_TIMEOUT", "1800")' in settings)

urls = text("backend/smcs/urls.py")
for route in ["auth/csrf/", "auth/session/", "auth/login/", "auth/register/", "auth/logout/", "auth/me/", "auth/password/",
              "auth/recovery/", "auth/reset/", "admin/staff/"]:
    check(f"urls: api/v1/{route}", f'"api/v1/{route}"' in urls)

sessions = text("backend/commerce/sessions.py")
check("sessions: staff absolute lifetime is enforced", "SMCS_STAFF_SESSION_HOURS" in sessions and "session.flush()" in sessions)
check("sessions: 401 challenge header for signed-out requests", "def authenticate_header" in sessions)

views = text("backend/commerce/account_views.py")
check("views: no token issued or returned", "Token.objects" not in views and '"token":' not in views.replace('"token": token', ""))
check("views: sign-in, registration and recovery enforce CSRF", "enforce_csrf(request)" in views)
check("views: staff sign-in refuses customer accounts", 'credentials["staff"] and not is_staff_account(user)' in views)
check("views: owner role cannot be assigned", "Owner accounts are managed by the deployment operator." in views)
check("views: manage_roles cannot be delegated", 'CAPABILITIES - {"manage_roles"}' in views)
check("views: owner accounts are outside the staff API", '.exclude(role=User.Role.OWNER)' in views)

audit_actions = set(re.findall(r'"((?:SIGN|SESSION|ACCOUNT|PASSWORD|STAFF)_[A-Z_]+)"', views + text("backend/commerce/security_audit.py") + sessions))
for action in ["SIGN_IN", "SIGN_OUT", "SIGN_IN_FAILED", "SESSION_EXPIRED", "ACCOUNT_REGISTERED", "PASSWORD_RESET_REQUESTED",
               "PASSWORD_RESET_REJECTED", "PASSWORD_RESET_COMPLETED", "PASSWORD_CHANGED", "STAFF_CREATED",
               "STAFF_PERMISSIONS_UPDATED", "STAFF_DEACTIVATED", "STAFF_REACTIVATED"]:
    check(f"audit action {action} is recorded", action in audit_actions)
check("apps: sign-in audit receivers are connected", "security_audit" in text("backend/commerce/apps.py"))
check("logs: session cookie value is redacted", "smcs_session" in text("backend/smcs/logs.py"))

tests = text("backend/commerce/test_auth.py")
for case in ["test_sign_in_sets_an_httponly_lax_cookie_and_returns_no_secret", "test_sign_in_replaces_a_planted_session_key",
             "test_staff_session_ends_after_idle_time", "test_staff_session_ends_after_its_absolute_lifetime_even_when_busy",
             "test_sign_in_registration_and_recovery_need_the_csrf_header", "test_signed_in_unsafe_requests_need_the_rotated_token",
             "test_repeated_failures_lock_the_account_for_a_while", "test_unknown_accounts_answer_like_known_ones",
             "test_expired_and_reused_reset_links_are_rejected", "test_password_change_keeps_this_device_and_ends_the_others",
             "test_owner_creates_a_restricted_cashier", "test_only_the_owner_manages_staff", "test_owner_accounts_cannot_be_changed_through_the_api",
             "test_deactivating_staff_signs_them_out", "test_customers_reach_only_their_own_records", "test_profile_updates_cannot_raise_privileges",
             "test_cashier_responses_never_include_cost", "test_cashier_cannot_refund_or_change_access"]:
    check(f"test_auth.py: {case}", f"def {case}(" in tests)

# Frontend
source = {path.name: path.read_text(encoding="utf-8") for path in (ROOT / "frontend/src").glob("*.ts*")}
app_code = {name: code for name, code in source.items() if ".test." not in name}
# Phase 08: checkout.tsx keeps one sessionStorage entry, the order attempt (idempotency key and a request
# fingerprint, no credentials or contact details). No other app file may write to sessionStorage.
session_writes = {name: re.findall(r"sessionStorage\.setItem\(([^,]+),", code) for name, code in app_code.items()}
check("frontend: no Authorization header or stored token in app code",
      not any(re.search(r"Authorization|getToken|setToken", code) for code in app_code.values())
      and all(not writes or (name == "checkout.tsx" and set(writes) == {"ATTEMPT_KEY"}) for name, writes in session_writes.items()))
check("frontend: localStorage holds preferences only (store.tsx useSaved)",
      all("localStorage" not in code for name, code in app_code.items() if name != "store.tsx"))
api = source.get("api.ts", "")
check("api.ts: unsafe requests send X-CSRFToken", "headers.set('X-CSRFToken'" in api)
check("api.ts: ended sessions raise the signed-out event", "dispatchEvent(new Event(SIGNED_OUT))" in api)
check("store.tsx: start-up asks auth/session/", "'auth/session/'" in source.get("store.tsx", ""))
check("access.ts: sign-in redirects use the nextPath allowlist", "export function nextPath(" in source.get("access.ts", ""))
check("customer and staff sign-in use nextPath", source.get("auth.tsx", "").count("nextPath(") == 2)
check("main.tsx: staff sign-in route", 'path="staff/sign-in"' in source.get("main.tsx", ""))
check("auth.tsx: password show/hide switch", "aria-pressed={shown}" in source.get("auth.tsx", ""))
check("admin.tsx: owner can add staff", "'admin/staff/', { json:" in source.get("admin.tsx", ""))
check("vite.config.ts: dev proxy keeps the Host header", "changeOrigin: false" in text("frontend/vite.config.ts"))
for name, cases in [("access.test.ts", ["nextPath", "staffHome"]), ("api.test.ts", ["cookieValue", "isCsrfFailure"])]:
    for case in cases:
        check(f"{name}: tests {case}", f"describe('{case}'" in source.get(name, ""))

# Documentation
adr = text("docs/architecture/adr/ADR-0003-session-authentication.md")
check("ADR-0003 accepted with the Phase 04 outcome", "**Status:** Accepted" in adr and "## Phase 04 outcome" in adr)
report = text("docs/phase-status/phase-04.md")
check("phase-04.md exists with owner decisions and acceptance checklist", "## 2 Owner decisions" in report and "## 5 Acceptance checklist" in report)

failed = [entry for entry in results if not entry[0]]
for ok, name, detail in results:
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  ({detail})" if detail and not ok else ""))
print(f"{len(results) - len(failed)} passed, {len(failed)} failed")
sys.exit(1 if failed else 0)
