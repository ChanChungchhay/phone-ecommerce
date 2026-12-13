# SMCS product backlog

**Phase:** 00 — Business analysis
**Status:** Prioritized backlog for V1 planning, built on proposed defaults. Owner sign-off pending.

Stories use the form *As a … I want … so that …* with Given/When/Then acceptance criteria. Each story lists its BRD IDs, build phase and acceptance tests from [requirements.md](requirements.md). Priorities: **Must** (V1 launch blocker), **Should** (expected in V1), **Could** (optional or V2).

## 1 Epics

| Epic | Name | Phases | BRD IDs | Priority |
| --- | --- | --- | --- | --- |
| E01 | Scope, architecture and contracts | 00, 01 | BR-01–30, NFR-04–06 | Must |
| E02 | Design system and UX | 02 | NFR-01–03, BR-03–05, BR-12–19, BR-27 | Must |
| E03 | Platform foundation and CI | 03 | NFR-04–06 | Must |
| E04 | Identity, roles and audit | 04 | BR-02, BR-04, BR-05, NFR-05 | Must |
| E05 | Catalog and compatibility | 05 | BR-03, BR-06, BR-07, BR-12, BR-13, BR-27 | Must |
| E06 | Inventory, devices and purchasing | 06 | BR-01, BR-07–11, BR-17 | Must |
| E07 | Storefront discovery | 07 | BR-04, BR-12, BR-13, NFR-01–03 | Must |
| E08 | Cart, checkout and online orders | 08 | BR-08, BR-09, BR-13–15, BR-22–24 | Must |
| E09 | Payments, mock gateway and KHQR | 09, 10 | BR-18–26 | Must |
| E10 | POS and cash register | 11 | BR-01, BR-02, BR-17–19, BR-22–26 | Must |
| E11 | Fulfillment, COD, pickup and notifications | 12 | BR-09, BR-14–16, BR-19, BR-25 | Must |
| E12 | Returns, refunds and warranty | 13 | BR-15, BR-20, BR-21, BR-24–26 | Must |
| E13 | Administration, reporting and reconciliation | 14 | BR-02, BR-04, BR-11, BR-25, BR-27, BR-28 | Must |
| E14 | Integration, quality and release | 15, 16, 17 | BR-01–28, NFR-01–06 | Must |
| E15 | V2 expansion | 18–23 | BR-29, BR-30 and V2 parts of BR-13, BR-18, BR-21, BR-22 | Could (not approved) |

## 2 User stories

### E01 Scope, architecture and contracts

**US-01-01 · Must** — *As the owner, I want every requirement mapped to a phase and a test, so that I can see the plan covers the whole BRD.*
- **Given** the BRD's 36 IDs, **when** I read [traceability.md](traceability.md), **then** every ID has at least one phase and one acceptance test.
- **Given** an unresolved policy, **when** I read [decision-register.md](decision-register.md), **then** it is marked Proposed or Blocked, never silently assumed for live use.
- Traces: all IDs · Phase 00

**US-01-02 · Must** — *As a reviewer, I want stock and payment flows designed before code, so that I can trace them without ambiguity.*
- **Given** the Phase 01 documents, **when** I follow the last-unit race and a duplicate KHQR callback, **then** each has a sequence diagram, lock order, state guards, owning tables and API contract.
- Traces: BR-08, BR-09, BR-23, BR-24, NFR-04 · Phase 01

### E02 Design system and UX

**US-02-01 · Must** — *As a Khmer-reading customer, I want Khmer text to render fully, so that I can read product details on my phone.*
- **Given** Khmer is selected, **when** I open a product page at 320 px width, **then** text uses Kantumruy Pro with Khmer line height and nothing is clipped or overlapped.
- Traces: BR-04, NFR-01 · Phase 02, 07

**US-02-02 · Must** — *As a customer sensitive to motion, I want animation to respect my system setting, so that browsing is comfortable.*
- **Given** reduced motion is enabled, **when** the home page loads, **then** the hero shows a static alternative and no parallax or auto-rotation runs.
- Traces: NFR-02 · Phase 02, 07, 15

**US-02-03 · Must** — *As the owner, I want every V1 screen and state designed, so that no flow ends in a dead end.*
- **Given** the screen map, **when** a reviewer follows each primary action, **then** it leads to a defined screen with loading, empty, error and success states.
- Traces: NFR-01, BR-12, BR-17, BR-27 · Phase 02

### E03 Platform foundation and CI

