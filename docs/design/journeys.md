# SMCS user journeys, UX risks and information architecture

**Phase:** 02 — Brand, UX research, wireframes and motion
**Status:** Proposed. Based on the business workflows in [workflows.md](../business/workflows.md), the roles in [role-matrix.md](../business/role-matrix.md) and the Phase 01 API. **No user research with real customers or staff has been done yet**; personas below are assumptions to validate in Phase 16 UAT (and earlier with the owner and one cashier if possible).

Screen IDs (SF-, ST-, POS-, AD-) refer to [screen-map.md](screen-map.md). API operations are `operationId`s in [openapi.yaml](../api/openapi.yaml).

## 1 Personas (assumptions)

| Persona | Context | Needs | Design response |
| --- | --- | --- | --- |
| **Dara**, first phone upgrade | Phone in hand, mobile data, prefers Khmer, compares prices across shops on Facebook | Trust the price and stock; understand used-phone condition; pay with KHQR from the same phone | Khmer first-class; honest stock labels; grade and battery explained; same-device KHQR guidance (§4 R-04) |
| **Sophea**, returning buyer | Buys accessories, often picks up in store | Fast reorder, pickup code, receipt | Order history, compatible accessories on product pages, pickup code on order page |
| **Vannak**, used-phone shopper | Budget-conscious, wary of hidden defects | Real photos, grade meaning, warranty | Per-unit photos, grade legend, "Unknown" shown as unknown, warranty term on the page |
| **Cashier** | Busy counter, scanner and touchscreen, interruptions | Speed, no mistakes with IMEIs, clear cash totals | Scanner-first POS, large targets, change calculation, reserved-unit warnings |
| **Stock keeper** | Receives boxes, scans IMEIs | Bulk scanning, duplicate detection | Receiving screen with continuous scan and inline duplicate errors |
| **Manager** | Approves discounts, refunds, adjustments; checks the day | Queues and exceptions at a glance | Dashboard queues, approval dialogs, shift review |
| **Owner** | Settings, money, reports | Trust in numbers, audit | Reports by currency, audit log, exports with audit |

## 2 Customer journeys

### J-C1 Discover → buy with KHQR → track (delivery)

| # | Screen | Customer does | System / API | Risk and mitigation |
| --- | --- | --- | --- | --- |
| 1 | SF-01 Home | Lands from a social link; scans hero and featured | `listBanners`, `listProducts` (featured), `listBrands` | Slow LCP on mobile data → hero image budget and no LCP fade-in ([motion-spec.md](motion-spec.md) §3.1) |
| 2 | SF-02 Shop | Filters by brand, price, storage; opens a phone | `listProducts`, `getCatalogFacets`; filters in URL | Too many filters on 320 px → bottom filter sheet with result count |
| 3 | SF-05 Product | Picks storage and color; reads price, stock, warranty | `getProduct`, `getAvailability` | Variant out of stock → option stays visible, disabled with reason (AT-BR12-4) |
| 4 | SF-05 → SF-08 | Adds to cart; sees cart badge update | `setCartItem` (signed in) or local cart (guest) | Feedback must not block the next action → fly-to-cart is decorative, live region announces |
| 5 | SF-08 Cart | Reviews; taps Checkout | `getCart` with line warnings | Price changed since added → warning on the line |
| 6 | SF-09 Sign in | Signs in or registers (guest checkout off, D-20) | `login`, `mergeCart` | Losing the cart at sign-in → `mergeCart` and return to checkout via `next` |
| 7 | SF-13 Checkout | Chooses delivery, address, KHQR; reviews server totals | `listAddresses`, `quoteCheckout`, `placeOrder` | Totals changed → reconfirm step (AT-BR13-3); last unit gone → line marked, back to review |
| 8 | SF-14 Payment | Sees QR, amount, expiry; pays in banking app | `createPaymentAttempt`, `getPaymentAttempt` polling | Same-device payment and app switching → R-04; uncertain result → "Checking with the bank" state, never a false "paid" |
| 9 | SF-15 Order | Sees "Paid — preparing your order", then shipped and delivered | `getMyOrder` timeline | Status jargon → customer labels from state-machines §1.3 |

