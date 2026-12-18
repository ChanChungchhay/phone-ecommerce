# Phase 11 — POS, cash register and shared checkout

**Date:** 16 December 2026
**Branch:** `phase/11-pos`, from the Phases 08–10 commit `7756054`. Not committed yet.
**Result:** Gate **PASS** on SQLite and in the browser with the KHQR simulator (§6). The three MySQL race tests are written and wait for the owner's run (§4b). No real payment was made.

## 1 Objective

Sell at the till through the same catalog, stock and order service as the shop, with a cash register that is counted and reviewed. Requirements: BR-01 (one connected store), BR-02 (roles), BR-17 (POS), BR-18 (cash handling), BR-19 (pickup at the store), BR-22–BR-26 (KHQR at the till, verification, exceptions, reconciliation, refunds), NFR-01 (usability), NFR-02 (accessibility).

## 2 Owner decisions

The owner answered these in the development chat on 16 December 2026 and chose the recommended option each time.

| Question | Answer | Effect |
| --- | --- | --- |
| Shift and cash rules (D-08)? | "As proposed (Recommended)" | D-08 approved. One open shift per register and per cashier. Cashiers record paid-in and paid-out cash with a reason. Any count difference goes to a manager; above USD 5 (or the riel equivalent) it goes to the owner. |
| Discount limits (D-07)? | "Owner unlimited (Recommended)" | D-07 approved with a change. Cashiers cannot discount; managers may give up to 10% of the sale, not per line; the owner may give any amount. Every discount needs a reason and is audited. |
| Receipt details (D-16)? | "Owner-editable details (Recommended)" | The owner sets the store name, address, phone and footer in Admin. Documents are titled "Receipt", never "tax invoice", and numbered R-000001…. D-16 stays Blocked for the legal format. |
| How should the MySQL tests run? | "I'll run the command (Recommended)" | Tests are written; the owner runs the command in §4b. Claude did not use the MySQL password. |

**Assumptions**
- A sale, its tender and its change use one currency, the register's (D-14 default, still Proposed). The till takes no split payment.
- A cashier who needs a discount asks a manager to ring the sale. The till has no manager-override prompt.
- A device or its sale is never shown with its full serial or IMEI on a receipt; the last characters are shown.
- Pickup at the till collects cash only. A pay-at-store pickup order paid by QR is not built (§8).

## 3 Changes

**Backend**
- `operations/models.py`, `migrations/0004_registers_movements_receipts.py`:
  - New models: `Register` (name, currency, on/off), `CashMovement` (paid in or out, reason, key unique per shift), `StoreProfile`, `DocumentSequence` and `Receipt`.
  - The receipt keeps the store details as issued.
  - `CashShift` gained its register and `review_level`.
  - The migration seeds a "Front counter" USD register and back-fills receipts for paid orders.
- `operations/services.py`:
  - Opening a shift locks the register row, so each register and each cashier has at most one open shift.
  - Running totals; paid-in and paid-out with a key.
  - Close with the expected count and the D-08 review level; manager or owner sign-off; whole-riel checks.
- `operations/receipts.py` (new): `issue_receipt`. Idempotent, numbered under a lock, and copies the store details.
- `operations/views.py`, `urls.py`: shift listing with the till's D-07 limit, open and close, cash movements, cash shift review, registers, store profile.
- `commerce/pos.py`, `pos_views.py` (new):
  - Scanner lookup by SKU, barcode, serial or IMEI (POST, throttled).
  - This cashier's unfinished sales.
  - Pickup lookup by pickup reference.
  - Cancel an unpaid till QR: close it, check once, then release.
- `commerce/services.py`:
  - `pos_discount_cap` (D-07).
  - The POS sale requires an open shift in the sale currency; tender must cover the total.
  - Receipts are issued when payment is verified.
- `commerce/commerce_views.py`:
  - The POS sale accepts `KHQR` (PayWay when enabled) as well as the simulator.
  - Orders gain `amount_due` and `receipt_number`; new receipt document route.
- `commerce/payments.py`: issues the receipt on capture.
- `commerce/gateways.py`: the simulator can close a pending QR.
- `commerce/models.py` + `migrations/0010_variant_barcode.py`: unique optional `Variant.barcode`.
- `commerce/catalog_views.py`: barcode in the admin editor, normalized and checked for duplicates.
- `commerce/access.py`: owner capabilities `manage_store`, `review_cash_escalations`, `discount_pos_unlimited`.
- `commerce/commerce_urls.py`: the new routes.
- `smcs/settings.py`: `SMCS_CASH_OWNER_REVIEW_USD`, the two lookup throttles and an OpenAPI enum name.
- Tests:
  - `commerce/test_pos.py` (new, 19 tests, including 3 MySQL race tests).
  - `test_commerce.py`: receipt numbers.