**US-03-01 · Must** — *As a developer on Windows 11, I want a documented fresh setup, so that I can run the system locally.*
- **Given** a fresh clone and the listed prerequisites, **when** I run the documented PowerShell commands, **then** MySQL, the API health endpoint and all three frontend shells respond.
- Traces: NFR-04, NFR-06 · Phase 03

**US-03-02 · Must** — *As a reviewer, I want CI to block broken changes, so that defects do not reach main.*
- **Given** a change that fails lint, type check, tests, build or migration check, **when** CI runs, **then** the run fails and names the failing job.
- Traces: NFR-04 · Phase 03

**US-03-03 · Must** — *As an operator, I want errors logged with a request ID and without secrets, so that I can investigate safely.*
- **Given** an API error, **when** it is logged, **then** the log has a request ID and no password, token, key or full IMEI.
- Traces: NFR-05, NFR-06 · Phase 03

### E04 Identity, roles and audit

**US-04-01 · Must** — *As a customer, I want to register, sign in and recover my password, so that I can manage my orders.*
- **Given** a new email, **when** I register and sign in, **then** I reach my account page.
- **Given** any email, **when** I request recovery, **then** the response is the same whether or not an account exists, and a reset link works once before expiring.
- Traces: BR-05, NFR-05 · Phase 04 · AT-BR05-1, AT-BR05-2

**US-04-02 · Must** — *As the owner, I want to create staff with restricted access, so that each person can do only their job.*
- **Given** I create a cashier, **when** the cashier calls the cost report or role endpoints directly, **then** the API returns 403 and the attempt is audited.
- Traces: BR-02 · Phase 04 · AT-BR02-1, AT-BR02-4

**US-04-03 · Must** — *As the owner, I want privilege escalation blocked, so that no one can take control of the system.*
- **Given** a manager, **when** they try to grant the owner role or a permission they lack, **then** the request is rejected and audited.
- **Given** one active owner, **when** anyone tries to remove or demote them, **then** the request is rejected.
- Traces: BR-02 · Phase 04 · AT-BR02-3

**US-04-04 · Must** — *As a customer, I want my data private, so that other customers cannot see it.*
- **Given** customer A is signed in, **when** A requests customer B's order or address by ID, **then** the API returns 404.
- Traces: BR-02, BR-05 · Phase 04 · AT-BR02-2

### E05 Catalog and compatibility

**US-05-01 · Must** — *As a manager, I want to create phone variants with unique SKUs, so that each sellable option has its own stock.*
- **Given** a phone model, **when** I create variants by RAM, storage, color and condition, **then** each gets a unique SKU, and a duplicate attribute combination or SKU is rejected.
- Traces: BR-06 · Phase 05 · AT-BR06-1

**US-05-02 · Must** — *As the owner, I want public product data stripped of internal fields, so that cost and device identifiers never leak.*
- **Given** a published variant with cost and units, **when** the public API returns it, **then** it contains no cost, supplier or full IMEI/serial.
- Traces: BR-05, BR-06, BR-07 · Phase 05 · AT-BR05-3, AT-BR06-4, AT-BR07-4

**US-05-03 · Must** — *As a customer, I want only truly compatible accessories suggested, so that I buy the right case or charger.*
- **Given** a case mapped only to Phone A, **when** I view Phone B, **then** the case is not shown as compatible.
- Traces: BR-06, BR-13 · Phase 05, 07 · AT-BR06-3

**US-05-04 · Must** — *As a customer buying a used phone, I want to see its real condition, so that I know what I am buying.*
- **Given** a used unit with no battery health recorded, **when** I view its listing, **then** battery health shows "unknown", with its actual photos and grade.
- Traces: BR-07 · Phase 05, 06 · AT-BR07-3

### E06 Inventory, devices and purchasing

**US-06-01 · Must** — *As a stock keeper, I want to receive partial deliveries with device identifiers, so that stock and devices are recorded accurately.*
- **Given** a PO for 5 phones, **when** I receive 3 with IMEIs and mark 1 defective, **then** sellable on-hand rises by 2, quarantine by 1, and the PO shows 3 of 5 received.
- Traces: BR-07, BR-11 · Phase 06 · AT-BR11-1, AT-BR11-3

**US-06-02 · Must** — *As a stock keeper, I want a repeated receipt to have no extra effect, so that double clicks don't inflate stock.*
- **Given** a submitted receipt, **when** the same receipt is submitted again, **then** stock and movements are unchanged and the original result is returned.
- Traces: BR-10, BR-11 · Phase 06 · AT-BR11-2, AT-BR10-3