### J-C2 Evaluate a used phone

| # | Screen | Customer does | System / API | Risk and mitigation |
| --- | --- | --- | --- | --- |
| 1 | SF-02 Shop | Filters Condition = Used | `listProducts?condition=USED` | Used and new mixed confusingly → condition badge on every card |
| 2 | SF-05 Product (UNIT listing) | Views this unit's own photos, grade, battery health, repair history | `getProduct` (`used_details`) | Grade letters meaningless → grade legend inline; battery "Unknown" stated plainly |
| 3 | SF-05 | Reads warranty term and return rules | warranty in variant; link to SF-24 | Demo warranty terms (`is_demo`) labeled until D-29 |
| 4 | SF-06 Compare | Compares with a new model | `compareProducts` | Unknown specs shown as "Unknown" (AT-BR13-4) |
| 5 | SF-08 → J-C1 step 6 | Buys | — | Unit sold to someone else meanwhile → "This phone was just sold" with similar units |

### J-C3 Compare two or three phones

SF-02 or SF-05 "Add to compare" (max 3, persistent tray) → SF-06 Compare (`compareProducts`) → toggle "Show differences only" → open SF-05 for the chosen one. Risk: compare tray covering content on mobile → tray collapses to a count pill above the bottom nav.

### J-C4 Store pickup, pay at the store

| # | Screen | Customer / staff | System / API | Risk and mitigation |
| --- | --- | --- | --- | --- |
| 1 | SF-13 Checkout | Chooses Pickup + Pay at store | `quoteCheckout`, `placeOrder` | Customer unsure where/when → SF-25 pickup info linked; hold time shown (D-22, 48 h proposed) |
| 2 | SF-15 Order | Sees "Ready for pickup" and pickup code | `getMyOrder` (`pickup_code`) | Code shared with others → code plus phone last 4 at the counter |
| 3 | POS-08 (staff) | Cashier enters pickup code | `lookupPickup` | Wrong code → generic "not found", rate-limited |
| 4 | POS-10 | Scans the allocated device, collects cash, hands over | `posHandover` with `cash` | Selling it again as a new sale → POS blocks (BR-01); identifier mismatch → blocked |
| 5 | POS-07 / SF-15 | Receipt printed; order shows "Picked up" | `getPosReceipt`, `getMyOrder` | — |

### J-C5 Cash on delivery

SF-13 chooses COD where the zone allows (`cod_available`) → SF-15 shows "Pay the courier on delivery" → staff dispatch (AD-20) → courier collects → AD-20 `recordCodCollection` → order shows "Delivered — paid". Risk: customer thinks COD means "already paid" → order page says "Unpaid until the courier collects $X".

### J-C6 Support, policies and returns

SF-23 Support (contact, hours, map link) → SF-24 policies (draft banner until approved, D-04) → from SF-15 "Request a return" → SF-19 (`createReturnRequest`, reason, lines) → SF-20 tracks status → refund appears on SF-15 timeline. Risks: return window closed → clear message with policy link (`POLICY_WINDOW_CLOSED`); customer expects automatic refund → copy explains inspection first (BR-20).

### J-C7 Account and recovery

SF-10 register → SF-17 profile, language and theme saved to the account (`updateMe`, AT-BR04-1) → SF-18 addresses → SF-11 forgot password always shows the same confirmation (AT-BR05-2) → SF-12 reset → SF-09.

## 3 Staff and admin journeys

### J-S1 Cashier: sign-in → sale → receipt → shift close

