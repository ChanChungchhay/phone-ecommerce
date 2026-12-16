# Phase 08 gate report: cart, pricing, checkout and online order engine

**Date:** 2026-12-16
**Branch:** `phase/08-checkout` (from the Phase 07 commit `0dc0163`). Committed on 2026-12-16 in one commit with Phases 09 and 10 as "Phases 08-10: checkout, verified payments and ABA PayWay KHQR gate", because the three phases change the same files; not merged into `main` yet.
**Status:** Local checks pass on SQLite (§4). The browser checks pass (§4a), including six problems found and fixed during them. The gate items are met (§5):

- Unpaid cash-on-delivery (COD) and pay-at-pickup orders work end to end against the real API: placed, confirmed as unpaid, processed or cancelled.
- The pending KHQR path works end to end: the order stays pending until the mock payment is verified.
- Stock is reserved once per order, including on retries and lost answers. The bag and the quote reserve nothing.
- Nothing is shown or stored as paid without a verified payment.
- The concurrency tests pass. On SQLite they run in threads; the MySQL run is still yours (§7).

Not done: the **MySQL run** of the concurrency tests, and a **light-theme pass** over the new screens (§4a).

## 1 Objective and requirement IDs

Phase 08 builds the online buying path:

- a bag that follows the account;
- prices, delivery fees and totals worked out only on the server;
- a checkout that reserves stock once, all or nothing, and survives double clicks, lost answers and refreshes;
- holds that follow the payment method;
- cancellation windows;
- an order status history that customers and staff can read.

Requirements covered:

- **BR-08** Inventory: AT-BR08-1, available = on-hand − reserved.
- **BR-09** Reservation: AT-BR09-1 to -3.
- **BR-13** Shopping tools: AT-BR13-1 to -3.
- **BR-14** Checkout and fulfillment: AT-BR14-1 and -3.
- **BR-15** Order lifecycle: AT-BR15-2, -3; -1 partly.
- **BR-22** Methods: AT-BR22-1.
- **BR-23** Payment workflow: AT-BR23-1, mock only.
- **BR-24** Payment state: kept from Phase 06.

Decisions: **D-20, D-21, D-22, D-23, D-24, D-26**, all approved in this phase. D-13 (rounding) is applied as proposed. D-15 (tax) stays blocked, so no tax is charged.

## 2 Owner decisions

Asked in the development chat on 2026-12-15, before any change:

| Question | Owner's answer | Effect |
| --- | --- | --- |
| Can visitors check out without an account? (D-20) | **"Account required (Recommended)"** | A visitor's bag stays in the browser and joins the account at sign-in. Checkout asks visitors to sign in. There are no guest orders. |
| Delivery areas, fees and COD (D-23, D-24) | **"Demo zones, I set fees (Recommended)"** | Two delivery areas, both marked as demo until you set real fees in Admin → Delivery areas. **Phnom Penh:** 1.50 USD or 6,000 riel, COD allowed. **Provinces:** 3.00 USD or 12,000 riel, no COD. No order limit for COD. |
| How long are items held? (D-21, D-22) | **"By payment type (Recommended)"** | **KHQR:** 15 minutes. **Pay at pickup:** 48 hours after the order is Ready for pickup. **COD:** until staff deliver or cancel. Both lengths are settings. |
| Who can cancel, and until when? (D-26) | **"Customer until processing (Recommended)"** | Customers can cancel while the order is Pending or Confirmed. Staff with the cancel permission can cancel until it is shipped or handed over. A paid order that is cancelled is marked **Refund due**. |

All six are **Approved** in the [decision register](../business/decision-register.md): 12 approved, 28 proposed, 7 blocked.

Design choices made without asking, each reversible:

