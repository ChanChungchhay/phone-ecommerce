"""Phase 06 consistency checks: purchasing, serialized inventory and the stock transaction engine.

Usage:
    python -I docs/phase-status/checks/check_phase06.py [repo_root]

Read-only. Prints one line per check (PASS / FAIL) and exits 1 if any check fails. Standard library only.
It checks that the stock rules recorded in phase-06.md are wired up in code, tests and documents.
The behaviour itself is proven by backend/commerce/test_inventory.py (MySQL races included) and the
browser checks in the report.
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


# Data model and migration
models = text("backend/commerce/models.py")
for name in ["reserved_within_stock", "average_cost_nonnegative", "unique_stock_adjustment_request",
             "unique_stock_action_reference", "stock_action_positive_quantity", "movement_balance_idx"]:
    check(f"models: constraint or index {name}", f'name="{name}"' in models)
check("models: balances keep a moving average cost", "average_cost = models.DecimalField(max_digits=18, decimal_places=4" in models)
check("models: each device keeps its receipt cost", re.search(r"unit_cost = models\.DecimalField\(max_digits=14", models) is not None)
check("models: identifier values are unique", "value = models.CharField(max_length=100, unique=True)" in models)
check("models: movements record quarantined before and after",
      "before_quarantined = models.PositiveIntegerField" in models and "after_quarantined = models.PositiveIntegerField" in models)
check("models: movements are append-only (queryset and instance)",
      "class AppendOnlyQuerySet(" in models and "objects = AppendOnlyQuerySet.as_manager()" in models
      and "raise AppendOnlyError" in models)
check("models: StockAction kinds", all(kind in models for kind in ['QUARANTINE = "QUARANTINE"', 'RESTOCK = "RESTOCK"', 'WRITE_OFF = "WRITE_OFF"']))
migration = text("backend/commerce/migrations/0005_stock_engine_costing.py")
numbering = migration.find("migrations.RunPython(number_existing_adjustments")
unique_match = re.search(r"name=['\"]unique_stock_adjustment_request['\"]", migration)
unique = unique_match.start() if unique_match else -1
check("migration 0005: existing adjustments get references before the unique constraint",
      0 <= numbering < unique, f"RunPython at {numbering}, constraint at {unique}")

# One writer of balances
stock = text("backend/commerce/stock.py")
check("stock engine: guarded update refuses negative stock and reserved above on hand",
      "if min(after) < 0 or after[1] > after[0]:" in stock
      and "pk=balance.pk, on_hand=before[0], reserved=before[1], quarantined=before[2]," in stock)
check("stock engine: balances locked in ascending variant order",
      'Inventory.objects.select_for_update().filter(variant_id__in=set(variant_ids)' in stock and '.order_by("variant_id")' in stock)
check("stock engine: MySQL lock timeout and deadlock replayed, then 409",
      "LOCK_ERROR_CODES = {1205, 1213}" in stock and "def run_with_lock_retry(" in stock and "The database was busy." in stock)
check("stock engine: reconciliation covers devices, open orders and the ledger",
      all(part in stock for part in ["def reconcile(", "HOLDING_STATUSES", "def _ledger_gaps("]))
# Assignments to a balance attribute, or a queryset .update() that sets one. Filters such as
# .exclude(on_hand=F(...)) only read.
writes = re.compile(r"\.(on_hand|reserved|quarantined)\s*[-+]?=[^=]|\.update\([^)]*\b(on_hand|reserved|quarantined)\s*=")
offenders = []
for path in sorted((ROOT / "backend").rglob("*.py")):
    relative = path.relative_to(ROOT).as_posix()
    if "/migrations/" in relative or "/test_" in relative or relative.endswith("commerce/stock.py") or "/.venv/" in relative:
        continue
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if writes.search(line):
            offenders.append(f"{relative}:{number}")
check("only commerce/stock.py writes balance quantities", not offenders, ", ".join(offenders[:5]))
services = text("backend/commerce/services.py")
check("orders use the engine and snapshot the sale cost", "apply_movement(" in services and "sale_cost(" in services)
check("expiry never releases payment-uncertain holds", "def expired_holds_awaiting_payment(" in services
      and "Expired reservations left for payment review" in text("backend/commerce/management/commands/expire_smcs_orders.py"))
check("check_stock command", "reconcile(full=" in text("backend/commerce/management/commands/check_stock.py"))

# Services and API
inventory = text("backend/commerce/inventory_services.py")
check("receipts: a reused reference with a different body is refused",
      "This receipt reference was already used for different quantities or devices." in inventory)
check("receipts: IMEIs need a valid check digit", "def luhn_valid(" in inventory and "luhn_valid(imei)" in text("backend/commerce/inventory_views.py"))
check("counts: a second person approves; only the owner may approve their own",
      "def may_approve_own(" in inventory and "not may_approve_own(actor)" in inventory
      and "not may_approve_own(actor)" in text("backend/commerce/serialized_counts.py"))
views = text("backend/commerce/inventory_views.py")
check("API: balances are read-only (list view, no balance writes)",
      "class InventoryListView(generics.ListAPIView):" in views and not re.search(r"class Inventory\w*View\(generics\.\w*Update", views))
check("API: identifiers masked unless the caller receives stock or the device is on sale",
      "def see_full_identifiers(" in views and "mask_identifier(" in views)
check("API: costs only with see_cost", views.count('"see_cost"') >= 3)
check("API: stock writes go through the lock retry", views.count("run_with_lock_retry(") >= 4)
urls = text("backend/smcs/urls.py")
for path in ["api/v1/admin/inventory/reconciliation/", "api/v1/admin/inventory/<int:pk>/actions/", "api/v1/admin/units/<int:pk>/",
             "api/v1/admin/suppliers/<int:pk>/", "api/v1/admin/purchases/<int:pk>/", "api/v1/admin/purchases/<int:pk>/close/"]:
    check(f"urls: {path}", f'"{path}"' in urls)
settings = text("backend/smcs/settings.py")
check("schema: enum names pinned for the new kind field",
      '"StockActionKind": "commerce.models.StockAction.Kind"' in settings and '"KindEnum": "commerce.models.SpecDefinition.Kind"' in settings)

# Tests
tests = text("backend/commerce/test_inventory.py")
for name in ["test_fulfilling_one_of_three_reservations_gives_9_2_7_and_releases_reconcile", "test_multi_item_checkout_is_all_or_nothing",
             "test_engine_and_database_refuse_negative_or_over_reserved_stock", "test_movements_are_append_only",
             "test_catalog_editor_cannot_change_stock", "test_partial_receipts_quarantine_costs_and_idempotency", "test_identifier_rules",
             "test_supplier_and_purchase_permissions", "test_moving_average_and_sale_cost_snapshot", "test_cost_is_hidden_without_cost_access",
             "test_counts_need_a_second_person_except_the_owner_and_are_idempotent", "test_quarantine_restock_and_write_off",
             "test_serialized_quarantine_moves_one_available_device", "test_reconciliation_reports_each_kind_of_mismatch",
             "test_inventory_filters_units_and_masking", "test_lock_errors_are_replayed_then_reported_as_busy", "test_demo_seed_stock_reconciles",
             "test_quarantine_and_checkout_cannot_both_take_the_last_unit", "test_repeated_receipt_and_fulfilment_apply_once",
             "test_identifier_collision_between_two_receipts", "test_opposite_order_carts_do_not_deadlock_or_oversell",
             "test_count_approval_and_checkout_keep_the_invariant", "test_deadlock_victim_is_replayed"]:
    check(f"test_inventory: {name}", f"def {name}(" in tests)
check("test_inventory: race tests use independent connections on MySQL", "class InventoryConcurrencyTests(InventoryFixtures, TransactionTestCase):" in tests
      and 'connection.vendor == "mysql"' in tests)

# Frontend
admin = text("frontend/src/admin.tsx")
screens = text("frontend/src/inventoryAdmin.tsx")
check("admin uses the Phase 06 inventory module",
      "import { InventoryAdmin, PurchasingAdmin } from './inventoryAdmin';" in admin
      and not re.search(r"function (Stock|Units|MovementHistory|Adjustments|Purchases)\(", admin))
check("old receiving component removed", not (ROOT / "frontend/src/receiptDevices.tsx").exists())
check("inventory screens: no balance edits", not re.search(r"admin/inventory/[^'`]*['`][^)]*method: 'PATCH'", screens))
for part in ["function ReceiveForm(", "function DeviceDetail(", "function MovementList(", "function CustodyActions(",
             "function QuantityCounts(", "function Reconciliation(", "function Suppliers(", "function CreatePurchase("]:
    check(f"inventory screens: {part}", part in screens)
single = re.findall(r"\btr\((['`])(?:(?!\1).)*\1\)", screens)
check("inventory screens: every tr() call has English and Khmer text", not single, str(single[:3]))
scan = text("frontend/src/stockInput.ts")
check("scanner: last device keeps taking IMEIs, extra devices refused",
      "export function canScan(" in scan and "if (rows.length >= due) return rows;" in scan)
check("scanner: unit tests", "describe('applyScan'" in text("frontend/src/stockInput.test.ts"))
check("serialized counts: owner may review their own", "user?.role.toUpperCase() === 'OWNER'" in text("frontend/src/SerializedCount.tsx"))

# Documents
register = text("docs/business/decision-register.md")
row = re.search(r"^\| D-18 \|.*$", register, re.M)
check("decision register: D-18 approved with date and evidence",
      row is not None and "| Approved |" in row.group(0) and "2026-12-15" in row.group(0) and "phase-06.md" in row.group(0))
# The counts change as later phases approve decisions; check_phase00.py checks them against the rows.
check("decision register: summary counts present", re.search(r"\*\*\d+ Approved\*\* · \d+ Proposed · \d+ Blocked", register) is not None)
api = text("docs/api/README.md")
check("API guide: inventory and purchasing as built", "## Inventory and purchasing (as built in Phase 06)" in api)
check("ADR-0002: Phase 06 outcome", "## Phase 06 outcome" in text("docs/architecture/adr/ADR-0002-shared-stock-engine.md"))
report = text("docs/phase-status/phase-06.md")
for heading in ["## 1 Objective", "## 2 Owner decisions", "## 3 Changes", "## 4 Commands", "## 5 Acceptance", "## 7 Unresolved"]:
    check(f"phase-06.md: {heading}", heading in report)

failed = [result for result in results if not result[0]]
for ok, name, detail in results:
    print(("PASS " if ok else "FAIL ") + name + (f" -- {detail}" if detail and not ok else ""))
print(f"RESULT {'FAIL' if failed else 'PASS'} ({len(results) - len(failed)} passed, {len(failed)} failed)")
sys.exit(1 if failed else 0)
