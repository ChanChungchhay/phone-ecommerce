"""Phase 10 checks: ABA PayWay KHQR adapter, callback, worker, owner-only settlement, UI and provider gate.

Usage:
    python -I docs/phase-status/checks/check_phase10.py [repo_root]

Prints one line per check (PASS / FAIL) and exits 1 if any check fails. Standard library only, plus the
project's own Django for the runtime part: it confirms the deployment boundary (no live gateway without
approval, no sandbox in production, no customer payment routes while PayWay is off) and runs the PayWay
contract tests. Nothing here contacts ABA: the contract tests use a fake transport.
"""
from __future__ import annotations

import os
import re
import secrets
import subprocess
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


def block(source: str, start: str) -> str:
    """The class or function that starts with `start`, up to the next top-level definition."""
    begin = source.find(start)
    if begin < 0:
        return ""
    following = re.search(r"^(class|def|@) ?", source[begin + len(start):], re.M)
    return source[begin: begin + len(start) + following.start()] if following else source[begin:]


# Adapter, written from the documented contract
payway = text("backend/commerce/payway.py")
check("adapter: module exists and names its source and read date",
      "developer.payway.com.kh" in payway and "16 December 2026" in payway)
check("adapter: sandbox and production hosts as documented",
      '"https://checkout-sandbox.payway.com.kh/"' in payway and '"https://checkout.payway.com.kh/"' in payway)
for path in ("payments/generate-qr", "payments/check-transaction-2", "payments/close-transaction"):
    check(f"adapter: documented path {path}", f"api/payment-gateway/v1/{path}" in payway)
sign = block(payway, "def sign(")
check("adapter: Base64 HMAC-SHA512 signature", "hashlib.sha512" in sign and "b64encode" in sign and "hmac.new" in sign)
create = block(payway, "    def create_payment(")
check("adapter: generate-qr hashes the documented field order",
      create.find("request.reference, amount") < create.find("PAYMENT_OPTION, callback") < create.find("request.currency,")
      < create.find("str(lifetime), self.cfg.qr_template") and "abapay_khqr" in payway)
check("adapter: no customer personal data sent to PayWay",
      not re.search(r'"(first_name|last_name|email|phone)":', create))
check("adapter: duplicate transaction ID is uncertain, not a refusal", '"403"' not in block(payway, "REFUSED = {"))
check("adapter: status names and codes must agree",
      '"APPROVED": (0, "SUCCESS")' in payway and '"CANCELLED": (7, "EXPIRED")' in payway and 'normalized = "UNKNOWN"' in payway)
check("adapter: discounts and partial payments cannot match an order", 'Decimal("-1")' in payway and "discount == 0" in payway)
transport = block(payway, "def post_json(")
check("adapter: verified TLS, no redirects, size cap, exact decimals",
      "ssl.create_default_context()" in transport and "_NoRedirect" in transport
      and "MAX_RESPONSE_BYTES" in transport and "parse_float=Decimal" in transport)
check("adapter: standard library transport only", not re.search(r"^import (requests|httpx)|^from (requests|httpx)", payway, re.M))
check("adapter: refunds switched off (owner decision)",
      "refunds=False" in payway and "raise GatewayError" in block(payway, "    def refund("))
log_line = block(payway, "    def _post(")
check("adapter: log line carries no key, hash, merchant or QR",
      "log.info" in log_line and not re.search(r"api_key|\[.hash.\]|merchant_id|qr", log_line.split("log.info", 1)[1].split(")", 1)[0]))
check("adapter: live use needs written approval and production",
      "SMCS_PAYWAY_LIVE_APPROVED" in payway and "refused in production" in payway)
check("adapter: settings problems surface in manage.py check", "@register(Tags.security)" in payway and '"smcs.W109"' in payway)

settings = text("backend/smcs/settings.py")
check("settings: PayWay off and sandbox by default",
      'env_flag("SMCS_PAYWAY_ENABLED", False)' in settings and '"SMCS_PAYWAY_ENVIRONMENT", "sandbox"' in settings
      and 'env_flag("SMCS_PAYWAY_LIVE_APPROVED", False)' in settings)