| # | Screen | Cashier does | System / API | Risk and mitigation |
| --- | --- | --- | --- | --- |
| 1 | ST-01 Staff sign-in | Signs in | `login`, `getMe` | Customer account used → "This sign-in is for staff" |
| 2 | POS-01 Register | Chooses register, counts opening float | `listRegisters`, `getCurrentShift`, `openShift` | Shift already open on another device → conflict message naming who |
| 3 | POS-02 Sell | Scans barcode of an accessory; searches a phone model | `posLookup` | Scanner input lands in the wrong field → scanner field keeps focus |
| 4 | POS-03 Unit scan | Scans the IMEI of the phone in hand | `posLookup` (identifier) | Unit reserved online → blocked with order number (AT-BR17-2) |
| 5 | POS-02 | Applies a discount over the limit | `quotePosSale` → `APPROVAL_REQUIRED` → POS-11 | Approver re-auth (token issuance is open gap GAP-01) |
| 6 | POS-04 Cash | Enters tendered amount; sees change | `quotePosSale`, `completePosCashSale` | Double tap → one sale (Idempotency-Key, AT-BR17-3); insufficient tender disabled |
| 7 | POS-07 Receipt | Prints; printer fails → Reprint | `getPosReceipt`, `recordReceiptReprint` | Reprint changes no sale (AT-BR19-2) |
| 8 | POS-09 Shift | Records paid-out; counts drawer; closes | `getShiftSummary`, `recordCashMovement`, `closeShift` | Discrepancy → recorded with note, manager reviews (AD-30) |

### J-S2 POS KHQR sale

POS-02 → "KHQR" → `reservePosSale` (stock reserved first) → POS-05 shows QR to customer → `getPaymentAttempt` polling → paid → scan device → `posHandover` → POS-07. Expired → stock released, cashier offered "New QR" or "Cancel sale" (`posCancelOrder`). Pending verification → POS-06 list so the counter is not blocked.

### J-A1 Receive stock → sellable

AD-17 create PO (`createPurchaseOrder`) → `approvePurchaseOrder` → AD-18 receive: scan IMEIs continuously; each row validates format and Luhn; duplicates (`IDENTIFIER_CONFLICT`) flagged inline; choose Accepted / Inspection / Quarantine (reason) → `postGoodsReceipt` → AD-11 inspect used units (`recordInspection`, `setUnitMedia`) → AD-09 balances show available.

### J-A2 Process an online order

AD-01 queue "To process" → AD-19 filtered list → AD-20 order: allocate units (`setAllocations`), pack, ready for pickup or dispatch with scanned identifiers and courier (`applyFulfillmentAction`) → delivered → COD collection if needed. Buttons come from `allowed_actions`; invalid states never show buttons that would fail.

### J-A3 Daily reconciliation

AD-30 review closed shifts (`reviewShift`) → AD-26 open payment exceptions (`resolvePaymentException`) → AD-28 COD remittances (`receiveCodRemittance`) → AD-29 provider statement batch (`createReconciliationBatch`, blocked for live use until D-36) → AD-33 reports.

### J-A4 Returns and refunds

AD-23 queue → AD-24 receive with identifier scan (`receiveReturn`) → inspect each line (`recordReturnLineInspection`) → approve/reject → AD-27 refund request → approval by a different user → execute (cash from a shift, or manual bank with evidence while provider refunds are unverified, D-37).

### J-A5 Reports and export

AD-01 → AD-33 sales report by date and payment method (per currency, no converted totals, D-11) → export dialog states filters and personal-data inclusion → `createExport` (audited).

## 4 UX risks