**US-06-03 · Must** — *As the owner, I want the last unit sold only once, so that we never oversell.*
- **Given** one available unit, **when** an online checkout and a POS sale request it simultaneously on separate connections, **then** exactly one succeeds and the other gets OUT_OF_STOCK.
- Traces: BR-08, BR-09, BR-17 · Phase 06 · AT-BR09-2

**US-06-04 · Must** — *As a manager, I want non-sellable units excluded from availability, so that damaged stock is never sold.*
- **Given** 10 on-hand, **when** one unit is quarantined, **then** sellable on-hand is 9 while physical custody stays 10.
- Traces: BR-08 · Phase 06 · AT-BR08-3

**US-06-05 · Must** — *As a manager, I want count discrepancies approved before stock changes, so that adjustments are controlled.*
- **Given** a count shows 1 fewer charger than the system, **when** the stock keeper requests an adjustment, **then** stock is unchanged until an authorized user (not the requester) approves, and the approval writes a compensating movement.
- Traces: BR-10, BR-11 · Phase 06 · AT-BR10-1, AT-BR10-4

**US-06-06 · Must** — *As an auditor, I want stock history immutable, so that records can be trusted.*
- **Given** any movement record, **when** any user or service tries to edit or delete it, **then** the change is rejected.
- Traces: BR-10 · Phase 06 · AT-BR10-2

### E07 Storefront discovery

**US-07-01 · Must** — *As a customer, I want to filter and sort phones and share the link, so that I can find and return to the right phones.*
- **Given** filters for brand, price, storage and condition, **when** I apply them and reload, **then** the same results and filters appear from the URL.
- Traces: BR-12 · Phase 07 · AT-BR12-1

**US-07-02 · Must** — *As a customer, I want the price and availability to follow my variant choice, so that I know what I'm buying.*
- **Given** a product with several variants, **when** I choose a storage and color, **then** SKU, price and availability update to that variant.
- Traces: BR-12 · Phase 07 · AT-BR12-2

**US-07-03 · Must** — *As a customer, I want to compare two or three phones, so that I can choose between them.*
- **Given** three phones in comparison, **when** I open the comparison page, **then** differences are highlighted and missing specs show "unknown".
- Traces: BR-13 · Phase 07 · AT-BR13-4

**US-07-04 · Must** — *As a customer, I want unavailable items clearly not buyable, so that I'm not misled.*
- **Given** a variant with zero availability, **when** I view it, **then** it is labeled unavailable and the add-to-cart action is disabled.
- Traces: BR-12 · Phase 07 · AT-BR12-4

**US-07-05 · Must** — *As a customer, I want my language and display currency remembered, without changing what I pay.*
- **Given** I choose Khmer and KHR display, **when** I return later, **then** both persist, and at checkout the payable currency and amount are shown explicitly.
- Traces: BR-04 · Phase 07 · AT-BR04-1, AT-BR04-2

**US-07-06 · Should** — *As the owner, I want "best sellers" based only on real sales, so that the storefront is honest.*
- **Given** fewer recorded sales than the D-32 threshold, **when** the home page loads, **then** a curated "Featured" section is shown instead of "Best sellers".
- Traces: BR-12 · Phase 07 · AT-BR12-3

### E08 Cart, checkout and online orders

**US-08-01 · Must** — *As the owner, I want the cart not to hold stock, so that browsing customers don't block sales.*
- **Given** a customer adds the last unit to their cart, **when** another customer checks out that unit, **then** the second checkout succeeds and the first cart shows it unavailable.
- Traces: BR-09, BR-13 · Phase 08 · AT-BR09-1

**US-08-02 · Must** — *As a customer, I want to be told when the price changed, so that I'm never charged unexpectedly.*
- **Given** a price changed after I added an item, **when** I submit checkout, **then** I see PRICE_CHANGED with new totals and must reconfirm before an order is created.
- Traces: BR-13 · Phase 08 · AT-BR13-3

**US-08-03 · Must** — *As the owner, I want checkout to reserve all items or none, so that partial orders don't happen.*
- **Given** a two-item cart where one item is short, **when** checkout is submitted, **then** nothing is reserved, no order is created and the short item is named.
- Traces: BR-09 · Phase 08 · AT-BR09-3

**US-08-04 · Must** — *As a customer, I want a double-submitted checkout to create one order, so that I'm not charged twice.*
- **Given** I submit checkout twice with the same key, **when** both requests complete, **then** one order exists and both responses return it.
- Traces: BR-14, BR-15 · Phase 08 · AT-BR15-1