check("settings: no credential defaults",
      'os.environ.get("SMCS_PAYWAY_API_KEY", "")' in settings and 'os.environ.get("SMCS_PAYWAY_MERCHANT_ID", "")' in settings)
check("settings: callback and check throttles", '"payment_callback"' in settings and '"payment_check"' in settings)

# Integration with the Phase 09 payment core
gateways = text("backend/commerce/gateways.py")
check("gateways: PayWay selectable only when enabled",
      'if provider == "payway"' in gateways and "payway.enabled()" in gateways and "class ProviderRejected" in gateways)
services = text("backend/commerce/services.py")
check("services: KHQR maps to PayWay and is refused when off",
      'METHOD_PROVIDER = {"KHQR_MOCK": "mock", "KHQR": "payway"}' in services
      and 'payment_method == "KHQR" and not provider_enabled("payway")' in services)
check("services: KHQR refunds need the owner's capability",
      'attempt.provider == "payway" and not allowed(actor, "resolve_provider_payments")' in services)
check("access: owner-only capability resolve_provider_payments",
      '"resolve_provider_payments"' in text("backend/commerce/access.py"))
payments = text("backend/commerce/payments.py")
notify = block(payments, "def notify_payway(")
check("callback: recorded once, then a status check; never captures",
      "get_or_create" in notify and "verify_now" in notify and "_capture" not in notify and "apply_result" not in notify)
check("resolve: owner closes and re-checks before settling unpaid",
      "close_payment" in block(payments, "def resolve(") and '"resolve_provider_payments"' in block(payments, "def _resolver("))
check("capture: late unless the QR closed inside the hold", "_paid_within_hold" in block(payments, "def _capture("))
check("retry: PayWay needs room for a new QR", "_room_for_qr(order)" in block(payments, "def may_retry("))
jobs = text("backend/commerce/payment_jobs.py")
call = block(jobs, "def _call(")
check("worker: refusal fails the attempt; timeout checks the same reference",
      "except ProviderRejected" in call and "verify_status(reference" in call and call.count("create_payment(") == 1)
check("worker: closes the QR at hold end before the final check",
      call.find("close_payment(reference)") < call.rfind("verify_status(reference") and "_hold_over" in call)
check("worker: QR lifetime ends before the hold", "VERIFY_GRACE_MINUTES" in block(jobs, "def _lifetime("))
check("worker: command runs any enabled provider and can keep running",
      "enabled_providers()" in text("backend/commerce/management/commands/reconcile_payments.py")
      and '"--watch"' in text("backend/commerce/management/commands/reconcile_payments.py"))
models = text("backend/commerce/models.py")
check("model: payment handoff for the customer, not proof", "class PaymentHandoff(models.Model):" in models)
migration = ROOT / "backend/commerce/migrations/0009_payment_handoff.py"
check("migration 0009 exists with LF line endings", migration.exists() and b"\r\n" not in migration.read_bytes())

views = text("backend/commerce/commerce_views.py")
callback = block(views, "class PayWayCallback(APIView):")
check("callback view: no session, throttled, size-limited, 404 when off",
      "authentication_classes = []" in callback and "PayWayCallbackThrottle" in callback
      and "MAX_CALLBACK_BYTES" in callback and "raise Http404()" in callback)
check("order API: QR text never returned", "qr_string" not in block(views, "class PaymentHandoffSerializer("))
qr_view = block(views, "class PaymentQRImage(APIView):")
check("QR image: private, no-store", '"private, no-store"' in qr_view and "_my_orders(request.user)" in qr_view)
urls = text("backend/commerce/commerce_urls.py")
check("routes: customer payment routes only where KHQR can run",
      "if _SIMULATOR or settings.SMCS_PAYWAY_ENABLED:" in urls and "payments/payway/callback/" in urls)
check("routes: owner resolve route", 'path("payments/resolve/"' in urls)