| ID | Risk | Where | Mitigation in this design | Verify in |
| --- | --- | --- | --- | --- |
| R-01 | Khmer text overflows or clips | All | Line heights 1.4–1.75×, no fixed text heights, ZWSP word breaks, 320 px tests in Khmer | Phase 07, 15 screenshots |
| R-02 | Customers distrust stock and price | SF-02, SF-05 | Labels from API only; no invented urgency; KHR marked as estimate | UAT |
| R-03 | Payment uncertainty after switching to the bank app | SF-14 | Status page survives reload and app switch; server states only; "Checking with the bank" | Phase 09, 10 |
| R-04 | Paying a QR on the same phone that shows it | SF-14 | Save-QR and amount copy; provider deep link only if documented (D-35) | Phase 10 with provider |
| R-05 | Hold expires while paying | SF-14, POS-05 | Expiry time visible from the start; 2-minute warning; "Try again" creates a new attempt if stock remains | Phase 09 |
| R-06 | Used-phone condition misunderstood | SF-05 | Grade legend, per-unit photos, "Unknown" stated | UAT |
| R-07 | Wrong device handed over | POS-03, POS-10, AD-20 | Mandatory identifier scan at sale, dispatch and handover; masked display | Phase 11, 12 |
| R-08 | Double sale or double refund from repeated taps | POS-04, AD-27 | Disabled while submitting + idempotency keys | Phase 11, 13 |
| R-09 | Scanner input typed into the wrong field | POS-02, AD-18 | Dedicated scanner field that regains focus; scan results announced | Phase 11 |
| R-10 | Admin tables unusable on tablets | AD-* | Collapse/scroll pattern (design-system §8.6) | Phase 14 |
| R-11 | Draft policies read as binding | SF-24 | Draft banner until `is_policy_approved` | Phase 17 |
| R-12 | Guest loses cart on another device | SF-08 | Explained in cart: "Sign in to keep your cart on all devices" (D-20) | Phase 08 |
| R-13 | Color-only status | All | Text + icon on every status | Phase 15 a11y audit |
| R-14 | Motion causes discomfort or slows input | Storefront | Reduced-motion support, no motion in checkout, decorative motion never blocks | Phase 15 |
| R-15 | Staff see more personal data than needed | POS, AD-21/22 | Minimal fields for cashiers (AT-BR05-4); PII views audited | Phase 04, 14 |
| R-16 | Offline at the counter | POS | Blocking offline banner; no fake offline sales (V1) | Phase 11 |

## 5 Information architecture

### 5.1 Storefront

```text
/                         Home (SF-01)
├── /shop                 Shop with search and filters (SF-02)
│   ├── /brands/:slug     Brand (SF-03)
│   └── /categories/:slug Category (SF-04)
├── /products/:slug       Product detail (SF-05)
├── /compare              Comparison (SF-06)
├── /cart                 Cart (SF-08)
├── /checkout             Checkout (SF-13)  ── focused flow, no global nav
├── /orders/:ref/pay      KHQR payment (SF-14) ── focused flow
├── /sign-in · /register · /forgot-password · /reset-password   (SF-09…SF-12)
├── /account              Profile and preferences (SF-17)
│   ├── /account/orders(/:ref)          Orders, order detail (SF-16, SF-15)
│   ├── /account/orders/:ref/return     Return request (SF-19)
│   ├── /account/returns · /warranties · /notifications · /wishlist · /addresses · /security
├── /support · /pickup    Support, store pickup (SF-23, SF-25)
└── /policies/:slug       delivery · returns · privacy · warranty · terms (SF-24)
```

Navigation: top bar (logo, search, Shop menu with brands and categories, Compare, Wishlist, Cart, Account, language, theme); mobile bottom bar (Home, Shop, Compare, Cart, Account); footer (support, pickup, policies, language). Checkout and payment hide the bottom bar and show only "Back to cart" and "Help".

### 5.2 POS

```text
/staff/sign-in            Staff sign-in (ST-01)
/pos/register             Register and shift open (POS-01)
/pos/sell                 Sell: search/scan + cart (POS-02) ── dialogs: unit scan (POS-03), cash (POS-04), discount approval (POS-11)
/pos/orders/:ref/payment  KHQR at the counter (POS-05)
/pos/orders/:ref/receipt  Receipt (POS-07)
/pos/pending              Awaiting payment or handover (POS-06)
/pos/pickups(/:ref)       Pickup lookup and handover (POS-08, POS-10)
/pos/shift                Shift summary and close (POS-09)
```

Top bar: register and cashier, shift status, tabs Sell · Pending · Pickups · Shift, language, sign out.

### 5.3 Admin

Sidebar groups (items appear only with the permission in [screen-map.md](screen-map.md)):

| Group | Items |
| --- | --- |
| Overview | Dashboard |
| Sales | Orders, Customers, Returns, Shift review |
| Payments | Attempts, Exceptions, Refunds, COD remittances, Reconciliation |
| Inventory | Stock, Units, Movements, Adjustments, Counts, Warranty lookup |
| Purchasing | Purchase orders, Suppliers |
| Catalog | Products, Brands and categories, Specifications, Media, Warranty terms, Prices and rates |
| Content | Banners and pages |
| Reports | Sales, Stock, Payments |
| Settings | Store, Policies, Delivery zones, Staff and roles, Feature flags, Audit log |