**US-08-05 · Must** — *As a customer, I want my order record to keep the price I paid, so that later price changes don't alter it.*
- **Given** a placed order, **when** the admin changes the variant's price, name or cost, **then** the order still shows the original snapshot.
- Traces: BR-15 · Phase 08 · AT-BR15-2

**US-08-06 · Must** — *As a customer, I want to cancel before processing, so that I can change my mind.*
- **Given** an unpaid Pending order, **when** I cancel, **then** its reservation is released once and the status history records it.
- Traces: BR-15, BR-20 · Phase 08 · AT-BR20-1

### E09 Payments, mock gateway and KHQR

**US-09-01 · Must** — *As the owner, I want orders marked paid only after server-side verification, so that no one gets goods without paying.*
- **Given** a KHQR order, **when** the client claims success but no verified provider event exists, **then** the order stays unpaid.
- **Given** a verified callback with matching reference, amount, currency and merchant, **when** it is processed, **then** the order becomes paid exactly once.
- Traces: BR-23 · Phase 09 · AT-BR23-1, AT-BR23-5

**US-09-02 · Must** — *As a manager, I want mismatched payments in an exception queue, so that I can resolve them.*
- **Given** a callback whose amount differs from the attempt, **when** it is processed, **then** the order is not paid and an exception appears with the evidence.
- Traces: BR-23, BR-24 · Phase 09 · AT-BR23-3

**US-09-03 · Must** — *As the owner, I want uncertain payments held, not released, so that a paying customer doesn't lose stock.*
- **Given** a payment status timeout, **when** the reservation reaches expiry, **then** stock stays reserved and the attempt is pending review.
- Traces: BR-09, BR-24 · Phase 09 · AT-BR09-4, AT-BR24-2

**US-09-04 · Must** — *As a manager, I want late payments flagged, so that we either fulfill or refund deliberately.*
- **Given** a reservation released after a final unpaid status, **when** a verified success arrives later, **then** a late-payment exception is created and the order is not silently confirmed.
- Traces: BR-24 · Phase 09 · AT-BR24-3

**US-09-05 · Must** — *As the owner, I want the mock gateway impossible in production, so that fake payments can't happen.*
- **Given** production settings, **when** the application starts with the mock flag set, **then** startup fails or the mock routes are absent.
- Traces: BR-22, BR-26 · Phase 09 · AT-BR22-2, AT-BR26-4

**US-09-06 · Must** — *As the owner, I want the real provider integrated only against its official contract, so that payments are verified correctly.*
- **Given** sandbox credentials, **when** documented happy, failure, expiry, duplicate and mismatch cases run, **then** results are recorded; **given** no credentials, **then** sandbox tests are marked NOT RUN and live payment stays disabled.
- Traces: BR-22–26 · Phase 10 · AT-BR23-2, AT-BR23-4

### E10 POS and cash register

**US-10-01 · Must** — *As a cashier, I want a cash sale to complete in one step, so that every record is consistent.*
- **Given** an open shift and an available phone, **when** I scan it, take enough cash and complete, **then** the order, payment, stock movement, unit status, receipt and shift cash entry are all recorded once.
- Traces: BR-17, BR-18 · Phase 11 · AT-BR17-1

**US-10-02 · Must** — *As a cashier, I want insufficient cash rejected, so that I don't complete underpaid sales.*
- **Given** a USD 300 total, **when** I enter USD 250 received, **then** completion is refused and nothing is recorded.
- Traces: BR-18 · Phase 11 · AT-BR18-1

**US-10-03 · Must** — *As a cashier, I want reserved units blocked, so that I don't sell an online customer's phone.*
- **Given** a unit reserved for an online order, **when** I scan it into a sale, **then** the POS shows it as reserved and won't add it.
- Traces: BR-17 · Phase 11 · AT-BR17-2

**US-10-04 · Must** — *As a manager, I want shift close to show discrepancies, so that cash differences are reviewed.*
- **Given** expected cash of USD 520, **when** the cashier counts USD 515, **then** a USD 5 discrepancy is recorded and routed for review.
- Traces: BR-18 · Phase 11 · AT-BR18-3

**US-10-05 · Must** — *As a cashier, I want to reprint a receipt safely, so that a printer jam doesn't cause a second sale.*
- **Given** a completed sale, **when** I reprint, **then** the same receipt is produced and no order, payment or stock record changes.
- Traces: BR-19 · Phase 11 · AT-BR19-2

