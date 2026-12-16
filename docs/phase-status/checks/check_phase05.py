"""Phase 05 consistency checks: catalog, variants, specifications, media and compatibility.

Usage:
    python -I docs/phase-status/checks/check_phase05.py [repo_root]

Read-only. Prints one line per check (PASS / FAIL) and exits 1 if any check fails. Standard library only.
It checks that the catalog rules recorded in phase-05.md are wired up in code, tests and documents.
The behaviour itself is proven by backend/commerce/test_catalog.py and the browser checks in the report.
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
check("models: SpecDefinition with key, labels, kind and unit",
      all(part in models for part in ["class SpecDefinition(models.Model):", "label_km", "class Kind(models.TextChoices):", "unit = models.CharField"]))
check("models: products have archived_at", "archived_at = models.DateTimeField(null=True, blank=True, db_index=True)" in models)
for name in ["product_archived_unpublished", "variant_attributes_unique", "variant_price_nonnegative", "variant_cost_nonnegative"]:
    check(f"models: constraint {name}", f'name="{name}"' in models)
check("models: SKU unique", re.search(r"sku = models\.CharField\([^)]*unique=True", models) is not None)
migration = text("backend/commerce/migrations/0004_catalog_specs_archive.py")
operations = migration.split("operations = [", 1)[-1]
check("migration 0004: duplicate-variant check runs before any schema change",
      operations.strip().splitlines()[1:2] == ["        migrations.RunPython(refuse_duplicate_variants, migrations.RunPython.noop),"],
      operations.strip().splitlines()[1:2].__repr__())
check("migration 0004: free-form spec names become definitions, reversibly",
      "migrations.RunPython(specs_to_definitions, definitions_to_specs)" in migration)

# API rules
views = text("backend/commerce/catalog_views.py")
check("public catalog: published, not archived, with a priced active variant",
      "filter(published=True, archived_at__isnull=True, minimum_price__isnull=False)" in views)
check("public catalog: compatible products filtered to published, not archived",
      "compatible.filter(published=True, archived_at__isnull=True)" in views)
check("public units: archived products excluded", "product__archived_at__isnull=True, active=True" in views)
variant_fields = re.search(r"class VariantSerializer\(.*?fields = \[(.*?)\]", views, re.S)
check("public variant fields exclude cost", variant_fields is not None and "cost" not in variant_fields.group(1))
unit_fields = re.search(r"class UsedUnitSerializer\(.*?fields = \[(.*?)\]", views, re.S)
check("public unit fields exclude serial and IMEI",
      unit_fields is not None and not re.search(r"serial|imei|identifier", unit_fields.group(1)))
check("staff without cost access get AdminProductSerializer",
      'StaffProductSerializer if allowed(self.request.user, "see_cost") else AdminProductSerializer' in views)
for name in ["def validate_specifications", "def validate_compatible_products", "def _check_publishable",
             "def _refuse_duplicate_configurations", '"CATALOG_ARCHIVED" if archive else "CATALOG_RESTORED"',
             'min_value=Decimal("0.01")', "KHR amounts must use whole riel."]:
    check(f"catalog_views: {name}", name in views)
check("reference data: slugs and keys read-only on edit, no delete",
      'http_method_names = ["get", "patch", "head", "options"]' in views and "serializer.fields[self.lookup_field].read_only = True" in views)
urls = text("backend/smcs/urls.py")
for path in ["api/v1/admin/brands/<slug:slug>/", "api/v1/admin/categories/<slug:slug>/",
             "api/v1/admin/spec-definitions/", "api/v1/admin/spec-definitions/<str:key>/"]:
    check(f"urls: {path}", f'"{path}"' in urls)
services = text("backend/commerce/services.py")
# Phase 08 moved the sellable-variant query from services.py into pricing.py, which checkout calls.
check("checkout refuses archived products", "active=True, product__archived_at__isnull=True" in services + text("backend/commerce/pricing.py")
      and "sellable_variants(" in services)
media = text("backend/commerce/media.py")
check("uploads: re-encoded to WebP under a random name", "uuid4().hex}.webp" in media and 'format="WEBP"' in media)
check("uploads: size and pixel limits", "MAX_UPLOAD_BYTES = 4 * 1024 * 1024" in media and "MAX_PHOTO_PIXELS" in media)

# Fixtures
seed = text("backend/commerce/management/commands/seed_demo.py")
check("seed: spec definitions", "SPEC_DEFINITIONS = [" in seed and "create_spec_definitions()" in seed)
check("seed: used units with an unknown battery reading", '("B", None)' in seed)
check("seed: archived product and phone-specific draft accessory",
      '"archived": True' in seed and '"compatible_with": ["iphone-16-pro"]' in seed)
check("seed: out-of-stock variant", '"quantity": 0' in seed)
check("seed: still refuses to run with debug off", "if not settings.DEBUG:" in seed)

# Tests
tests = text("backend/commerce/test_catalog.py")
for name in ["test_sku_is_unique_case_insensitively_and_in_the_database", "test_prices_must_be_positive_and_riel_whole",
             "test_duplicate_configuration_is_rejected_in_one_request", "test_database_rejects_duplicate_configuration",
             "test_archive_unpublishes_keeps_history_and_restores", "test_archived_products_cannot_be_sold",
             "test_only_catalog_managers_can_write", "test_unsafe_content_and_names_are_rejected_or_discarded",
             "test_public_endpoints_show_only_published_current_products", "test_accessory_is_compatible_only_with_mapped_models",
             "test_public_list_query_count_does_not_grow_with_products", "test_catalog_lookups_are_indexed",
             "test_public_views_exclude_cost_and_device_identifiers", "test_values_follow_their_definitions_and_null_means_unknown",
             "test_demo_catalog_covers_phase_05_cases_and_is_repeatable"]:
    check(f"test_catalog: {name}", f"def {name}(" in tests)

# Frontend
admin = text("frontend/src/admin.tsx")
editor = text("frontend/src/catalogAdmin.tsx")
check("admin uses the Phase 05 catalog module", "import { CatalogAdmin } from './catalogAdmin';" in admin and "function CatalogAdmin()" not in admin)
check("catalog editor: no stock quantity fields", not re.search(r"on_hand|reserved|quantity", editor))
check("catalog editor: confirmation is a modal dialog with Cancel focused first",
      "dialog.showModal();" in editor and "cancel.current?.focus();" in editor)
for part in ["function ReferenceData(", "Not stated", "Compatible with", "Archived", "publish-checklist", "bulk-bar"]:
    check(f"catalog editor: {part}", part in editor)
single = re.findall(r"\btr\((['`])(?:(?!\1).)*\1\)", editor)
check("catalog editor: every tr() call has English and Khmer text", not single, str(single[:3]))
photos = text("frontend/src/photoLinks.tsx")
check("photo field: preview with move and remove buttons", all(part in photos for part in ["photo-order", "later`", "earlier`", "Remove photo"]))
# Phase 07 split the shop into catalog.tsx (cards, compare) and product.tsx (detail page); read both.
shop = text("frontend/src/catalog.tsx") + text("frontend/src/product.tsx")
check("shop: spec labels from definitions and unknown values shown as unknown",
      ("useSpecDefinitions" in shop or "useSpecText" in shop) and "tr('Unknown', 'មិនស្គាល់')" in shop)
check("shop: comparison marks differences", "differs-tag" in shop and "Show only differences" in shop)
check("shop: used-unit labels never hide unknown battery health", "Battery health unknown" in shop)
store = text("frontend/src/store.tsx")
check("bag: one currency per order (D-10)", "D-10: each item is priced in USD or KHR" in store)

# Documents
register = text("docs/business/decision-register.md")
for decision in ["D-10", "D-31"]:
    row = re.search(rf"^\| {decision} \|.*$", register, re.M)
    check(f"decision register: {decision} approved with date and evidence",
          row is not None and "| Approved |" in row.group(0) and "2026-12-14" in row.group(0) and "phase-05.md" in row.group(0))
api = text("docs/api/README.md")
check("API guide: catalog as built", "## Catalog (as built in Phase 05)" in api)
report = text("docs/phase-status/phase-05.md")
for heading in ["## 1 Objective", "## 2 Owner decisions", "## 3 Changes", "## 4 Commands", "## 5 Acceptance", "## 7 Unresolved"]:
    check(f"phase-05.md: {heading}", heading in report)

failed = [result for result in results if not result[0]]
for ok, name, detail in results:
    print(("PASS " if ok else "FAIL ") + name + (f" -- {detail}" if detail and not ok else ""))
print(f"RESULT {'FAIL' if failed else 'PASS'} ({len(results) - len(failed)} passed, {len(failed)} failed)")
sys.exit(1 if failed else 0)