tests = text("backend/commerce/test_payway.py")
check("tests: at least 20 PayWay contract tests", len(re.findall(r"^    def test_", tests, re.M)) >= 20)
check("tests: documented example replies used", "DOC_APPROVED" in tests and "DOC_WRONG_HASH" in tests)
check("tests: signature checked on a published vector", "RFC 4231" in tests)
sandbox = text("backend/commerce/test_payway_sandbox.py")
check("sandbox tests: skipped unless the owner opts in", "@skipUnless(OPTED_IN" in sandbox and "NOT RUN" in sandbox)

# Frontend
logic = text("frontend/src/checkout-logic.ts")
check("checkout: KHQR method offered from the server's choice", "'KHQR'" in logic and "khqr: KhqrMethod" in logic)
status = text("frontend/src/payment-status.tsx")
check("payment panel: provider QR, app link, other-device help, check button",
      "function ProviderCode" in status and "Open ABA Mobile" in status and "On a computer?" in status
      and "I have paid, check now" in status)
check("payment panel: sandbox labelled", "SANDBOX · NO REAL MONEY" in status)
state = text("frontend/src/payment-state.ts")
check("payment state: countdown to the provider expiry from the server clock",
      "payment_handoff?.expires_at ?? order.expires_at" in state and "server_time" in state)
check("payment state: success only from the server", "order.payment_status === 'PAID'" in state)
check("frontend: QR text never handled", all("qr_string" not in text(f"frontend/src/{name}")
                                              for name in ("api.ts", "payment-status.tsx", "customer.tsx")))
admin = text("frontend/src/paymentAdmin.tsx")
check("payment admin: owner-only KHQR settlement", "'payments/resolve/'" in admin and "Only the owner can settle" in admin)

# Documents
provider = text("docs/integrations/payment-provider.md")
for heading in ["## 1. Sources", "## 2. Contract SMCS relies on", "## 4. Gaps and assumptions",
                "## 5. Configuration", "## 6. Sandbox test plan (BLOCKED — NOT RUN)", "## 7. Manual settlement and refunds",
                "## 8. Daily reconciliation", "## 9. Production checklist"]:
    check(f"payment-provider.md: {heading}", heading in provider)
check("payment-provider.md: read date and no published version", "16 December 2026" in provider and "no version" in provider)
check("payment-provider.md: screenshot alone is never evidence", "screenshot alone is never evidence" in provider.lower())
register = text("docs/business/decision-register.md")
row = re.search(r"^\| D-34 \|.*$", register, re.M)
check("decision register: D-34 approved with evidence",
      row is not None and "| Approved |" in row.group(0) and "2026-12-16" in row.group(0) and "phase-10.md" in row.group(0))
for decision in ("D-35", "D-37"):
    row = re.search(rf"^\| {decision} \|.*$", register, re.M)
    check(f"decision register: {decision} stays Blocked with a Phase 10 note",
          row is not None and "**Blocked**" in row.group(0) and "Phase 10 (16 December 2026)" in row.group(0))
# The counts change as later phases approve decisions; check_phase00 checks them against the rows.
check("decision register: summary counts", re.search(r"\*\*\d+ Approved\*\* · \d+ Proposed · \d+ Blocked", register) is not None)
check("ADR-0005: Phase 10 section", "## Phase 10 implementation" in text("docs/architecture/adr/ADR-0005-payment-gateway-adapter.md"))
check("API guide: Phase 10 routes", "## Phase 10 KHQR provider API (ABA PayWay)" in text("docs/api/README.md"))
check("runbook: PayWay mode", "## ABA PayWay mode (Phase 10)" in text("docs/payments.md"))
check("env examples: PayWay off", "SMCS_PAYWAY_ENABLED=0" in text(".env.example") and "SMCS_PAYWAY_ENABLED=0" in text(".env.staging.example"))
check("staging compose: PayWay pinned off", "SMCS_PAYWAY_ENABLED: '0'" in text("compose.staging.yaml"))
report = text("docs/phase-status/phase-10.md")
for heading in ["## 1 Objective", "## 2 Owner decisions", "## 3 Changes", "## 4 Commands", "## 5 Acceptance",
                "## 6 Sandbox gate", "## 7 Examples", "## 8 Unresolved", "## 9 Commit message"]:
    check(f"phase-10.md: {heading}", heading in report)

