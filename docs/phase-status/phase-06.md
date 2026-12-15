# Phase 06 gate report: purchasing, serialized inventory and the stock transaction engine

**Date:** 2026-12-15
**Branch:** `phase/06-inventory` (from the Phase 05 commit `d426560`). Committed on 2026-12-15 as "Phase 06: stock engine, purchasing and inventory admin"; not merged into `main` yet.
**Status:** Local checks pass on SQLite (§4). The browser checks pass (§4a). **The six MySQL race tests have not run:** the owner deferred them on 2026-12-15 (§4b), so the concurrency gate is still open. The other gate items are met (§5):

- Balances change only through one stock service. It refuses negative stock and reserved above on hand, and writes a ledger line with before and after values.
- Device counts, open-order reservations and the ledger reconcile with every balance (`check_stock`, the admin check and the tests).
- No catalog or admin form can set a balance.
- Receipts, fulfilment, counts and custody moves are idempotent: a repeat changes nothing, and a reused reference with a different body is refused.

Some items are partial and are listed in §5 and §7.

## 1 Objective and requirement IDs

Phase 06 makes the existing stock code one engine that purchasing, checkout, POS, counts and returns all use, and gives staff the screens to receive, inspect and check stock.

The existing build already had:

- balances per variant and location;
- devices with identifiers;
- order-line reservations;
- a movement table;
- purchase orders with a receive endpoint;
- quantity adjustments;
- serialized counts with inspection;
- locking in checkout.

The gap review (§3) found these missing:

- one writer of balances;
- quarantine for quantity stock;
- purchase cost per device and an average cost;
- idempotent receipts;
- immutable history;
- reconciliation;
- lock retry;
- the second-person rule for counts;
- usable admin screens.

Requirements: **BR-07** Device identity (AT-BR07-1, -2, -4), **BR-08** Balances (AT-BR08-1 to -5), **BR-09** Reservations (AT-BR09-2 to -5), **BR-10** Movements (AT-BR10-1 to -4), **BR-11** Purchasing (AT-BR11-1 to -5), **BR-01** One stock for both channels (AT-BR01-3), **BR-17** POS (AT-BR17-2, -3), **NFR-04** and **NFR-05** (schema, checks). Decision: **D-18**.

## 2 Owner decisions

Asked in the development chat on 2026-12-15, before any change:

| Question | Owner's answer | Effect |
| --- | --- | --- |
| Which cost does a sale record? (D-18) | **"Actual purchase cost"** | Each phone keeps the cost from its receipt. Quantity stock keeps a moving weighted average of accepted receipts. The order line stores the cost at the moment of sale. D-18 is **Approved** in the [decision register](../business/decision-register.md). |
| How much stock does the shop show? | **"Exact counts"** | The shop keeps showing the exact available number, as it does today. The API guide records this as an owner decision instead of the contract's stock label. |
| Who approves a stock count? | **"Second person, owner exempt"** | A count needs a second person to approve it, except that the owner may approve their own. This applies to quantity adjustments and serialized counts. D-06 (manager limits in general) stays Proposed. |
| How should the MySQL tests run? | **"I'll run the command"** | The owner runs one command in their own terminal, where their database settings are set. Django creates and removes a throwaway `test_smcs` database. Results go in §4b. |

Design choices made without asking, each reversible:

