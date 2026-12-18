"""Phase 11 checks: registers and cash shifts, POS sale and lookup, pickup at the till, receipts, UI and documents.

Usage:
    python -I docs/phase-status/checks/check_phase11.py [repo_root]

Prints one line per check (PASS / FAIL) and exits 1 if any check fails. Standard library only, plus the
project's own Django for the runtime part, which runs the Phase 11 tests on an in-memory SQLite database.
The MySQL race tests in commerce.test_pos are skipped there; the owner runs them (phase-11.md §4b).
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


# Registers, shifts and cash movements (D-08)
models = text("backend/operations/models.py")
for name in ("Register", "CashMovement", "StoreProfile", "DocumentSequence", "Receipt"):
    check(f"model: {name}", f"class {name}(models.Model):" in models)
check("model: shift keeps its register and review level", "till = models.ForeignKey(Register" in models and "review_level" in models)
check("model: a movement key is unique per shift", '"unique_cash_movement_key"' in models)
receipt_model = block(models, "class Receipt(models.Model):")
check("model: receipt keeps the store details as issued",
      all(f"store_{field} = models.CharField" in receipt_model for field in ("name", "address", "phone", "note")))
for migration in ("backend/operations/migrations/0004_registers_movements_receipts.py",
                  "backend/commerce/migrations/0010_variant_barcode.py"):
    path = ROOT / migration
    check(f"migration {path.name} exists with LF line endings", path.exists() and b"\r\n" not in path.read_bytes())

services = text("backend/operations/services.py")
opening = block(services, "def open_shift(")
check("shift: one open shift per cashier and per register, under a register lock",
      "_till(register, currency)" in opening and "select_for_update" in block(services, "def _till(")
      and "already has an open shift" in opening and "You already have an open cash shift" in opening)
check("shift: opening float in the register's currency, whole riel", "counts cash in" in opening and "whole_riel(" in opening)
check("shift: D-08 review levels (manager for any difference, owner above the limit)",
      "CashShift.Review.MANAGER" in block(services, "def review_level(") and "abs(difference) > limit" in services)
check("shift: unknown riel limit goes to the owner", "limit is None or" in block(services, "def review_level("))
check("shift: close records the expected count and an audit event",
      "totals(shift)" in block(services, "def close_shift(") and '"cash.shift_close"' in services)
movement = block(services, "def record_movement(")
check("movement: needs an open shift, a reason and a key", "select_for_update" in movement and "reason" in movement and "key" in movement)
settings = text("backend/smcs/settings.py")
check("settings: owner review limit in USD", "SMCS_CASH_OWNER_REVIEW_USD" in settings)
check("settings: lookup throttles", '"pos_lookup"' in settings and '"pickup_lookup"' in settings)

access = text("backend/commerce/access.py")
check("access: owner-only store, escalation and unlimited discount capabilities",
      all(f'"{name}"' in access for name in ("manage_store", "review_cash_escalations", "discount_pos_unlimited")))
check("access: cashier sells and fulfils but cannot discount",
      re.search(r'User\.Role\.CASHIER: \{[^}]*"create_pos"[^}]*\}', access) is not None
      and "discount_pos" not in re.search(r"User\.Role\.CASHIER: \{[^}]*\}", access).group(0))
views = text("backend/operations/views.py")
check("API: shift listing tells the till its discount limit", '"discount": {"allowed"' in views)
check("API: registers and store details need manage_store", views.count('require_capabilities(request.user, "manage_store")') >= 4)

# POS sale, lookup and pickup (shared order service)
commerce = text("backend/commerce/services.py")
cap = block(commerce, "def pos_discount_cap(")
check("discount: D-07 cashier none, manager a share of the sale, owner any amount",
      'allowed(actor, "discount_pos")' in cap and 'allowed(actor, "discount_pos_unlimited")' in cap and "SMCS_POS_DISCOUNT_RATE" in cap)
check("sale: receipts issued by the shared order service", "issue_receipt(" in commerce)
pos = text("backend/commerce/pos.py")
check("lookup: SKU, barcode, then a device serial or IMEI", "barcode" in block(pos, "def lookup_code(") and "DEVICE_CODE" in pos)
check("pickup: found by pickup reference, never a POS sale", "def find_pickup(" in pos and '"POS"' not in block(pos, "def find_pickup("))
check("QR cancel: releases an unpaid POS hold", "def cancel_pos_payment(" in pos)
pos_views = text("backend/commerce/pos_views.py")
check("lookup API: POST keeps identifiers out of URLs, throttled",
      "def post(" in block(pos_views, "class POSLookup(") and 'throttle_scope = "pos_lookup"' in pos_views)
check("pickup API: needs fulfil permission", 'allowed(request.user, "fulfill_orders")' in block(pos_views, "class POSPickupLookup("))
urls = text("backend/commerce/commerce_urls.py")
check("routes: lookup, open sales, pickup and receipt",
      all(route in urls for route in ('"pos/lookup/"', '"pos/sales/open/"', '"pos/pickup/"', '"orders/<int:pk>/receipt/"')))
receipts = text("backend/operations/receipts.py")
issue = block(receipts, "def issue_receipt(")
check("receipt: idempotent, numbered under a lock, store details copied",
      "existing" in issue and "select_for_update" in issue and "store_name=store.name" in issue)
document = block(text("backend/commerce/commerce_views.py"), "def receipt_document(")
check("receipt API: reprints read the issued copy, not today's store details",
      "receipt.store_name" in document and "StoreProfile" not in document)

tests = text("backend/commerce/test_pos.py")
check("tests: at least 15 Phase 11 tests", len(re.findall(r"^    def test_", tests, re.M)) >= 15)
check("tests: MySQL races skipped elsewhere, not faked",
      '@skipUnless(connection.vendor == "mysql"' in tests and "class POSConcurrencyTests(" in tests)
for phrase, name in [("def test_the_till_and_the_shop_share_the_last_unit", "the till and the shop share the last unit"),
                     ("def test_tender_must_cover_the_total", "insufficient cash"),
                     ("def test_a_resent_sale_completes_once", "duplicate completion"),
                     ('"TIMEOUT"', "payment timeout"), ("reprint", "reprint"),
                     ("def test_count_differences_go_to_a_manager_or_the_owner", "shift reconciliation"),
                     ("def test_cashier_and_customer_privileges", "cashier privilege denial")]:
    check(f"tests: {name}", phrase in tests)

# Frontend
logic = text("frontend/src/pos-logic.ts")
for name in ("checkTender", "discountCap", "addLine", "looksScanned", "saleBlocked", "countReview"):
    check(f"pos-logic: {name}", f"export function {name}(" in logic)
check("pos-logic: tests exist", "looksScanned" in text("frontend/src/pos-logic.test.ts"))
till = text("frontend/src/pos.tsx")
check("till: offline banner blocks sales", "Nothing is sold until the connection is back." in till and "function useOnline()" in till)
check("till: unknown result keeps the same key and offers Check again",
      "idempotency_key: key.current.value" in till and "Check again" in till and "lostConnection" in till)
check("till: keyboard shortcuts with a help dialog",
      all(key in till for key in ("'F2'", "'F4'", "'F6'", "'F9'")) and 'role="dialog" aria-modal="true"' in till)
check("till: scanner input caught anywhere on the page", "looksScanned(state.gaps)" in till)
check("shift panel and pickup panel", "export function ShiftPanel(" in text("frontend/src/pos-shift.tsx")
      and "export function PickupPanel(" in text("frontend/src/pos-pickup.tsx"))
receipt_page = text("frontend/src/receipt.tsx")
check("receipt page: titled Receipt, never a tax invoice", "tr('Receipt'" in receipt_page and "invoice" not in receipt_page.lower().replace("d-16", ""))
check("receipt page: print styles for an 80 mm roll", "@media print" in text("frontend/src/receipt.css") and "80mm" in text("frontend/src/receipt.css"))
check("admin: cash shift review and store settings",
      "export function CashShiftReview(" in text("frontend/src/storeSettings.tsx")
      and "export function StoreSettings(" in text("frontend/src/storeSettings.tsx"))
check("admin: barcode field in the catalog editor", "Barcode (optional)" in text("frontend/src/catalogAdmin.tsx"))

# Documents
register = text("docs/business/decision-register.md")
for decision in ("D-07", "D-08"):
    row = re.search(rf"^\| {decision} \|.*$", register, re.M)
    check(f"decision register: {decision} approved with evidence",
          row is not None and "| Approved |" in row.group(0) and "2026-12-16" in row.group(0) and "phase-11.md" in row.group(0))
row = re.search(r"^\| D-16 \|.*$", register, re.M)
check("decision register: D-16 stays Blocked with a Phase 11 note",
      row is not None and "**Blocked**" in row.group(0) and "Phase 11 (16 December 2026)" in row.group(0))
check("decision register: summary counts", "**15 Approved** · 25 Proposed · 7 Blocked" in register)
check("API guide: Phase 11 routes", "## Phase 11 POS, cash register and receipt API" in text("docs/api/README.md"))
check("runbook: cash shifts", "## Cash shifts and the register (Phase 11)" in text("docs/payments.md"))
check("README: till walk-through", "### Sell at the till" in text("README.md"))
report = text("docs/phase-status/phase-11.md")
for heading in ["## 1 Objective", "## 2 Owner decisions", "## 3 Changes", "## 4 Commands", "## 5 Acceptance",
                "## 6 Gate", "## 7 Examples", "## 8 Unresolved", "## 9 Commit message"]:
    check(f"phase-11.md: {heading}", heading in report)
check("phase-11.md: MySQL command for the owner", "DB_ENGINE" in report and "commerce.test_pos" in report)

# Runtime: the Phase 11 tests on SQLite (the MySQL race tests report as skipped)
manage = [sys.executable, str(ROOT / "backend" / "manage.py")]
env = {**os.environ, "DB_ENGINE": "sqlite", "DB_NAME": ":memory:", "DJANGO_DEBUG": "1", "SMCS_ENVIRONMENT": "test",
       "DJANGO_SECRET_KEY": secrets.token_urlsafe(60), "SMCS_ENABLE_MOCK_PAYMENTS": "1"}
tested = subprocess.run([*manage, "test", "commerce.test_pos", "--noinput", "--parallel", "1"], cwd=ROOT,
                        env=env, capture_output=True, text=True)
summary = re.search(r"Ran (\d+) tests?.*?\n\n(OK.*|FAILED.*)", tested.stderr, re.S)
check("runtime: Phase 11 tests pass; MySQL races skipped (3)",
      tested.returncode == 0 and summary is not None and "skipped=3" in summary.group(2), tested.stderr[-400:])

failed = [result for result in results if not result[0]]
for ok, name, detail in results:
    print(("PASS " if ok else "FAIL ") + name + (f" -- {detail}" if detail and not ok else ""))
print(f"RESULT {'FAIL' if failed else 'PASS'} ({len(results) - len(failed)} passed, {len(failed)} failed)")
sys.exit(1 if failed else 0)