**US-10-06 · Must** — *As the owner, I want the POS to stop selling when offline, so that unverified sales never happen.*
- **Given** the POS loses connection, **when** the cashier tries to complete a sale, **then** an explicit offline message appears and no sale is queued.
- Traces: NFR-06, BR-17 · Phase 11 · AT-NFR06-2

### E11 Fulfillment, COD, pickup and notifications

**US-11-01 · Must** — *As a cashier, I want to hand over online pickups under the original order, so that the sale isn't duplicated.*
- **Given** a Ready-for-pickup order and its reference, **when** I collect the balance and confirm handover, **then** the original ONLINE order completes, stock decreases once and no POS order is created.
- Traces: BR-01, BR-14, BR-19 · Phase 12 · AT-BR01-2, AT-BR19-3

**US-11-02 · Must** — *As the owner, I want COD orders unpaid until collection is documented, so that revenue isn't overstated.*
- **Given** a delivered COD order, **when** no collection record exists, **then** payment shows unpaid; **when** the collection is recorded with evidence, **then** it shows paid and courier remittance remains a separate item.
- Traces: BR-25 · Phase 12 · AT-BR25-2, AT-BR25-3

**US-11-03 · Must** — *As a stock keeper, I want dispatch to deduct stock once, so that inventory stays correct.*
- **Given** 9 on-hand and 2 reserved, **when** one reserved order is dispatched (and the request is retried), **then** stock is 8 on-hand and 1 reserved.
- Traces: BR-08, BR-14 · Phase 12 · AT-BR08-2, AT-BR10-3

**US-11-04 · Must** — *As a manager, I want failed deliveries inspected before restock, so that damaged returns aren't sold.*
- **Given** a refused COD parcel, **when** it returns to the store, **then** it enters inspection and is not added to sellable stock automatically.
- Traces: BR-14, BR-20 · Phase 12 · AT-BR20-5

**US-11-05 · Should** — *As staff, I want Telegram/email order alerts that never block sales, so that I'm informed without risk.*
- **Given** the notification channel is down, **when** an order is placed, **then** checkout succeeds and the notification retries without duplicates or sensitive identifiers.
- Traces: BR-16 · Phase 12 · AT-BR16-1, AT-BR16-2, AT-BR16-3

### E12 Returns, refunds and warranty

**US-12-01 · Must** — *As a manager, I want returns matched to the sold device, so that we don't accept a different phone.*
- **Given** an order line for IMEI ending 1234, **when** a device with a different IMEI is presented, **then** the return is blocked.
- Traces: BR-20 · Phase 13 · AT-BR20-3

**US-12-02 · Must** — *As the owner, I want refunds capped at what was paid, so that we never over-refund.*
- **Given** USD 20 captured and USD 10 already refunded, **when** two USD 10 refunds are requested at once, **then** only one succeeds.
- Traces: BR-20, BR-26 · Phase 13 · AT-BR20-4

**US-12-03 · Must** — *As a stock keeper, I want only inspected sellable returns restocked, so that stock stays trustworthy.*
- **Given** a returned unit, **when** inspection marks it sellable, **then** on-hand increases once with a compensating movement; **when** marked damaged, **then** it stays non-sellable. A refund alone never restocks.
- Traces: BR-10, BR-20 · Phase 13 · AT-BR20-5

**US-12-04 · Must** — *As a cashier, I want to look up warranty by IMEI, so that I can answer customers quickly.*
- **Given** a sold device, **when** I search by IMEI, serial or order, **then** I see its warranty terms snapshot and dates; the customer sees the same in their account.
- Traces: BR-21 · Phase 13 · AT-BR21-1, AT-BR21-2

### E13 Administration, reporting and reconciliation

**US-13-01 · Must** — *As the owner, I want reports that match a known dataset, so that I can trust the numbers.*
- **Given** the deterministic fixture dataset, **when** I run the daily report, **then** gross sales, discounts, returns, net sales, COGS and gross profit match the documented totals by channel and currency.
- Traces: BR-28 · Phase 14 · AT-BR28-1, AT-BR28-3

**US-13-02 · Must** — *As the owner, I want USD and KHR never summed without approval, so that totals aren't misleading.*
- **Given** sales in USD and KHR and no approved conversion, **when** I view totals, **then** each currency is shown separately.
- Traces: BR-28, BR-04 · Phase 14 · AT-BR28-5