| Choice | Why |
| --- | --- |
| One currency per bag; a USD bag refuses KHR items, and the reverse | An order and its payment have one currency (D-10, D-13). The message says why |
| A merge keeps the larger quantity instead of adding | Signing in twice, or on two tabs, must not double the bag |
| The bag remembers the price the shopper saw and flags changes; "OK, got it" accepts them | AT-BR13-3: a price change must be seen before checkout. The checkout also refuses a total that differs from the one confirmed |
| Checkout keeps one retry key per request in the tab's session storage | A refresh or lost answer returns the same order. Only a fingerprint of the request is kept, never the name, phone or address |
| Order numbers like `SMCS-261216-5RFWBT` (date and six random characters, no I, L, O or U) | Readable over the phone and not guessable in sequence |
| Customers see "the store" in the history, not the employee's name; a staff note shows to them only on a cancellation | Staff names and internal notes stay internal; the cancellation reason is the one customers need |
| Cancel is hidden while a KHQR payment is still being checked | The server refuses then anyway; the money may still arrive |
| Delivery areas can be switched off but not deleted | Old orders keep their area |
| Delivery areas are edited by the owner, or a person the owner grants `manage_delivery` | Fees are prices; like the exchange rate, they are the owner's |

## 3 Changes

### Backend

- **`commerce/pricing.py`** (new) is the only place totals are worked out:
  - lines are priced from the database;
  - USD rounds half-up to the cent and KHR to the whole riel (D-13);
  - the delivery fee comes from the area, in the order's currency;
  - tax is 0 (D-15);
  - one currency per order;
  - a confirmed total that differs from the server's gives `409`, with the current totals.
- **Models and migration 0007:**
  - `DeliveryZone` holds the fee in each currency, a COD flag, active, a demo label and a position.
  - `Cart` and `CartItem` hold the price seen, its currency, and a slot so a pre-owned device is its own line.
  - `OrderStatusChange` is append-only and records who acted and why.
  - `Order` gains `tax`, `delivery_zone` and `delivery_zone_name`.
  - The migration seeds the two demo areas. It also applies the new hold rule to open COD and pickup orders: no clock until Ready.
- **`commerce/services.py`:**
  - Checkout uses the pricing service, keeps a snapshot of the area and fee, and numbers orders randomly.
  - Every state change is written to the history.
  - Placing an order removes only the ordered lines from the shopper's bag.
  - Holds follow the payment method (D-21, D-22); the pickup hold starts at Ready.
  - Cancellation follows the customer and staff windows (D-26). It returns reserved stock, marks a paid order `REFUND_DUE`, and refuses while a payment attempt is uncertain.
  - A `REFUND_DUE` order can then be refunded.