| Choice | Why |
| --- | --- |
| Keep the existing tables (`Inventory`, `DeviceUnit`, `StockMovement`) and add fields, instead of the target tables in ADR-0002 | ADR-0010: evolve the existing build. The differences are listed in [ADR-0002](../architecture/adr/ADR-0002-shared-stock-engine.md#phase-06-outcome). |
| Serial custody is the device status; the `quarantined` counter is for quantity stock only | A device is one row already, so a counter would be a second record of the same fact. |
| History is append-only in the application, not by database triggers | MySQL with binary logging needs an extra privilege for triggers. Updates and deletes through the ORM raise `AppendOnlyError`, and the API has no write path. |
| Idempotency uses a reference per resource (receipt, adjustment, stock action, count) | The contract's `Idempotency-Key` table is not built yet; each reference has a unique constraint and a payload signature. |
| Quarantined quantity is left out of the average cost; returning it to sale does not change the average | The average describes sellable stock, and a restock is not a new purchase. |
| Stock that existed before Phase 06 has no average and no device cost | The catalog cost is used until the next receipt, so no cost is invented. |

## 3 Changes

### Gap review of the existing build

| Already present (kept) | Missing (added in Phase 06) |
| --- | --- |
| Balance per variant and location; `reserved ≤ on_hand` and non-negative by constraint | One writer of balances (`apply_movement`), with a guarded update that also rechecks the before values |
| Devices with unique serial numbers and identifiers; device statuses | IMEI check digit; up to 4 IMEIs; a known serial or IMEI refuses the whole receipt |
| Order-line reservations; locks in checkout; POS sale in one transaction | Stable lock order everywhere; replay of lock timeouts and deadlocks |
| Movement table with on hand and reserved before and after | Quarantined before and after; append-only; an index per balance |
| Suppliers, purchase orders, receive endpoint | Partial receipts with accepted and rejected (quarantine) quantities, idempotent references, cost per device, moving average, close order, supplier edit |
| Quantity adjustments; serialized counts with inspection | Second-person rule with the owner exemption; references on adjustments; quarantine, restock and write-off for quantity stock |
| Expiry job that keeps payment-uncertain holds | A count of those holds for payment review |
| Admin stock and purchase tables (read-only, one form) | Reconciliation, unit detail, movement ledger and the screens in §3 Frontend |

### Backend

- [models.py](../../backend/commerce/models.py):
  - `Inventory.average_cost` (4 decimal places) with the `average_cost_nonnegative` constraint;
  - `DeviceUnit.unit_cost`;
  - `StockMovement` gains `before_quarantined`, `after_quarantined`, the `movement_balance_idx` index and append-only behaviour (`AppendOnlyQuerySet`, `AppendOnlyError`);
  - `StockAdjustment.reference`, unique per balance and requester;
  - new `StockAction` (quarantine, restock, write-off) with a unique reference per balance.
- [0005_stock_engine_costing.py](../../backend/commerce/migrations/0005_stock_engine_costing.py): gives existing adjustments the reference `legacy-<id>` before the unique constraint is added. Tested backwards and forwards (§4).
- [stock.py](../../backend/commerce/stock.py) (new), the engine:
  - `lock_balances` and `lock_balance`;
  - `apply_movement`, the only code that writes a balance;
  - `sale_cost` and `blended_cost` (D-18);
  - `run_with_lock_retry` for MySQL errors 1205 and 1213 (three tries, then `409`);
  - `reconcile` (devices, open-order reservations, the last ledger line, and with `full` the whole ledger chain).
- [inventory_services.py](../../backend/commerce/inventory_services.py) (new):
  - `create_purchase`, `receive_purchase` and `close_purchase`;
  - `request_adjustment` and `review_adjustment`;
  - `stock_action`;
  - identifier checks, the Luhn check and masking;
  - `may_approve_own`.
- [services.py](../../backend/commerce/services.py):
  - checkout, POS, fulfilment, cancellation, expiry and returns now call `apply_movement`;
  - the sale cost is estimated at checkout, taken from the reserved devices, and fixed at completion;
  - quantity returns that are not restocked go to quarantine through the engine;
  - new `expired_holds_awaiting_payment`.
- [inventory_views.py](../../backend/commerce/inventory_views.py) (rewritten):
  - balance filters and the low-stock flag;
  - unit detail with masked identifiers;
  - movements with quarantine values;
  - reconciliation;
  - stock actions;
  - supplier edit;
  - purchase detail, receive and close;
  - adjustment references.
  - Costs are shown only with `see_cost`.
  - Every write goes through the lock retry.
- [serialized_counts.py](../../backend/commerce/serialized_counts.py) and [count_views.py](../../backend/commerce/count_views.py): use the engine, the owner exemption and the lock retry.
- [commerce_views.py](../../backend/commerce/commerce_views.py): checkout and POS use the shared lock retry.
- [urls.py](../../backend/smcs/urls.py): reconciliation, stock actions, unit detail, supplier detail, purchase detail and close.
- [settings.py](../../backend/smcs/settings.py): schema enum names `StockActionKind` and `KindEnum`. Pinning `KindEnum` keeps the Phase 05 name.
- [check_stock.py](../../backend/commerce/management/commands/check_stock.py) (new): `manage.py check_stock [--full] [--json]`. It exits 1 when anything disagrees.
- [expire_smcs_orders.py](../../backend/commerce/management/commands/expire_smcs_orders.py): reports "Expired reservations left for payment review: N".
- [seed_demo.py](../../backend/commerce/management/commands/seed_demo.py): sample stock is received through the engine, with costs.
- Tests:
  - [test_inventory.py](../../backend/commerce/test_inventory.py) (new): 24 tests, 6 of them MySQL-only races.
  - [test_serialized_counts.py](../../backend/commerce/test_serialized_counts.py): a manager cannot approve their own count; the owner can.
  - [test_commerce.py](../../backend/commerce/test_commerce.py): the expiry test also checks the payment-review count.

### Frontend

- [inventoryAdmin.tsx](../../frontend/src/inventoryAdmin.tsx) and [inventory-admin.css](../../frontend/src/inventory-admin.css) (new) replace the old stock, unit, movement, adjustment and purchase screens in [admin.tsx](../../frontend/src/admin.tsx). All text is bilingual.
  - **Inventory:**
    - stock lines with on hand, reserved, available, quarantine, average cost (with cost access) and a status badge;
    - search, tracking filter and a low-stock-only switch.
  - **Stock detail:**
    - **Devices:** a status filter and device detail (purchase cost, received date, photos, inspection). Actions: move to quarantine, return to sale, mark damaged. Each action is confirmed and needs a reason.
    - **Movements:** the ledger, before → after.
    - **Quarantine & write-off** for quantity stock.
  - **Counts:**
    - quantity adjustments, where the owner exemption is shown in the text and the buttons;
    - serialized counts (existing component, now with the owner exemption).
  - **Reconciliation:** "Check stock now".
  - **Purchasing:**
    - orders by Open / Received / Closed / All, each with its receipts;
    - receiving with scanner or manual entry: serial then IMEIs, per-device outcome, inspection, warranty and photos, accepted and failed quantities;
    - checks in the browser before sending;
    - close with a reason;
    - create an order;
    - suppliers, with inline edit and add.
  - Each action keeps one reference for the same content, so a retry after a lost response records nothing twice.
- [stockInput.ts](../../frontend/src/stockInput.ts) (new) and [stockInput.test.ts](../../frontend/src/stockInput.test.ts): scan handling, Luhn check, device problems, quantity still due.
- [catalogAdmin.tsx](../../frontend/src/catalogAdmin.tsx): the confirmation dialog can keep its confirm button disabled until a required reason is entered.
- [SerializedCount.tsx](../../frontend/src/SerializedCount.tsx): the owner may review their own count.
- `receiptDevices.tsx` removed (replaced by the receiving form).

### Documentation

- [decision-register.md](../business/decision-register.md): D-18 approved. The summary is now 5 Approved · 35 Proposed · 7 Blocked.
- [docs/api/README.md](../api/README.md): "Inventory and purchasing (as built in Phase 06)", covering endpoints, rules, the three owner decisions and busy-database answers.
- [ADR-0002](../architecture/adr/ADR-0002-shared-stock-engine.md): "Phase 06 outcome", with what was built against each point of the decision.
- [check_phase06.py](checks/check_phase06.py) (new).

## 4 Commands and exit status

All on the development machine, 2026-12-15, SQLite unless stated.

| Command | Exit | Result |
| --- | --- | --- |
| `manage.py makemigrations commerce` (first run) | 1 | Asked for a default for the new `reference` column; the migration was written with an empty default plus the numbering step |
| `manage.py test --parallel 1` (after the engine refactor, before the new tests) | 0 | 125 tests OK, 3 skipped |
| `manage.py test commerce.test_inventory` | 0 | 24 tests OK, 6 skipped (MySQL-only) |
| `manage.py test --parallel 1` (final) | 0 | 149 tests OK, 9 skipped (MySQL-only) |
| `ruff check` on the backend | 0 | All checks passed |
| `manage.py spectacular --validate --fail-on-warn` (first run) | 1 | One warning: two `kind` choice sets shared a name |
| `manage.py spectacular --validate --fail-on-warn` (final) | 0 | 0 errors, 0 warnings. Compared with Phase 05 the schema only gains components; `KindEnum` keeps its name |
| `manage.py makemigrations --check --dry-run` / `manage.py check` | 0 / 0 | No changes / no issues |
| Scratch database: `migrate`, `seed_demo`, three old-style adjustments, `migrate commerce 0004`, `migrate commerce` | 0 | Reverse and forward applied; references became `legacy-1` to `legacy-3`; `check_stock --full` reconciles |
| `manage.py check_stock --full` on a freshly seeded scratch database | 0 | "Stock reconciles: balances match devices, open orders and the ledger." |
| `tsc --noEmit` (app) / `tsc` over test files with the Phase 03 stub | 0 / 0 | Pass |
| Frontend unit tests on the local stand-in for Vitest | 0 | 25 passed (9 new for scanning and device checks) |
| `vite build` (`--max-old-space-size=512`, scratch output) | 0 | Built in 4.9 s |
| `scripts/check_secrets.py` (new files marked intent-to-add so they are scanned) | 0 | 0 problems in 363 tracked files |
| `check_phase00.py docs/business` / `01` / `02` / `03` / `04` / `05` | 0 | PASS / 23 passed, 1 skipped / 18 / 79 / 86 / 74 passed. `01` failed once on a link to this report before it existed |
| `check_phase06.py` | 0 | All passed (after this report was written) |

`npm audit` was not re-run: no dependency changed.

### 4a Browser checks

A throwaway API on port 8016 (scratch SQLite, `seed_demo`) and Vite on 5182 were started for this and stopped afterwards. Your servers on 8000 and 5173 were not touched. Signed in as the demo manager.

| Check | Result |
| --- | --- |
| Admin → Inventory | 11 stock lines, 5 low or out of stock, 0 in quarantine; average cost shown, "per device" for phones |
| Galaxy S25 Ultra Silverblue → device detail | Status, serial, grade "Not graded", battery "Unknown", purchase cost $920.00, received date |
| Move to quarantine | Modal dialog, focus on Cancel. Confirm stays disabled until a reason is entered (**fixed during this check**: the button was enabled with an empty reason) |
| Quarantine, then return to sale | Status Quarantined, then Available. The ledger shows Quarantine 4 → 3 and Serial Inspection 3 → 4 with the reasons as typed (**fixed during this check**: reasons were being title-cased by the display style) |
| Charger: quarantine 3, write off 2 | On hand 24 → 21 and quarantine 0 → 3, then quarantine 3 → 1; write-off confirmed in a danger dialog; both listed with reason and person |
| Check stock now | "All 11 balances reconcile." |
| Create purchase order | 2 Silverblue phones at $905 and 10 chargers at $11; "Created PO-…" |
| Receive: scan serial, then IMEI; chargers 5 accepted, 1 failed | Device row filled from two scans. Order Partial: 1 of 2 phones, 6 of 10 chargers; one receipt listed |
| Receive the last phone | **Fixed during this check:** after the serial of the last device still due, the scanner field disabled itself, so that device's IMEI could not be scanned. It now stays open for its IMEIs, and a further serial is refused with a message (unit test added) |
| Send a receipt reusing the first IMEI | "IMEI 490154203237518 is already recorded for another device. No stock was received." |
| Average cost after the receipt (API) | $11.8077 = (21 × $12 + 5 × $11) / 26; quarantined chargers left out |
| Full reconciliation (API) | No problems |
| Stock keeper (API, own session) | No cost fields; creating a purchase order `403`; write-off `403`; quarantine `201`; no balance edit route (`404`) |
| Receiving form at 375 px | Device fields stack; no sideways page overflow; tables scroll inside their frames |

### 4b MySQL race tests

**Deferred by the owner on 2026-12-15 ("Skip MySQL for now"); not run.** When it is run, run this from `backend` in a terminal where the `DB_*` settings point at MySQL:

```powershell
..\.venv\Scripts\python.exe manage.py test commerce.test_inventory commerce.test_commerce commerce.test_serialized_counts --parallel 1
```

Django creates and removes a throwaway `test_smcs` database; the MySQL user needs rights on it (`GRANT ALL PRIVILEGES ON test_smcs.* TO 'smcs'@'localhost';`). Until this passes, the concurrency gate stays open and Phase 06 should not be relied on for live selling.

## 5 Acceptance checklist

| Item (Phase 06 prompt / acceptance test) | Status | Evidence |
| --- | --- | --- |
| Locations, balances, units and identifiers, inspection, suppliers, purchase orders, receipts, reservations, immutable movements | PASS | Models (§3); reservations are order lines, not a table (§7) |
| Sellable stock separate from non-sellable custody | PASS | `quarantined` for quantity stock; device status for serial stock; `test_quarantine_restock_and_write_off`, `test_serialized_quarantine_moves_one_available_device` |
| Non-negative stock and reserved ≤ sellable (AT-BR08-4) | PASS | Constraints and the engine guard; `test_engine_and_database_refuse_negative_or_over_reserved_stock` |
| Unique identity; dual IMEI; serial numbers; unknown inspection fields (AT-BR07-1, -2) | PASS | `test_identifier_rules`; browser §4a. Unknown battery and grade shown as unknown |
| 10 on hand / 3 reserved, fulfil one → 9/2/7 (AT-BR08-1, -2) | PASS | `test_fulfilling_one_of_three_reservations_gives_9_2_7_and_releases_reconcile` |
| Quarantine lowers sellable stock but not custody (AT-BR08-3) | PASS | Same tests as the custody row |
| Serial counts reconcile with balances (AT-BR08-5) | PASS | `reconcile` after scripted scenarios; `test_reconciliation_reports_each_kind_of_mismatch`; `test_demo_seed_stock_reconciles` |
| `receive_purchase`: partial, idempotent, accepted vs quarantine, cost snapshot (AT-BR11-1 to -4) | PASS | `test_partial_receipts_quarantine_costs_and_idempotency`, `test_moving_average_and_sale_cost_snapshot` |
| Reserve, release, fulfil, POS reserve, cancelled and expired release | PASS | Existing commerce tests on the new engine; 9/2/7 test |
| Expiry hands payment-uncertain cases to review (AT-BR09-4) | PASS | `test_expiry_releases_unpaid_stock_and_preserves_ambiguous_payment` (now also checks the review count) |
| Adjustment with approval; quarantine; inspection; restock; count reconciliation | PASS | `test_counts_need_a_second_person_except_the_owner_and_are_idempotent`, serialized count tests, stock action tests |
| Damaged return excluded from sellable stock | PASS | `test_paid_refused_shipment_can_be_returned_and_refunded` (a quarantined return stays out of sale), now through the engine; quantity returns that are not restocked go to quarantine |
| Stable lock order; multi-item operations atomic (AT-BR09-3) | PASS | Lock order in `stock.py`; `test_multi_item_checkout_is_all_or_nothing` |
| Lock retry | PASS | `test_lock_errors_are_replayed_then_reported_as_busy` (simulated); `test_deadlock_victim_is_replayed` waits for MySQL |
| No external calls inside locks (AT-BR09-5) | PARTIAL | Code review: no network call inside the stock transactions. No instrumented test |
| API: availability, stock by variant and location, unit status, low stock; identifiers masked in public (AT-BR07-4, AT-BR11-5) | PASS | `test_inventory_filters_units_and_masking`, `test_cost_is_hidden_without_cost_access` |
| No manual balance editing (AT-BR10-4) | PASS | No write route; `test_catalog_editor_cannot_change_stock`; `check_phase06.py` scans for balance writes outside `stock.py` |
| Movements: one per balance change, before and after, append-only (AT-BR10-1, -2) | PASS | `test_movements_are_append_only`; ledger checks in reconciliation. Enforced in the application, not by triggers (§7) |
| Idempotency conflicts reject changed payloads (AT-BR10-3, AT-BR11-2) | PASS | Receipt, adjustment and stock-action tests |
| Admin UI: suppliers, purchase orders, receiving with scanner or manual entry, overview, unit inspection and detail, movements, count approval, low stock | PASS | §3 Frontend; browser §4a |
| A POS stock change is visible online (AT-BR01-3); a reserved unit cannot be sold at POS (AT-BR17-2); repeated completion is one sale (AT-BR17-3) | PASS | Same balance for both channels; existing commerce tests; `test_repeated_receipt_and_fulfilment_apply_once` (MySQL) |
| MySQL tests with independent connections: last unit, duplicate receipt and fulfilment, identifier collision, opposite-order carts, count vs checkout, deadlock replay (AT-BR09-2) | **PENDING** | Six tests written; waiting for the owner's run (§4b) |
| **Gate:** invariant holds under concurrency | **PENDING** | Needs §4b |
| **Gate:** serial and quantity totals reconcile | PASS | `check_stock`, tests, browser §4a |
| **Gate:** no product-admin bypass | PASS | Catalog creates a zero balance only; balance writes only in `stock.py` |
| **Gate:** idempotency proven | PASS on SQLite | Sequential repeats in tests; the concurrent repeat is in §4b |

## 6 API examples

```http
POST /api/v1/admin/purchases/12/receive/   {"reference": "rcpt-7f2c", "lines": [
                                              {"line": 30, "accepted": 1, "units": [{"serial_number": "r5cy12ab34z", "imeis": ["490154203237518"]}]},
                                              {"line": 31, "accepted": 5, "rejected": 1}]}
                                           → 201 {"status": "PARTIAL", "lines": [{"quantity": 2, "received": 1, …}, {"quantity": 10, "received": 6, …}], …}
(same request again)                       → 200 (nothing recorded twice)
(same reference, "accepted": 4)            → 409 {"detail": "This receipt reference was already used for different quantities or devices."}
POST /api/v1/admin/inventory/9/actions/    {"kind": "WRITE_OFF", "quantity": 2, "reason": "Cable cut", "reference": "wo-1"}
                                           → 201, or 403 for a stock keeper
GET  /api/v1/admin/inventory/reconciliation/?full=true  → 200 {"balances": 11, "full": true, "problems": []}
POST /api/v1/admin/adjustments/5/review/   {"decision": "APPROVED"}  (by the person who asked, not the owner)  → 403
```

## 7 Unresolved issues, risks and notes

### Open items for the owner

1. **Run the MySQL tests** (§4b) when convenient; you deferred them on 2026-12-15. Do this before live selling.
2. **Back up your MySQL `smcs` database, then run `migrate`.** This applies 0004 (Phase 05) and 0005. MySQL cannot roll back table changes, so the backup is the way back. Then **restart your Django on 8000**.
3. Review and merge `phase/03-foundation` to `phase/06-inventory` into `main` (none merged; no remote for CI).
4. D-09 (Phase 04) and D-01 (Phase 02) still await approval. D-06 stays Proposed; this phase used only its count rule, as you answered.
5. The draft "Clear Case for iPhone 16 Pro" still needs a real photo.

### Known gaps carried forward

- **Concurrency is unproven until §4b runs.** SQLite serializes writers, so the race tests only run on MySQL.
- **History is append-only in the application only.** A person with direct database access can still change rows; there are no triggers.
- **One location.** Locks, reservations and reconciliation use the main store. There are no transfers between locations.
- **Reservations are order lines,** not the reservation table of the design. Holds have no separate expiry per line.
- **No instrumented test** that no network call happens while stock is locked (AT-BR09-5).
- **Idempotency is per resource,** not the contract's `Idempotency-Key` header with stored replies. Errors still use DRF's body, not the contract's problem format.
- **Purchase orders cannot be edited** after creation; close one and create another. There are no supplier returns yet.
- **Low stock** is a filter and a badge; there is no alert or notification.
- **Exact stock counts are public** by owner decision (§2).
- **Not run:** real ESLint, Vitest, CI and automated browser tests (owner chose CI only; no remote).

### Risks

- **Old stock has no purchase cost.** Balances and devices from before Phase 06 use the catalog cost until their next receipt, so early profit figures follow the catalog cost.
- **Payment-uncertain holds stay reserved** until payment review resolves them. The expiry job prints how many; Phase 09 adds the provider resolver.
- **A lock error inside an outer transaction is not replayed** (it would repeat only part of the work). It is answered with `409`, and the client retries the whole request with the same reference.