# Runtime: the deployment boundary, then the contract tests (fake transport, no network)
BOUNDARY = """
from django.urls import Resolver404, resolve
from commerce import payway
from commerce.gateways import GatewayError, gateway_for
from commerce.services import khqr_method
expect_live = {expect_live}
try:
    gateway_for("payway")
    selectable = True
except GatewayError:
    selectable = False
assert selectable == expect_live, (selectable, payway.problems())
assert khqr_method() == ("KHQR" if expect_live else None), khqr_method()
for path in ("/api/v1/orders/1/payments/retry/", "/api/v1/orders/1/payments/check/", "/api/v1/orders/1/payments/qr/",
             "/api/v1/payments/payway/callback/", "/api/v1/payments/mock/confirm/"):
    try:
        resolve(path)
        routed = True
    except Resolver404:
        routed = False
    assert routed == ({routes} and "mock" not in path), path
print("ok")
"""
manage = [sys.executable, str(ROOT / "backend" / "manage.py")]
base = {**os.environ, "DB_ENGINE": "sqlite", "DB_NAME": ":memory:", "DJANGO_DEBUG": "0",
        "DJANGO_SECRET_KEY": secrets.token_urlsafe(60), "STOREFRONT_ORIGIN": "https://shop.example.test",
        "DJANGO_ALLOWED_HOSTS": "shop.example.test", "SMCS_ENABLE_MOCK_PAYMENTS": "1",
        # Placeholders for configuration checks only. Nothing is sent anywhere.
        "SMCS_PAYWAY_MERCHANT_ID": "CHECKONLY", "SMCS_PAYWAY_API_KEY": "check-only-placeholder",
        "SMCS_PAYWAY_QR_TEMPLATE": "CHECKONLY"}
cases = [
    ("staging with PayWay off exposes no customer payment routes", {"SMCS_ENVIRONMENT": "staging"}, False, False),
    ("production refuses the sandbox gateway", {"SMCS_ENVIRONMENT": "production", "SMCS_PAYWAY_ENABLED": "1"}, False, True),
    ("production refuses live use without written approval",
     {"SMCS_ENVIRONMENT": "production", "SMCS_PAYWAY_ENABLED": "1", "SMCS_PAYWAY_ENVIRONMENT": "production"}, False, True),
    ("staging refuses the live host even when approved",
     {"SMCS_ENVIRONMENT": "staging", "SMCS_PAYWAY_ENABLED": "1", "SMCS_PAYWAY_ENVIRONMENT": "production",
      "SMCS_PAYWAY_LIVE_APPROVED": "1"}, False, True),
    ("staging may use the sandbox once configured", {"SMCS_ENVIRONMENT": "staging", "SMCS_PAYWAY_ENABLED": "1"}, True, True),
]
for name, extra, live, routes in cases:
    run = subprocess.run([*manage, "shell", "-c", BOUNDARY.format(expect_live=live, routes=routes)], cwd=ROOT,
                         env={**base, **extra}, capture_output=True, text=True)
    check(f"runtime: {name}", run.returncode == 0 and "ok" in run.stdout, (run.stderr or run.stdout)[-300:])
tested = subprocess.run([*manage, "test", "commerce.test_payway", "commerce.test_payway_sandbox", "--noinput"], cwd=ROOT,
                        env={**base, "DJANGO_DEBUG": "1", "SMCS_ENVIRONMENT": "test", "SMCS_PAYWAY_SANDBOX_TESTS": ""},
                        capture_output=True, text=True)
summary = re.search(r"Ran (\d+) tests?.*?\n\n(OK.*|FAILED.*)", tested.stderr, re.S)
check("runtime: PayWay contract tests pass; sandbox tests NOT RUN (skipped)",
      tested.returncode == 0 and summary is not None and "skipped=5" in summary.group(2), tested.stderr[-400:])

failed = [result for result in results if not result[0]]
for ok, name, detail in results:
    print(("PASS " if ok else "FAIL ") + name + (f" -- {detail}" if detail and not ok else ""))
print(f"RESULT {'FAIL' if failed else 'PASS'} ({len(results) - len(failed)} passed, {len(failed)} failed)")
sys.exit(1 if failed else 0)