**US-13-03 · Must** — *As the owner, I want cost and profit hidden from unauthorized roles, so that margins stay confidential.*
- **Given** a cashier, **when** they request any report, **then** no cost, COGS or profit field is returned.
- Traces: BR-02, BR-28 · Phase 14 · AT-BR28-4

**US-13-04 · Must** — *As a manager, I want daily reconciliation to list every mismatch, so that I can resolve them.*
- **Given** a provider statement with one missing, one duplicate and one mismatched entry, **when** I reconcile, **then** exactly those three appear as exceptions and none is auto-marked paid.
- Traces: BR-25 · Phase 14 · AT-BR25-1, AT-BR25-4

**US-13-05 · Must** — *As the owner, I want exports audited and safe, so that data doesn't leak or execute in spreadsheets.*
- **Given** a CSV export, **when** a cell begins with `=`, `+`, `-` or `@`, **then** it is neutralized, and the export records actor, time and filters.
- Traces: BR-27 · Phase 14 · AT-BR27-2

**US-13-06 · Must** — *As the owner, I want policy settings versioned, so that past orders keep the terms they were sold under.*
- **Given** a delivery fee or warranty term change, **when** I view an older order, **then** it shows its original fee and terms.
- Traces: BR-15, BR-27 · Phase 14 · AT-BR15-2, AT-BR21-3

### E14 Integration, quality and release

**US-14-01 · Must** — *As a keyboard or screen-reader user, I want core flows accessible, so that I can shop independently.*
- **Given** discovery, cart and checkout, **when** audited with automated tools and a manual keyboard/screen-reader script, **then** no blocking issue remains.
- Traces: NFR-02 · Phase 15 · AT-NFR02-1

**US-14-02 · Should** — *As the owner, I want performance measured honestly, so that I know real user experience.*
- **Given** the agreed pages and profile, **when** Lighthouse runs, **then** results and settings are recorded, and field INP is not claimed from lab data.
- Traces: NFR-03 · Phase 15 · AT-NFR03-1

**US-14-03 · Must** — *As the owner, I want abuse tested before launch, so that the system resists attacks.*
- **Given** the security test plan, **when** CSRF, IDOR, escalation, injection, upload and payment-spoof tests run, **then** no critical or high finding remains open.
- Traces: NFR-05 · Phase 16 · AT-NFR05-1, AT-NFR05-2

**US-14-04 · Must** — *As the owner, I want backups proven restorable, so that I can recover from failure.*
- **Given** a backup, **when** restored into an isolated environment, **then** record counts and a reconciliation check match.
- Traces: NFR-05, NFR-06 · Phase 16, 17 · AT-NFR05-3

**US-14-05 · Must** — *As the owner, I want staging deploys with rollback, so that releases are safe.*
- **Given** staging, **when** a release is deployed and rolled back, **then** health checks pass both ways and data is intact.
- Traces: NFR-06 · Phase 17 · AT-NFR06-1

**US-14-06 · Must** — *As the owner, I want UAT sign-off recorded from real people, so that launch approval is genuine.*
- **Given** the UAT scripts in section 7, **when** staff execute them, **then** expected vs actual, reviewer, date and severity are recorded, and sign-off stays pending until the owner signs.
- Traces: all V1 · Phase 16

### E15 V2 expansion (not approved)

**US-15-01 · Could** — *As a customer, I want phone recommendations from real stock, so that suggestions are trustworthy.*
- **Given** my budget and preferences, **when** I use the finder, **then** every result is a published, available SKU with stated reasons.
- Traces: BR-13 (V2), BR-29 · Phase 18 · AT-BR29-1, AT-BR29-2

**US-15-02 · Could** — *As the owner, I want V2 features off until approved, so that nothing unvetted goes live.*
- **Given** a V2 submodule, **when** it is deployed, **then** it is disabled by default and enabled only by an explicit, audited flag change.
- Traces: BR-29, BR-30 · Phases 18–23 · AT-BR29-4, AT-BR30-1

## 3 Dependencies

### Phase dependencies

```
00 → 01 → 02 → 03 → 04 → 05 → 06 → 07 → 08 → 09 → 10
                                   └──────────────┴──→ 11 (needs 06, 08–10; mock payments are enough)
11 → 12 → 13 → 14 → 15 → 16 → 17 (V1 release gate)
17 + V2 approval → 18 / 19 / 20 / 21 / 22 → 23 (per expansion)
```

### External dependencies