**Frontend**
- `pos.tsx` (rewritten):
  - Search with focus shortcuts, and scanner capture anywhere on the page.
  - Product grid; cart with one line per device and an exact-device picker that hides devices already in the sale.
  - Accessory quantities up to the stock; optional customer; D-07 discount with a reason.
  - Sticky totals; cash entry with quick amounts and change.
  - KHQR pending, verified, park, resume, cancel and hand over.
  - Offline banner; "Sale not confirmed yet" with **Check again**, which resends the same key and body.
  - Double-submit guard; shortcut help dialog.
- `pos-logic.ts` (new, with tests): money in minor units, tender check, discount cap, cart lines, scanner timing, blocked-sale reasons, count review hint.
- `pos-shift.tsx` (new): open a shift on a free register; cash drawer; paid in and out; close with the review hint; recent shifts.
- `pos-pickup.tsx` (new):
  - Pickup lookup, cash collection with change, and handover.
  - The unfinished sales list.
- `receipt.tsx`, `receipt.css` (new): printable receipt at `/orders/:id/receipt` (A4 or an 80 mm roll); reprints show the issued copy.
- `storeSettings.tsx` (new): **Cash shifts** review and **Store & registers**.
- `admin.tsx`, `access.ts` (+ test): the two admin screens.
- `catalogAdmin.tsx`: barcode field.
- `main.tsx`: receipt route.
- `customer.tsx`: receipt link on the order page.
- `api.ts`: types.
- `pos.css` (new): POS styles.

**Docs and config**
- Decision register: D-07 and D-08 approved; notes on D-05, D-14 and D-16; counts and summary paragraph.
- `role-matrix.md`: D-07 note.
- `docs/api/README.md`: Phase 11 section.
- `docs/payments.md`: cash shift runbook.
- `README.md`: till walk-through.
- `.env.example`, `.env.staging.example`, `compose.staging.yaml`: owner review limit.
- `check_phase11.py` (new) and this report.
- `check_phase10.py`: its fixed "13 Approved" count now accepts later approvals. `check_phase00` still checks the counts against the rows.

## 4 Commands

Run on Windows with `TMP`/`TEMP` in `.runtime/tmp` and SQLite unless noted. Exit status as reported.

| Command | Result |
| --- | --- |
| Starting point (Phase 10 report) | 248 tests OK, 16 skipped |
| `manage.py test commerce.test_pos --parallel 1` | 0 — 19 tests OK, 3 skipped (MySQL only) |
| `manage.py test --parallel 1` (full) | 0 — 267 tests OK, 19 skipped (16 earlier + 3 MySQL races) |
| `ruff check .` (backend) | 0 |
| `manage.py check` | 0, no issues |
| `manage.py makemigrations --check --dry-run` | 0 — No changes detected |
| `manage.py spectacular --validate --fail-on-warn` | 0 |
| `tsc -p tsconfig.json --noEmit` / test config | 0 / 0 |
| `node run-unit-tests.cjs` | 0 — 66 passed |
| `eslint .` (already installed locally) | 0 — 0 errors, the same 7 older `exhaustive-deps` warnings, none in Phase 11 files |
| `vitest run` (already installed locally) | 0 — 66 passed |
| `vite build` (to a scratch folder) | 0 |
| `python -m unittest discover -s ../deploy` | 0 — 7 OK |
| `check_phase00.py docs/business` … `check_phase10.py`, after the document edits | 0 — all PASS (`check_phase09` runs its 38 tests: OK, 2 skipped) |
| `check_phase11.py` | 0 — 75 passed, 0 failed, including the Phase 11 tests on SQLite with the 3 MySQL tests skipped |
| `scripts/check_secrets.py` | 0 — 0 problems in 425 tracked files; the same rules over those plus the 16 untracked Phase 11 files also found 0 |

### 4a Browser checks

These ran on a scratch API (port 8011) and storefront (port 5181) over a scratch SQLite database, signed in with the seeded demo accounts. The owner's servers on 8000 and 5173 were not touched. Both scratch servers were stopped afterwards, and the scratch launch entries were removed.