- **`commerce/cart_views.py`** (new) — delivery areas (public and admin), the quote, the account bag (add, change, remove, merge, accept prices) and the order history; see the [API guide](../api/README.md#bag-checkout-and-delivery-zones-as-built-in-phase-08).
- **Other API changes:**
  - Online checkout needs `zone` for delivery.
  - Orders show `tax`, `delivery_zone_name` and `can_cancel`.
  - The timeline adds **Refund due**.
  - Payment capabilities include both hold lengths.
  - New capability `manage_delivery`.
- **Settings:**
  - `SMCS_PICKUP_HOLD_HOURS` (48) is new; `SMCS_KHQR_HOLD_MINUTES` (15) stays.
  - The old single hold (`SMCS_ORDER_HOLD_HOURS`) and the flat delivery fees (`SMCS_DELIVERY_FEE_USD`, `SMCS_DELIVERY_FEE_KHR`) are gone, also from `.env.example`, `.env.staging.example` and `compose.staging.yaml`.
- **Schema:** the quote shares the online checkout's payment choices. Their schema name is pinned so the Phase 07 name `OnlineCheckoutPaymentMethodEnum` stays.
- **Tests:**
  - `commerce/test_checkout.py` (new) has 18 tests, listed in §5.
  - `test_commerce.py` and `test_serialized_counts.py` now send a delivery area.
  - The capabilities test expects the hold lengths.

### Frontend

- **`checkout.tsx`** (new), the bag and checkout pages:
  - quantities and warnings per line;
  - the server's quote, with delivery or pickup, area and payment choice;
  - review, then place.
  - **States:** sending; "the total changed, confirm the new total"; "we could not confirm your order, try again". The retry reuses the same key and returns the same order.
  - After success: confirmation on the order page and an empty bag.
  - **Words:** COD is offered only where the area allows it, and tax reads "Not charged".
  - Everything is in Khmer and English.
- **`checkout-logic.ts`** (new, with unit tests): which payment methods to offer, line warnings, the retry key and fingerprint, and the "what happens next" text per payment method.
- **`store.tsx`:** signed-in shoppers use the server bag. A visitor's bag merges at sign-in and the device copy is cleared. Quantity changes show at once and reload from the server on error.
- **Order page (`customer.tsx`, `customer-order.tsx`):**
  - the placed-order banner;
  - Cancel only when the server says `can_cancel`;
  - staff give a reason; customers confirm;
  - delivery fee with area, tax line, "Deliver to" and "Items held until";
  - the refund-due notice;
  - a **Status history** panel.
- **Admin → Delivery areas** (`deliveryZones.tsx`, new): edit names, fees, COD and active; add an area; shows the demo label and order count.

### Documentation and checks

- [API guide](../api/README.md): new section for Phase 08.
- [Architecture notes](../architecture/README.md): D-21 and D-22 marked approved, with their settings.
- [Decision register](../business/decision-register.md): six decisions approved.
- `checks/check_phase08.py` (new).
- `check_phase04.py`: the session-storage rule now allows only the checkout retry key, still no credentials.
- `check_phase05.py`: looks for the archived-product filter in `pricing.py`, where it moved.

## 4 Commands and exit status

All on the development machine, 2026-12-15 and 2026-12-16, SQLite unless stated.

| Command | Exit | Result |
| --- | --- | --- |
| `manage.py makemigrations commerce` | 0 | `0007_checkout_cart_zones_history` (seed and hold functions added by hand; line endings changed to LF) |
| `manage.py test --parallel 1` (first full run) | 1 | 162 tests, 2 errors: the old delivery tests sent no area. Fixed with a `deliver()` helper |
| `manage.py test commerce.test_checkout commerce.test_commerce commerce.test_serialized_counts` | 1 | 1 failure: a refused-shipment refund left the new 1.50 fee unrefunded (correct). That test now uses a no-fee area |
| `manage.py test --parallel 1` (after the browser checks) | 1 | 1 failure: the capabilities test expected no hold lengths. Updated |
| `manage.py test --parallel 1` (final) | 0 | **180 tests OK, 9 skipped** (MySQL-only) |
| `ruff check commerce smcs operations ../docs/phase-status/checks` | 0 | All checks passed |
| `manage.py spectacular --validate --fail-on-warn` (first run) | 1 | One warning: the quote and the checkout shared a payment choice set with no stable name |
| `manage.py spectacular --validate --fail-on-warn` (final) | 0 | 0 errors, 0 warnings. Compared with Phase 07: 14 components added, none removed |
| `manage.py makemigrations --check --dry-run` / `manage.py check` | 0 / 0 | No changes / no issues |
| `tsc --noEmit` (app) / `tsc` over test files with the Phase 03 stub | 0 / 0 | Pass |
| Frontend unit tests on the local stand-in for Vitest | 0 | 42 passed (9 new for checkout) |
| `vite build` (`--max-old-space-size=512`, scratch output) | 0 | Main script 454 kB (137 kB compressed), styles 83 kB (20 kB compressed) |
| `scripts/check_secrets.py` (new files marked intent-to-add) | 0 | 0 problems in 396 tracked files |
| `python -m unittest discover -s ../deploy -p "test_*.py"` | 0 | 7 tests OK |
| `check_phase00.py docs/business` / `01` / `02` / `03` | 0 | PASS / 23 passed, 1 skipped / 18 / 79 |
| `check_phase04.py` / `check_phase05.py` (first run) | 1 / 1 | 1 failed each, both from code that moved (§3 Documentation) |
| `check_phase04.py` / `05` / `06` / `07` (final) | 0 | 86 / 74 / 84 / 72 passed |
| `check_phase08.py` | 0 | 84 passed (after this report was written) |

`npm audit` was not re-run: no dependency changed.

### 4a Browser checks

For these checks I started a throwaway API on port 8028 (scratch SQLite, `seed_demo`) and Vite on 5188, and stopped both afterwards. Your servers on 8000 and 5173 were not touched. The demo customer and owner accounts were used.

| Check | Result |
| --- | --- |
| Visitor bag | Priced by the server ($122.00). Checkout asks a visitor to sign in |
| Sign-in | The visitor's bag joined the account; the device copy was cleared. After sign-out the device shows an empty bag, and the account keeps its bag |
| Delivery choices | Phnom Penh adds the $1.50 demo fee. Provinces hides COD and leaves KHQR with a note; the total is $125.00 |
| Price changed after the bag was shown | The price was raised in the database. **Place order** said "total changed from $123.50 to $125.50" and ordered nothing. The second try placed the COD order |
| COD order placed | Confirmed and unpaid, with no hold clock and the area snapshot "Phnom Penh". The bag emptied; stock was reserved once; 3 history rows were written |
| Lost answer | The browser's fetch was changed to drop the answer. The page said it could not confirm the order. The retry returned the **same** KHQR order (pending, held 15 minutes), with no second reservation |
| Cancel button | Hidden on the pending KHQR order; offered on the COD order |
| Customer cancels the COD order | Cancelled; stock returned. The history shows Customer rows; the timeline shows Cancelled |
| Bag notices | "Price changed" showed, and "OK, got it" cleared it |
| Khmer | The bag and checkout render in Khmer: payment choices, review, and the area and fee line |
| Owner → Admin → Delivery areas | Phnom Penh changed to $2.00: saved, the demo label cleared, and checkout then offered "Phnom Penh · $2.00" |
| KHQR paid, then cancelled by staff | Mock success marked the order paid only after the server verified it. The owner cancelled with a reason; the order became **Refund due**, and the history shows the owner and reason on all three changes. Recording the refund moved it to Refunded, with "Refund recorded" on the timeline |
| Pay-at-pickup order | The banner says to pay at the store and that items are held 48 hours after they are ready. Confirmed and unpaid. Start processing, then Ready for pickup, then "Items held until 18 Dec 2026, 00:02" (48 hours) |
| 320 px | The checkout has no sideways scrolling; the delivery and payment cards stack |

Problems found and fixed during these checks:

1. **Cancel showed on a pending KHQR order**, which the server refuses. `can_cancel` now says no while a payment is being checked; a test asserts it.
2. **Bag warnings were grey**, because a general rule won over them. They now use the warning colour.
3. **The timeline listed "Refund due" before "Cancelled".** The order is fixed and a test asserts it. This was not re-checked in the browser.
4. **Staff saw the customer's "the store will refund you" line.** It now shows to customers only. This was not re-checked in the browser.
5. **The phone field's `pattern` was invalid in current browsers** (console error), so it did nothing. It was removed; the server validates the phone. This was not re-checked in the browser.
6. **"1 orders"** in Delivery areas now reads "Orders: 1". This was not re-checked in the browser.

Also seen:

- One `500` in the console came from Vite's proxy while I restarted the scratch API, not from the app.
- The "Simulate KHQR payment" panel shows to customers on development builds only. This is existing Phase 06 behaviour.

Not checked:

- **Light theme** on the new screens.
- Widths between 320 px and the pane's default of about 800 px; 1440 px.
- A screen reader. Names and roles were read from the accessibility tree.

## 5 Acceptance checklist

| Item (Phase 08 prompt / acceptance test) | Status | Evidence |
| --- | --- | --- |
| Models: cart, items, wishlist, orders, items, status history, snapshots, reservation link, channel | PASS | §3 Backend. The wishlist is from Phase 07 |
| Decimal money with documented rounding (D-13) | PASS | `pricing.round_money`; [API guide](../api/README.md#bag-checkout-and-delivery-zones-as-built-in-phase-08) |
| Unique order numbers | PASS | `test_order_numbers_are_unique_and_readable` |
| Idempotent checkout key with request hash | PASS | `test_retries_return_the_same_order_and_the_bag_empties_only_after_acceptance`; §4a lost answer |
| Guest checkout only behind a policy (D-20) | PASS | Account required; visitor bag merges at sign-in |
| Server pricing; client prices ignored (AT-BR13-2) | PASS | `test_server_prices_win_over_anything_the_client_sends` |
| Bag adds, changes and removes; stock warnings without reserving (AT-BR09-1) | PASS | `test_the_bag_and_the_quote_never_reserve_stock`; `test_bag_rejects_bad_quantities_mixed_currencies_and_sold_devices` |
| Price or fee change needs reconfirmation (AT-BR13-3) | PASS | `test_bag_flags_price_changes_and_stale_variants_and_checkout_refuses_them`; §4a |
| Malformed quantities, stale variants refused | PASS | Same two tests |
| Delivery areas and fees; no tax assumed | PASS | `test_delivery_fees_come_from_zones_in_the_order_currency_and_are_snapshotted`; `test_delivery_needs_an_active_zone_and_cod_only_where_offered` |
| Checkout validates, then locks and reserves all lines at once (AT-BR09-3) | PASS | `test_multi_item_checkout_takes_everything_or_nothing` |
| Pending order and payment intent with snapshots; same result on retries | PASS | Tests above; §4a |
| Reservation expiry configurable (D-21, D-22) | PASS | `test_holds_follow_the_payment_method` (also runs the expiry job: KHQR and pickup released, COD kept); `test_hold_lengths_are_configurable` |
| COD and pickup confirmed unpaid; KHQR pending (AT-BR22-1) | PASS | `test_cod_and_pickup_are_confirmed_unpaid_and_khqr_is_pending`; §4a |
| UI: wishlist, bag, checkout, review, states, history, detail with timeline | PASS | §3 Frontend; §4a |
| Ownership guard; history shows only own orders (AT-BR14-3) | PASS | `test_status_history_is_append_only_and_hides_staff_names_from_customers` (another customer gets `404`); bag lines of others are `404` |
| Bag cleared only after acceptance; recovery after refresh (AT-BR13-1) | PASS | Retry test; `test_the_bag_follows_the_account_and_merges_a_browser_bag_once`; §4a |
| No fake payment success (AT-BR23-1) | PASS | KHQR stays pending until the mock is verified on the server; §4a |
| Khmer and English | PASS | §4a; `check_phase08` checks every checkout label has Khmer |
| Cancellation windows, release only eligible stock (D-26) | PASS | `test_customers_cancel_until_processing_and_staff_until_dispatch` |
| Paid cancellation marked for refund | PASS | `test_a_paid_cancellation_is_marked_for_refund_and_the_refund_settles_it`; §4a |
| Status history with actor and time (AT-BR15-3) | PASS | History test; §4a |
| Snapshots survive later edits (AT-BR15-2) | PASS | The zone fee test changes the fee after ordering; Phase 06 cost snapshot test |
| Every transition, table-driven (AT-BR15-1) | PARTIAL | Cancel windows are table-tested; the full transition table is not one test yet |
| Concurrent last unit (AT-BR09-2) | PARTIAL | `test_two_shoppers_cannot_both_order_the_last_unit` passes on SQLite with threads. The MySQL tests (online vs POS, and this one with real row locks) are **not run** (§7) |
| Delivery and pickup end to end from real API data (AT-BR14-1) | PASS up to this phase | Placed, processed, ready or cancelled. Dispatch, delivery and pickup handover belong to Phase 12 |
| UI against the real API | PASS | §4a |
| **Gate:** unpaid COD and pickup plus pending KHQR work end to end | PASS | §4a |
| **Gate:** stock reserved once | PASS | Tests and §4a |
| **Gate:** nothing fabricated as paid | PASS | §4a; COD and pickup stay unpaid |
| **Gate:** concurrent tests pass | PASS on SQLite | MySQL run pending (§7) |

## 6 Examples

```http
POST /api/v1/checkout/quote/
     {"items": [{"variant_id": 12, "quantity": 1}], "fulfillment": "DELIVERY", "zone": 1, "payment_method": "COD"}
     → 200 {"currency": "USD", "subtotal": "100.00", "discount": "0.00", "shipping": "1.50", "tax": "0.00", "total": "101.50",
            "zone": {"id": 1, "code": "phnom-penh", "name": "Phnom Penh", "cod_allowed": true, "demo_fee": true, …},
            "lines": [{"variant_id": 12, "unit_price": "100.00", "available": 3, "warnings": []}], "can_checkout": true}
POST /api/v1/checkout/quote/   {… "zone": 2, "payment_method": "COD"}
     → 400 {"payment_method": ["Cash on delivery is not offered for Provinces. Choose another payment method."]}
POST /api/v1/orders/   {… "zone": 1, "expected_total": "123.50", "idempotency_key": "…"}   (price raised to 125.50 meanwhile)
     → 409 {"detail": "The order total changed. Confirm the current total and retry.", "total": "125.50", …}
POST /api/v1/orders/   (same body and key, sent twice)   → 201, then 200 with the same order
POST /api/v1/cart/items/   {"variant_id": 30, "quantity": 1}   (bag in USD, item in KHR)
     → 409 {"detail": "Your bag has items priced in USD. Check out or remove them before adding items priced in KHR."}
GET  /api/v1/orders/2/history/   (as the customer)
     → 200 [{"field": "status", "from_status": "CONFIRMED", "to_status": "CANCELLED", "actor_type": "STAFF", "actor": "",
             "reason": "Customer asked by phone to cancel", "occurred_at": "…"}, …]
PATCH /api/v1/admin/delivery-zones/1/   {"fee_usd": "2.00"}   → 200 {"demo_fee": false, …} (owner); 403 (manager)
```

Ids and prices are illustrative; the shapes and messages are the ones the tests and browser checks returned.

## 7 Unresolved issues, risks and notes

### Open items for the owner

1. **Back up your MySQL `smcs` database, then run `migrate`.** This applies 0004 to 0007. 0007 adds the demo delivery areas and changes the hold on open COD and pickup orders. Then **restart your Django on 8000**.
2. **Run the MySQL tests**, deferred since Phase 06. They now include `commerce.test_checkout` (the last-unit race with real row locks).
3. **Set real delivery fees** in Admin → Delivery areas. Until you do, both areas are labelled "demo fee" in admin and at checkout.
4. **Enter a real exchange rate** (from Phase 07).
5. Review and merge `phase/03-foundation` to `phase/08-checkout` into `main` (none merged; no remote for CI).
6. D-09 (Phase 04) and D-01 (Phase 02) still await approval. **D-15 (tax) is blocked**, so tax shows as "Not charged".
7. Real product photos (A-08).

### Known gaps carried forward

- **Expired holds are released by the existing `expire_smcs_orders` job** (Phase 06): expired KHQR orders and pickup no-shows 48 hours after Ready are cancelled and their stock returned, recorded as System in the history; COD is never released by the clock (`test_holds_follow_the_payment_method`). Nothing runs it on a timer yet: staging has it as a one-off `jobs` profile service, and on your machine it runs only when started by hand. A scheduler is for the deployment phase.
- **Dispatch, delivery, pickup handover** and the courier fields (D-23, D-25) are Phase 12.
- **No coupons or promotions;** `discount` is always 0 online.
- **The full transition table** (AT-BR15-1) is not one table-driven test yet.
- **Light theme, the wider screen sizes, and a screen reader** were not checked on the new screens.
- **The "Simulate KHQR payment" panel** shows to customers when mock payments are on (Phase 06). They are on only with `DJANGO_DEBUG`, so never in production.
- Not run: real ESLint, Vitest, CI, automated browser tests (owner chose CI only; no remote).

### Risks

- **Demo fees must not reach the live shop unchanged.** The seed marks them as demo, and admin shows the label until a fee is changed.
- **Exact stock counts stay public** (Phase 06 decision); bag warnings use them.
- **A shopper can keep two tabs with different bags in view;** the server bag wins on reload, and checkout always re-prices.

## 8 Recommended commit message

```
Phase 08: cart, pricing, checkout and online order engine

- Account bag with sign-in merge, price-change flags and stock warnings
  (nothing reserved until an order is placed)
- Server-side pricing service: D-13 rounding, delivery areas with demo
  fees per currency, COD only where allowed, no tax while D-15 is blocked
- Checkout reserves all lines at once, returns the same order on retries,
  and empties only the ordered bag lines; random readable order numbers
- Holds by payment type (KHQR 15 min, pickup 48 h from ready, COD until
  delivered or cancelled); customer and staff cancel windows; paid
  cancellations become REFUND_DUE
- Append-only order status history with customer and staff views
- Bag, checkout, order page and Admin delivery areas in Khmer and English
- Approve D-20, D-21, D-22, D-23, D-24 and D-26; Phase 08 gate report and checks

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
```