| Dependency | Needed for | Decision | Current state |
| --- | --- | --- | --- |
| Owner sign-off on policies | Live launch | All D-nn | Not started |
| Accountant input on tax, invoices, COGS, recognition, retention | Phase 14 definitions, Phase 17 launch | D-11, D-13, D-15–D-19, D-39 | Not engaged |
| Payment provider merchant account and sandbox credentials | Phase 10 sandbox gate, Phase 17 live | D-34–D-37 | Not available |
| Legal review of policies and privacy | Phase 17 launch | D-04, D-27, D-29, D-39 | Not engaged |
| Licensed or owner-supplied product photos | Phase 15 production assets | D-03 | Not supplied |
| Hosting and domain | Phase 17 | D-02 | Not chosen |
| Courier arrangement and COD remittance terms | Phase 12 operations | D-23, D-24 | Not defined |

## 4 Risk register

| ID | Risk | Likelihood | Impact | Mitigation | Owner |
| --- | --- | --- | --- | --- | --- |
| R-01 | Overselling under concurrent online/POS demand | Medium | High | Row-locked reservations, DB constraints, MySQL concurrency tests with independent connections (AT-BR09-2) | Tech lead |
| R-02 | Order marked paid without real payment | Low | Critical | Server-side verification only, mock disabled in production, exception queue, reconciliation | Tech lead, owner |
| R-03 | Provider access delayed or contract differs from assumptions | High | High | Provider-neutral adapter, mock first, sandbox gate separate from code gate, live disabled | Owner |
| R-04 | Tax or receipt format non-compliant | Medium | High | D-15/D-16 Blocked until accountant input; no "tax invoice" labeling | Owner, accountant |
| R-05 | Currency confusion (display vs payment, mixed tender) | Medium | High | Single currency per order, labeled estimates, separate reporting, D-14 decision | Owner |
| R-06 | Leak of IMEI, cost or customer data | Medium | High | Public DTOs, masking, object-level permissions, redaction tests, security review | Tech lead |
| R-07 | Existing development build diverges from the agreed architecture and phase gates | Certain | Medium | D-46 gap analysis in Phase 01; nothing deleted without approval; claims re-verified by phase gates | Tech lead, owner |
| R-08 | Late payments after reservation release become routine | Medium | Medium | Hold ≥ provider QR lifetime (Q-08, D-21); verify before release; exception workflow | Tech lead |
| R-09 | Store loses internet; POS cannot sell | Medium | Medium | Explicit offline state that blocks sales (NFR-06). Owner decides whether the store pauses sales during outages or follows a documented paper procedure; any later entry of such a sale is an approved, audited exception, never an automatic sync | Owner |
| R-10 | Scope creep from V2 features | Medium | Medium | V2 gated by D-44; feature flags off by default | Owner |
| R-11 | Unlicensed or non-representative imagery in production | Medium | Medium | Asset register; placeholders labeled; real used-device photos required | Owner |
| R-12 | Staff adoption and process errors at launch | Medium | Medium | Training guides (Phase 17), UAT with real staff, simple POS flows | Owner, manager |
| R-13 | Data loss without tested restore | Low | Critical | Daily encrypted backups, restore drill before launch (D-42) | Operator |
| R-14 | Used-device inspection data incomplete or inaccurate | Medium | Medium | "Unknown" never defaulted; inspection required before listing; photos per unit | Stock keeper |
| R-15 | Khmer typography or font loading degrades performance | Medium | Low | Subset/self-host fonts, measure LCP per D-41 | Tech lead |

## 5 Launch gates (V1)

From BRD section 09 and the prompt pack. Each gate is independent: passing code tests does not pass a business or provider gate.

| Gate | Evidence required | Phase | Decisions |
| --- | --- | --- | --- |
| Business approval | Approved scope, roles, product/pricing rules, returns, warranty, tax, privacy, delivery and currency policies | 00 → 17 | All D-nn |
| Core integrity | MySQL tests for concurrent online/POS checkout, reservation expiry, unit allocation, idempotent receiving, fulfillment, returns and refunds | 06, 08, 11–13, 16 | — |
| Payment | Mock and sandbox results, verified callback/status behavior, reconciliation and exception recovery; approved production merchant account before real money | 09, 10, 14, 17 | D-34–D-37 |
| UX / accessibility | Responsive screenshots and test matrix, keyboard and reduced-motion tests, both languages and themes, no broken or placeholder core flows | 15 | D-01, D-03, D-41 |
| Security / operations | Permission abuse tests, secret scan, dependency review, backup restore, migration/rollback drill, monitoring, staff training | 16, 17 | D-39, D-42 |
| UAT | Owner and staff sign-off on online, POS, stock receipt, pickup, COD, refund and reporting scenarios | 16 | D-43 |

