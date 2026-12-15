"""Phase 07 consistency checks: storefront foundation, discovery and product experience.

Usage:
    python -I docs/phase-status/checks/check_phase07.py [repo_root]

Read-only. Prints one line per check (PASS / FAIL) and exits 1 if any check fails. Standard library only.
It checks that the storefront rules recorded in phase-07.md are wired up in code, tests and documents.
The behaviour itself is proven by backend/commerce/test_storefront.py, the frontend unit tests and the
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


def block(source: str, start: str) -> str:
    """The class or function that starts with `start`, up to the next top-level definition."""
    begin = source.find(start)
    if begin < 0:
        return ""
    following = re.search(r"^(class|def) ", source[begin + len(start):], re.M)
    return source[begin: begin + len(start) + following.start()] if following else source[begin:]


# Data model and migration
models = text("backend/commerce/models.py")
rate_model = block(models, "class ExchangeRate(models.Model):")
check("models: exchange rates are append-only", "objects = AppendOnlyQuerySet.as_manager()" in rate_model
      and rate_model.count("raise AppendOnlyError") >= 2)
check("models: a rate must be above zero", 'name="exchange_rate_positive"' in rate_model)
check("models: rates keep their start time", "effective_from = models.DateTimeField(db_index=True)" in rate_model)
check("models: one wishlist row per person and product", 'name="unique_wishlist_product"' in block(models, "class WishlistItem(models.Model):"))
migration = text("backend/commerce/migrations/0006_storefront_rates_wishlist.py")
check("migration 0006 creates ExchangeRate and WishlistItem",
      "name='ExchangeRate'" in migration or 'name="ExchangeRate"' in migration)
check("migration 0006 uses LF line endings", migration != "" and "\r\n" not in migration)
check("access: manage_exchange_rate is a capability", '"manage_exchange_rate"' in text("backend/commerce/access.py"))

# Catalog API
catalog = text("backend/commerce/catalog_views.py")
filters = block(catalog, "class CatalogFilters(")
for name in ["storage", "featured", "in_stock", "ids", "slugs"]:
    check(f"catalog filter: {name}", re.search(rf"^    {name} = serializers\.", filters, re.M) is not None)
check("catalog: page_size capped at 48", "max_page_size = 48" in catalog)
check("catalog: riel prices compared through the current rate", "def usd_bounds(" in catalog and "def current_exchange_rate(" in catalog)
check("catalog: best sellers only from completed orders",
      'variants__order_lines__order__status="COMPLETED"' in catalog and "sold_quantity__gt=0" in catalog)
check("catalog metadata: storages, conditions and product counts",
      all(part in catalog for part in ["storages = serializers.ListField", "conditions = serializers.ListField", "product_count"]))

# Exchange rate and wishlist API
storefront = text("backend/commerce/storefront_views.py")
check("rates: typo guard 1,000 to 10,000 riel and at most 90 days ahead",
      'MIN_RATE = Decimal("1000")' in storefront and 'MAX_RATE = Decimal("10000")' in storefront
      and "MAX_SCHEDULE_AHEAD = timedelta(days=90)" in storefront)
check("rates: only manage_exchange_rate may set them", 'allowed(self.request.user, "manage_exchange_rate")' in storefront)
check("rates: each new rate is audited", 'action="EXCHANGE_RATE_SET"' in storefront)
public_rate = block(storefront, "class ExchangeRateSerializer(")
check("rates: the public rate hides the note and who set it", '"note"' not in public_rate and "created_by" not in public_rate)
check("wishlist: size limit", "WISHLIST_LIMIT = 100" in storefront)
urls = text("backend/smcs/urls.py")
for path in ["api/v1/catalog/exchange-rate/", "api/v1/admin/exchange-rates/", "api/v1/wishlist/", "api/v1/wishlist/<int:pk>/"]:
    check(f"urls: {path}", f'"{path}"' in urls)
check("schema: ConditionEnum name pinned", '"ConditionEnum": "commerce.models.Variant.Condition"' in text("backend/smcs/settings.py"))
check("seed: the demo rate says it is not real", "Demo rate from seed_demo, not a real rate." in text("backend/commerce/management/commands/seed_demo.py"))

# Tests
tests = text("backend/commerce/test_storefront.py")
for name in ["test_owner_sets_a_rate_that_the_shop_reads_and_history_is_kept", "test_rate_input_is_checked",
             "test_only_the_owner_or_a_delegate_sets_rates", "test_rates_are_append_only",
             "test_storage_condition_stock_and_id_filters", "test_best_sellers_come_only_from_completed_orders",
             "test_search_matches_every_word_across_fields", "test_page_size_is_capped",
             "test_price_filter_and_order_compare_riel_through_the_rate", "test_signed_in_customers_keep_a_wishlist",
             "test_only_products_on_sale_can_be_saved_or_listed", "test_wishlist_size_is_limited",
             "test_wishlist_list_query_count_does_not_grow"]:
    check(f"test_storefront: {name}", f"def {name}(" in tests)
check("frontend unit tests: shop helpers", "describe('shopApiPath'" in text("frontend/src/catalog-query.test.ts"))

# Frontend
sources = {name: text(f"frontend/src/{name}") for name in
           ["shop.tsx", "product.tsx", "catalog.tsx", "exchangeRates.tsx", "ui.tsx", "store.tsx", "catalog-data.ts", "main.tsx"]}
leftover = [path.name for path in (ROOT / "frontend/src").glob("*.ts*") if "demoKhrPerUsd" in path.read_text(encoding="utf-8")]
check("no fixed exchange rate left in the app", not leftover, ", ".join(leftover))
check("routes: brand and category pages", 'path="brands/:slug"' in sources["main.tsx"] and 'path="categories/:slug"' in sources["main.tsx"])
shop = sources["shop.tsx"]
check("shop: filter drawer is a modal dialog", "function FilterDrawer(" in shop and "showModal()" in shop)
check("shop: pages are links with aria-current", "function Pagination(" in shop and "aria-current=" in shop)
check("shop: result count is announced", 'aria-live="polite"' in shop)
product = sources["product.tsx"]
check("product: zoom dialog", "function ZoomDialog(" in product)
check("product: chosen variant kept in the address", "next.set('sku', item.sku)" in product)
check("product: out of stock is a disabled button, not a buy action",
      re.search(r"disabled>\{tr\('Out of stock'", product) is not None)
check("product: unpublished inspection notes are labelled", "Not published. Ask staff before you buy." in product)
check("product: device options never hide unknown battery health", "Battery health unknown" in product)
card = sources["catalog.tsx"]
check("cards: no bag button when nothing is available", "{available && (needsDevice" in card)
check("home: 'Best sellers' only with sales, otherwise 'Featured'",
      "Based on completed orders." in card and "Chosen by the store." in card)
check("cache: same-address requests are shared", "function share(path: string)" in sources["catalog-data.ts"])
check("shell: error boundary per route and noindex on private pages",
      "class RouteErrorBoundary" in sources["ui.tsx"] and "'noindex'" in sources["ui.tsx"])
check("store: rate read from the API", "catalog/exchange-rate/" in sources["store.tsx"])
single = {name: re.findall(r"\btr\((['`])(?:(?!\1).)*\1\)", source) for name, source in sources.items()}
check("every tr() call has English and Khmer text", not any(single.values()), str({k: v[:2] for k, v in single.items() if v}))

# Motion: every animation sits inside `prefers-reduced-motion: no-preference`.
css = text("frontend/src/discovery.css")
stack: list[str] = []
outside: list[int] = []
for match in re.finditer(r"@media[^{]*\{|\{|\}|\banimation\s*:", css):
    token = match.group(0)
    if token.startswith("@media"):
        stack.append(token)
    elif token == "{":
        stack.append("")
    elif token == "}":
        if stack:
            stack.pop()
    elif not any("no-preference" in entry for entry in stack):
        outside.append(css.count("\n", 0, match.start()) + 1)
check("styles: animations only when reduced motion is off", css != "" and not outside, f"lines {outside}")
check("styles: transitions switched off for reduced motion", "@media (prefers-reduced-motion: reduce)" in css)

# Assets
images = ROOT / "frontend/public/images"
copies = ["hero-768.webp", "hero-1280.webp", "iphone-480.webp", "samsung-480.webp", "pixel-480.webp",
          "honor-480.webp", "charger-480.webp", "earbuds-480.webp", "placeholder.svg"]
missing = [name for name in copies if not (images / name).exists()]
check("images: smaller copies and the placeholder exist", not missing, ", ".join(missing))
check("images: the placeholder is labelled", 'aria-label="Placeholder: image unavailable"' in text("frontend/public/images/placeholder.svg"))
assets = text("docs/design/asset-register.md")
check("asset register: A-20 placeholder and the image copies", "| A-20 |" in assets and "hero-1280" in assets and "earbuds-480" in assets)

# Documents
register = text("docs/business/decision-register.md")
row = re.search(r"^\| D-12 \|.*$", register, re.M)
check("decision register: D-12 approved with date and evidence",
      row is not None and "| Approved |" in row.group(0) and "2026-12-15" in row.group(0) and "phase-07.md" in row.group(0))
api = text("docs/api/README.md")
check("API guide: storefront as built", "## Storefront discovery, exchange rate and wishlist (as built in Phase 07)" in api)
report = text("docs/phase-status/phase-07.md")
for heading in ["## 1 Objective", "## 2 Owner decisions", "## 3 Changes", "## 4 Commands", "### 4a Browser checks",
                "### 4b Speed baseline", "## 5 Acceptance", "## 7 Unresolved"]:
    check(f"phase-07.md: {heading}", heading in report)

failed = [result for result in results if not result[0]]
for ok, name, detail in results:
    print(("PASS " if ok else "FAIL ") + name + (f" -- {detail}" if detail and not ok else ""))
print(f"RESULT {'FAIL' if failed else 'PASS'} ({len(results) - len(failed)} passed, {len(failed)} failed)")
sys.exit(1 if failed else 0)