1. **Cash sale.** The cashier opened a shift with a $20 float. Scanning the earbuds barcode added them. $40 cash was refused ("Cash received is less than the total."). $50 gave $1.00 change; F9 was pressed twice. The database held exactly one order, one cash entry, one stock movement and receipt R-000001.
2. **QR sale.** A Pixel was sold by serial number; the picker hid the device already in the sale. The KHQR demo code reserved the stock. A simulated success was picked up by polling. The cashier parked the sale ("Serve someone else"), resumed it from **Unfinished sales** and handed it over. The receipt shows the serial as "•••• -002".
3. **Lookup.** A lowercase SKU worked; an unknown code showed "No item matches".
4. **Offline.** The browser's offline event showed the banner and disabled **Take cash**; F9 did nothing. Back online, the till worked again.
5. **API stopped mid-sale.**
   - The till showed the offline banner and **Sale not confirmed yet**, and locked the cart.
   - **Check again** while the API was still down did not report a sale.
   - After the restart, **Check again** completed the sale once (one order and one receipt each time).
6. **Pickup at the till (F6).** The lowercase pickup reference found the order, and $50 cash was collected. Handover completed it with a receipt; no POS order was created.
7. **Cancelled QR.** A two-step cancel made the order CANCELLED and the attempt EXPIRED, and released the stock.
8. **Drawer.**
   - Paid out $5 for cleaning supplies; expected cash $136.
   - The close hint showed owner review for 130, manager review for 134 and a match for 136. The shift closed at 134.
   - The owner signed off the manager-level difference in **Admin → Cash shifts**.
9. **Store & registers.** The owner saved the receipt details and added a "Riel till" KHR register. After the receipt snapshot change, a new sale's receipt printed "SmartMobile Demo Store", its address and phone.
10. **Gate: online after a till sale.**
    - Both remaining units of the pre-owned iPhone 16 Pro 128 GB were sold at the till; the tile turned "All in sale" before payment.
    - The storefront product page then showed that option **Out of stock** with "No devices available". The catalog API reported `available: 0`.
11. **Layout and keyboard.**
    - At tablet (768×1024) and phone (375×812) sizes nothing overflowed sideways; the "Current sale" bar hides while the cart is on screen.
    - The shortcut help opens with **?**, is a labelled modal and closes with Escape.
    - A scan typed with nothing focused added the item.
    - The viewport was reset afterwards.

### 4b MySQL race tests