## 6 Success metrics

Targets are proposed. Baselines are set in UAT and the first weeks after launch.

| Metric | Proposed target | How measured | BRD |
| --- | --- | --- | --- |
| Negative sellable stock or duplicate unit allocation | 0 in concurrency tests and in production | Concurrency test suite; daily stock reconciliation alert | BR-08, BR-09 |
| Orders marked paid without verified receipt | 0 | Reconciliation; payment audit | BR-23, BR-24 |
| Duplicate side effects from retried requests or callbacks | 0 | Idempotency tests; exception queue review | BR-10, BR-23 |
| Daily reconciliation exceptions resolved | 100% within 1 business day | Reconciliation report | BR-25 |
| Stock count accuracy | ≥ 99% of SKUs matching at count, all discrepancies explained | Count reconciliation | BR-11 |
| POS cash sale time (scan to receipt, one phone) | Median ≤ 60 s in UAT | Timed UAT runs | BR-17 |
| Checkout completion without staff help | All UAT customer scripts complete unaided in both languages | UAT | BR-12–14 |
| LCP / INP / CLS | ≤ 2.5 s / ≤ 200 ms / ≤ 0.1 at p75 where field data exists | Field data after launch; lab proxy before | NFR-03 |
| Lighthouse mobile performance | ≥ 90 on agreed pages/profile | Recorded Lighthouse runs | NFR-03 |
| Accessibility | No open blocking WCAG 2.2 AA issues on core flows | Automated + manual audit | NFR-02 |
| Restore drill | Successful restore within proposed RTO 4 h | Drill record | NFR-05, NFR-06 |

## 7 UAT actors and scenarios

| Actor | Played by | Accounts |
| --- | --- | --- |
| Owner | The business owner | Owner role (synthetic environment) |
| Manager | Store manager | Manager role |
| Cashier | At least one real cashier | Cashier role |
| Stock keeper | At least one real stock keeper | Stock keeper role |
| Customer | Staff or testers using synthetic customer accounts | Customer role |
| Accountant | External accountant (review only) | Read-only report access or exported reports |
| Payment provider | Provider sandbox (when available) | Sandbox merchant |

| Scenario | Description | Actors | BRD |
| --- | --- | --- | --- |
| UAT-01 | Receive new phones (partial PO, IMEIs, one defective) and used phones (inspection, photos) | Stock keeper, manager | BR-07, BR-11 |
| UAT-02 | Verify the same stock figures on storefront, POS and admin after receipt | Manager, cashier | BR-01, BR-08 |
| UAT-03 | Customer buys online with mock/sandbox KHQR; status shows paid only after verification | Customer | BR-14, BR-23 |
| UAT-04 | Cash POS sale with change, receipt print and reprint | Cashier | BR-17–19 |
| UAT-05 | POS KHQR sale including an abandoned QR | Cashier | BR-17, BR-23 |
| UAT-06 | COD delivery: dispatch, delivery, collection, remittance | Manager | BR-14, BR-25 |
| UAT-07 | Online order picked up and paid at store under the original order | Customer, cashier | BR-01, BR-19 |
| UAT-08 | Last-unit contention between a customer and a cashier | Customer, cashier | BR-09 |
| UAT-09 | Cancellation of unpaid and paid orders; return with inspection; partial refund | Customer, cashier, stock keeper, manager | BR-20 |
| UAT-10 | Shift close with a deliberate discrepancy and manager review | Cashier, manager | BR-18 |
| UAT-11 | Daily reconciliation with a mismatched statement entry | Manager, owner | BR-25 |
| UAT-12 | Day report reviewed against expected totals; cashier cannot see profit | Owner, accountant, cashier | BR-28, BR-02 |

## 8 V2 scope (not approved)

Recorded so it is not built by accident. Each item needs D-44 approval, its own phase and the Phase 23 gate.

| Item | BRD | Phase |
| --- | --- | --- |
| Smart phone finder, AI-assisted recommendation | BR-13 (V2), BR-29 | 18 |
| Repair workflow, AI diagnostics, warranty claims portal | BR-21 (V2), BR-29 | 19 |
| Trade-in, verified reviews, loyalty, advanced promotions, alerts, live chat | BR-30 | 20 |
| Split tender, cards, installments, additional gateways | BR-18 (V2), BR-22 (V2), BR-30 | 21 |
| Multi-branch inventory, transfers, offline POS | BR-01, BR-08–11 (V2 extension) | 22 |
