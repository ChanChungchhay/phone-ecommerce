"""Phase 08 consistency checks: bag, pricing, delivery zones, checkout, holds, cancellation and history.

Usage:
    python -I docs/phase-status/checks/check_phase08.py [repo_root]

Read-only. Prints one line per check (PASS / FAIL) and exits 1 if any check fails. Standard library only.
It checks that the checkout rules recorded in phase-08.md are wired up in code, tests and documents.
The behaviour itself is proven by backend/commerce/test_checkout.py, the frontend unit tests and the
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
zone = block(models, "class DeliveryZone(models.Model):")
check("models: delivery zones have a fee per currency and a COD flag",
      all(field in zone for field in ["fee_usd = ", "fee_khr = ", "cod_allowed = ", "demo_fee = "]))
check("models: delivery fees cannot be negative", 'name="delivery_fee_nonnegative"' in zone)
cart_item = block(models, "class CartItem(models.Model):")
check("models: one bag line per variant and device", 'name="unique_cart_line"' in cart_item)
check("models: bag lines keep the price the shopper saw", "price_seen = " in cart_item and "currency_seen = " in cart_item)
check("models: bag quantities are positive", 'name="cart_quantity_positive"' in cart_item)
history = block(models, "class OrderStatusChange(models.Model):")
check("models: status history is append-only",
      "objects = AppendOnlyQuerySet.as_manager()" in history and history.count("raise AppendOnlyError") >= 2)
check("models: status history records who acted", "actor_type = " in history and "reason = " in history)
order = block(models, "class Order(models.Model):")
check("models: orders snapshot tax and delivery zone", "tax = models.DecimalField" in order and "delivery_zone_name = " in order)
migration = text("backend/commerce/migrations/0007_checkout_cart_zones_history.py")
check("migration 0007 seeds the two demo zones", "phnom-penh" in migration and "provinces" in migration and '"demo_fee": True' in migration)
check("migration 0007 applies the hold policy to open orders", "def apply_hold_policy" in migration)
check("migration 0007 uses LF line endings", migration != "" and "\r\n" not in migration)

# Pricing and checkout service
pricing = text("backend/commerce/pricing.py")
check("pricing: half-up rounding to the cent or whole riel (D-13)", "ROUND_HALF_UP" in pricing and '"KHR": Decimal("1")' in pricing)
check("pricing: no tax charged while D-15 is blocked", re.search(r"tax = ZERO\s+# D-15", pricing) is not None)
check("pricing: COD only in zones that allow it (D-24)", "zone.cod_allowed" in block(pricing, "def delivery_zone("))
check("pricing: one currency per order", "def one_currency(" in pricing)
check("pricing: confirmed total must match", "def require_expected_total(" in pricing)
services = text("backend/commerce/services.py")
check("checkout: prices through the pricing service", "price_lines(" in block(services, "def _variants_and_price("))
holds = block(services, "def _hold_until(")
check("holds: KHQR uses its configured minutes (D-21)", "SMCS_KHQR_HOLD_MINUTES" in holds)
check("holds: COD and pickup have no clock at placement (D-22)", "return None" in holds)
check("holds: pickup hold starts when ready", "SMCS_PICKUP_HOLD_HOURS" in block(services, "def _advance("))
cancel = block(services, "def _cancel(")
check("cancel: customers only before processing (D-26)", "CUSTOMER_CANCELLABLE" in cancel and 'CUSTOMER_CANCELLABLE = {"PENDING", "CONFIRMED"}' in services)
check("cancel: staff until dispatch or handover", 'STAFF_CANCELLABLE = {"PENDING", "CONFIRMED", "PROCESSING", "READY_FOR_PICKUP"}' in services)
check("cancel: a paid cancellation is marked for refund", '"REFUND_DUE"' in cancel)
check("history: every saved state change is recorded", "_record_states(order, actor, reason)" in block(services, "def _save_order("))
check("checkout: the bag empties only for ordered lines", "CartItem.objects.filter(pk__in=stale).delete()" in block(services, "def _reserve_checkout("))
check("order numbers: readable, random Crockford suffix", 'NUMBER_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"' in services)
settings = text("backend/smcs/settings.py")
check("settings: hold lengths are configurable", "SMCS_KHQR_HOLD_MINUTES" in settings and "SMCS_PICKUP_HOLD_HOURS" in settings)
check("settings: the single delivery fee setting is gone", "SMCS_DELIVERY_FEES" not in settings)
for name in [".env.example", ".env.staging.example", "compose.staging.yaml"]:
    check(f"{name}: names the pickup hold setting", "SMCS_PICKUP_HOLD_HOURS" in text(name) and "SMCS_DELIVERY_FEE_USD" not in text(name))

# API
urls = text("backend/smcs/urls.py")
for route in ["api/v1/cart/", "api/v1/cart/items/", "api/v1/cart/merge/", "api/v1/cart/accept-prices/",
              "api/v1/checkout/quote/", "api/v1/delivery-zones/", "api/v1/admin/delivery-zones/", "api/v1/orders/<int:pk>/history/"]:
    check(f"route: {route}", f'"{route}"' in urls)
views = text("backend/commerce/cart_views.py")
check("bag: merging keeps the larger quantity", "max(existing.quantity, quantity) if merge" in views)
check("bag: reading stock reserves nothing", "Reading stock reserves nothing" in views)
check("zones: owner-only capability", '"manage_delivery"' in views and '"manage_delivery"' in text("backend/commerce/access.py"))
check("history: customers do not see staff names", "Customers see that the store acted" in views)
commerce_views = text("backend/commerce/commerce_views.py")
check("checkout input: delivery needs a zone", '{"zone": "Choose a delivery area."}' in commerce_views)
check("orders expose can_cancel", "def get_can_cancel(" in commerce_views)

# Tests
tests = text("backend/commerce/test_checkout.py")
for name in [
    "test_the_bag_and_the_quote_never_reserve_stock", "test_server_prices_win_over_anything_the_client_sends",
    "test_the_bag_follows_the_account_and_merges_a_browser_bag_once", "test_retries_return_the_same_order_and_the_bag_empties_only_after_acceptance",
    "test_cod_and_pickup_are_confirmed_unpaid_and_khqr_is_pending", "test_holds_follow_the_payment_method",
    "test_customers_cancel_until_processing_and_staff_until_dispatch", "test_a_paid_cancellation_is_marked_for_refund_and_the_refund_settles_it",
    "test_multi_item_checkout_takes_everything_or_nothing", "test_two_shoppers_cannot_both_order_the_last_unit",
    "test_status_history_is_append_only_and_hides_staff_names_from_customers",
]:
    check(f"test: {name}", f"def {name}(" in tests)

# Frontend
store = text("frontend/src/store.tsx")
check("store: signed-in bag lives on the server", "'cart/merge/'" in store and "'cart/'" in store)
checkout = text("frontend/src/checkout.tsx")
check("checkout: totals come from the server quote", "'checkout/quote/'" in checkout)
check("checkout: one key per request survives refreshes", "sessionStorage.setItem(ATTEMPT_KEY" in checkout and "attemptFor(" in checkout)
check("checkout: account required (D-20)", "/account?next=/checkout" in checkout)
check("checkout: tax shown as not charged (D-15)", "'Not charged'" in checkout)
logic = text("frontend/src/checkout-logic.ts")
check("checkout logic: COD only where the zone allows", "zone?.cod_allowed" in logic)
check("checkout logic: unit tests exist", "describe('attemptFor'" in text("frontend/src/checkout-logic.test.ts"))
check("routes: bag and checkout from checkout.tsx", "import { Cart, Checkout } from './checkout';" in text("frontend/src/main.tsx"))
check("admin: delivery areas screen", "'delivery'" in text("frontend/src/access.ts") and "<DeliveryZones />" in text("frontend/src/admin.tsx"))
order_page = text("frontend/src/customer.tsx")
check("order page: cancel follows the server", "order?.can_cancel" in order_page)
check("order page: status history panel", "<StatusHistory" in order_page)
check("order page: refund-due words", "'Refund due'" in text("frontend/src/customer-order.tsx"))
km = [line for line in checkout.splitlines() if "tr('" in line]
check("checkout: every label has Khmer", all(re.search(r"tr\('[^']*', '[^']*[ក-៿]", line) for line in km if "tr('" in line))

# Documents
register = text("docs/business/decision-register.md")
for decision in ["D-20", "D-21", "D-22", "D-23", "D-24", "D-26"]:
    row = re.search(rf"^\| {decision} \|.*$", register, re.M)
    check(f"decision register: {decision} approved with evidence",
          row is not None and "| Approved |" in row.group(0) and "phase-08.md" in row.group(0))
api = text("docs/api/README.md")
check("API guide: checkout as built", "## Bag, checkout and delivery zones (as built in Phase 08)" in api)
report = text("docs/phase-status/phase-08.md")
for heading in ["## 1 Objective", "## 2 Owner decisions", "## 3 Changes", "## 4 Commands", "### 4a Browser checks",
                "## 5 Acceptance", "## 6 Examples", "## 7 Unresolved"]:
    check(f"phase-08.md: {heading}", heading in report)

failed = [result for result in results if not result[0]]
for ok, name, detail in results:
    print(("PASS " if ok else "FAIL ") + name + (f" -- {detail}" if detail and not ok else ""))
print(f"RESULT {'FAIL' if failed else 'PASS'} ({len(results) - len(failed)} passed, {len(failed)} failed)")
sys.exit(1 if failed else 0)