**Not run by Claude** (owner's choice, 16 December 2026). In a terminal where the `DB_*` settings point at your MySQL server, run from `backend`:

```powershell
$env:DB_ENGINE = 'mysql'; ..\.venv\Scripts\python.exe manage.py test commerce.test_pos commerce.test_inventory commerce.test_commerce --parallel 1
```

Django creates and drops a throwaway `test_smcs` database, so the MySQL user needs rights on it: `GRANT ALL PRIVILEGES ON test_smcs.* TO 'smcs'@'localhost';`. The Phase 11 race tests are:

- The till and the shop race for the last unit; exactly one wins.
- The same sale is sent three times at once; it is recorded once.
- Two cashiers open the same register at once; one shift opens.

They also need the Phase 06 tests in that command to pass. Until this run passes, the concurrency part of the gate is pending.

## 5 Acceptance

| Requirement | Status | Evidence |
| --- | --- | --- |
| Opening float, authorized cashier, cash received and change, cash movements, close with count and discrepancy | Done | `ShiftTests`; browser checks 1 and 8 |
| One active session per register and cashier; permissions; audit; reconciliation | Done | Register lock; audit events `cash.*`; review in Admin; MySQL race test in §4b |
| Tender in the sale currency; insufficient tender refused; no split payment | Done | `test_tender_must_cover_the_total_in_the_shift_currency`; browser check 1 |
| Shared catalog and order service, channel POS | Done | `POSCheckout` uses the order service; storefront check 10 |
| Search by SKU, name or barcode; scanner support | Done | Lookup tests; `looksScanned` tests; browser checks 1, 3 and 11 |
| Device picker, accessory quantities, optional customer, authorized discount | Done | `test_discount_limits_follow_d07`; unit tests; browser check 2 |
| QR reserves stock; cash captures payment and hands over with a receipt in one transaction | Done | Sale and QR tests; browser checks 1 and 2 |
| Payment verified but handover pending: keep the reservation, recover, never a duplicate | Done | Resent-sale test; unfinished sales; browser checks 2 and 5 |
| Tablet and desktop UI: focus, grid, cart, IMEI picker, sticky totals, cash keypad, QR states, receipt print and reprint, conflict recovery | Done | Browser checks 1–11 |
| Minimal motion, large targets, shortcuts with help, labels; reserved, unavailable or damaged units blocked; no double-click sale | Done | `prefers-reduced-motion` rules; 409 tests; F9 twice in check 1 |
| Pickup: lookup by reference, amount due, collect, fulfil once, no POS sale | Done | `test_pickup_at_the_till_completes_the_original_order_once`; browser check 6 |
| Receipt: unique number, items, currency, discounts, payment, channel, warranty, business details; print CSS; reprint unchanged | Done | Receipt tests, including store details after an edit; browser check 9 |
| Offline: explicit pending state, unverified sales blocked | Done | Browser checks 4 and 5 |
| Tests: last unit POS vs online in MySQL; duplicate completion | **Pending** | Written (`POSConcurrencyTests`); owner runs §4b. Sequential versions pass on SQLite. |
| Tests: insufficient cash, invalid unit, payment timeout and recovery, reprint, shift reconciliation, cashier privilege denial, mock QR only | Done | `commerce.test_pos` |
| Mobile and tablet use | Done | Browser check 11 |

## 6 Gate

| Gate item | Result | Evidence |
| --- | --- | --- |
| A real cash sale updates order, payment and stock once | **PASS** | Browser checks 1, 5 and 10; the database counts after each |
| Online shows the item unavailable after a refetch | **PASS** | Browser check 10 |
| QR verified in mock | **PASS** | Browser check 2; QR tests |
| No false success while offline | **PASS** | Browser checks 4 and 5 |
| The same last unit at POS and online, in MySQL | **PENDING** | §4b |

## 7 Examples

Cash sale (shortened; IDs illustrative, numbers from browser check 10):

```json
{"items": [{"variant_id": 12, "quantity": 1, "unit_id": 31}, {"variant_id": 12, "quantity": 1, "unit_id": 32}],
 "expected_total": "1498.00", "payment_method": "CASH", "cash_received": "1500.00", "idempotency_key": "pos-…"}
```

```json
{"number": "SMCS-261216-XYMK6A", "channel": "POS", "status": "COMPLETED", "payment_status": "PAID",
 "total": "1498.00", "currency": "USD", "amount_due": "0.00", "receipt_number": "R-000001"}
```

Shift close from browser check 8 (shortened):

```json
{"register": "Front counter", "currency": "USD", "opening_float": "20.00", "expected_count": "136.00",
 "closing_count": "134.00", "discrepancy": "-2.00", "review_level": "MANAGER", "needs_review": true}
```

Scanner lookup of a barcode: `POST pos/lookup/` with `{"code": "8801234567890"}` returns the product, `"unit": null`, `"sellable": true` and `"reason": ""`.

## 8 Unresolved

1. **MySQL race tests not run** (§4b); the owner runs them. Do this before live selling.
2. **QR at pickup.** Pickup at the till collects cash only. The payment core ties a payment attempt to the order's own payment method, so a pay-at-store order paid by QR at the till needs a change there. Deferred.
3. **D-16 Blocked.** The receipt's legal format needs the accountant. Receipts issued before the owner entered store details, including those back-filled by the migration, keep a blank store header, because each receipt keeps the details it was issued with.
4. **D-14 Proposed.** Built on the default (one currency, no split payment); not approved yet.
5. **KHQR at the till with PayWay** uses the Phase 10 adapter when it is enabled, but has not run against the sandbox (D-35).
6. **Dev proxy.** When the API is stopped, Vite's proxy answers with an empty 500 instead of a 502. The till treats a 500 with no body as a lost connection; production nginx answers 502.
7. **Delegation.** The owner can give `manage_store`, `review_cash_escalations` and `discount_pos_unlimited` to other staff; there is no amount limit beyond the capability.
8. **Hardware.** No physical scanner or receipt printer was used. Scanner input was simulated with fast typing, and printing was checked with the print styles.
9. Phases 08–10 are committed on `phase/08-checkout` and not merged; Phase 11 is uncommitted.

## 9 Commit message

```text
Phase 11: POS, cash register and shared checkout

- Registers with one currency; one open shift per register and cashier
- Paid in and out with reasons; shift close with D-08 manager/owner review
- Lookup by SKU, barcode, serial or IMEI; scanner input anywhere on the till
- Cash sale completes order, payment, stock and receipt in one transaction
- KHQR at the till reserves stock; park, resume, cancel and hand over
- Pickup at the till by pickup reference, never a second sale
- Receipts R-000001... keep the store details as issued; print and reprint
- D-07 discounts: manager 10% of the sale, owner any amount, with reasons
- Lost connection resends the same sale; offline sells nothing
- D-07 and D-08 approved; MySQL race tests written for the owner to run

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
```
