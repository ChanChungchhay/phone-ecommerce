# SMCS requirements analysis

**Phase:** 00 — Business analysis and scope freeze
**Source:** `SMCS_Business_Requirements.docx` v1.0, 13 December 2026, *Draft for approval*
**Prepared:** 13 December 2026
**Approval status:** Analysis of a draft. No requirement in this file is signed off by the owner.

This file restates every BRD requirement (BR-01 to BR-30, NFR-01 to NFR-06) in a testable form. It keeps the BRD's IDs and meaning. Where the BRD is ambiguous or internally inconsistent, the issue is flagged as `Q-nn` in [section 3](#3-flagged-contradictions-and-ambiguities) and linked to a decision `D-nn` in [decision-register.md](decision-register.md). The analysis does not resolve these issues on the owner's behalf.

Related files: [workflows.md](workflows.md), [role-matrix.md](role-matrix.md), [decision-register.md](decision-register.md), [backlog.md](backlog.md), [traceability.md](traceability.md).

## How to read this file

| Field | Meaning |
| --- | --- |
| Actor | Who performs or is affected by the behavior. "System" means a server-side process with no human actor. |
| Trigger | The event that starts the behavior. |
| Preconditions | What must be true before the behavior applies. |
| Expected behavior | What the system must do, restated from the BRD. |
| Failure cases | Invalid, concurrent or degraded conditions the system must handle explicitly. |
| Release | V1 (core commerce) or V2 (expansion, separately approved). |
| Priority | **Must**: V1 launch blocker. **Should**: expected in V1; a documented, owner-approved workaround could defer it. **Could**: optional or V2. |
| Acceptance test | Test IDs (`AT-<ID>-n`) mapped to phases and test levels in [traceability.md](traceability.md). |
| Decisions / flags | Open decisions and flagged ambiguities that affect the requirement. |
| Status | Business approval status. Every requirement is currently **Draft — pending owner sign-off**. Implementation status is tracked separately in [traceability.md](traceability.md). |

---

## 1 V1 scope

### 1.1 In scope for V1

From the BRD release table: customer storefront, authentication, RBAC, products and variants, serialized phones, quantity-tracked accessories, purchasing, shared stock, reservations, online orders, POS, cash/KHQR/COD/store-pickup payment, delivery, basic returns and refunds, receipts (see Q-06 on "invoices"), reports, Khmer/English UI, notifications, audit, operational security, phone comparison, accessory compatibility and basic warranty records.

### 1.2 Operating assumptions

| Assumption | Consequence |
| --- | --- |
| One physical stock location. | Every stock balance, unit and register belongs to that location. The data model carries a location reference for later expansion, but no V1 screen offers location choice or transfer. |
| The POS is internet-connected. | When the POS cannot reach the server, it shows an explicit offline state and blocks new sales. It never queues unverified sales (NFR-06). |
| One online storefront. | One catalog, one price list per currency, one set of delivery zones. |
| One shared inventory and one orders table. | ONLINE and POS orders differ only by `sales_channel`. Neither channel has a private stock pool. |
| Synthetic data until launch. | Seeds, fixtures and demo accounts never contain real customer data, real credentials or real merchant keys. |

### 1.3 Explicit V1 exclusions

| Excluded from V1 | Where it belongs |
| --- | --- |
| Offline POS, offline sale queueing | V2 Phase 22, only with a separate architecture approval |
| Multi-branch inventory, stock transfers, branch-level reporting | V2 Phase 22 |
| AI recommendations, smart phone finder | V2 Phase 18 (BR-13 V2 part, BR-29) |
| Repair workflow, AI diagnostics, warranty claims portal | V2 Phase 19 (BR-21 V2 part, BR-29) |
| Trade-in, verified reviews, loyalty, advanced promotions and coupons, price/restock alerts, live chat | V2 Phase 20 (BR-30) |
| Split tender, card payments, installments, additional payment gateways | V2 Phase 21 (BR-18, BR-22, BR-30) |
| Net profit and operating-expense accounting | Out of scope (BR-28 reports gross profit only) |
| Live payment processing | Disabled until provider and owner approval (BR-26) |

### 1.4 Supported catalog

| Category | Examples | Notes |
| --- | --- | --- |
| New smartphones | Proposed brands: Apple, Samsung, Honor, OPPO, Vivo, Tecno, Xiaomi | Brands are catalog data, not code (BR-03). |
| Second-hand smartphones | Same brands | Condition grade, battery health if known, inspection results, repair history (known/unknown), actual photos, device-specific warranty (BR-07). |
| Accessories | Chargers, cables, cases, screen protectors, earbuds | Explicit compatibility mapping to phone models (BR-06, BR-13). |
| Compatible add-ons | Items sold with phones | Treated as accessories unless they need identity tracking. |
| Repair services | — | V2 module only (BR-03). |

### 1.5 Stock tracking modes

The tracking mode is a product-level setting fixed before the first stock receipt. It is not inferred from the category.

| Mode | Applies to | Identity | Reservation | Unit allocation | Counted by |
| --- | --- | --- | --- | --- | --- |
| Serialized, variant pool | New phones | Internal unit ID, serial number, IMEI1, IMEI2 where applicable | Variant quantity at accepted checkout or POS reserve | A specific unit before handover (pack for delivery, at the counter for pickup and POS) | Unit status, reconciled against the variant balance |
| Serialized, unit listing | Used phones listed individually (see D-31) | As above, plus condition, battery health, inspection, photos | The specific listed unit at accepted checkout | Already fixed by the listing | Unit status |
| Quantity-tracked | Accessories without individual identity | SKU only | Variant quantity | None | Quantity balance |

Custody states that BR-08 requires the system to separate:

| State | Sellable? | Counts toward |
| --- | --- | --- |
| Sellable, available | Yes | Sellable on-hand, available |
| Sellable, reserved | No, held for an order | Sellable on-hand, reserved |
| Under inspection (receipt or return) | No | Physical custody only |
| Quarantined / defective | No | Physical custody only |
| Damaged | No | Physical custody only |
| Handed over / sold | No | Neither (left custody) |
| In transit to customer | No | Depends on D-25 (custody transfer point) |

**Invariant (BR-08):** available = sellable on-hand − reserved; reserved ≤ sellable on-hand; neither value is ever negative; for serialized items the count of units in each state equals the corresponding balance.

---

## 2 Requirements catalogue

### 2.1 Stakeholders, permissions and business model

#### BR-01 — Unified channels

| Field | Analysis |
| --- | --- |
| Actor | Customer, cashier, manager, owner; system |
| Trigger | Any sale, order, payment or stock read/write from any of the three surfaces |
| Preconditions | One backend and one authoritative MySQL database serve all surfaces |
| Expected behavior | Storefront, POS and administration use the same versioned API, orders table and inventory. Each order carries `sales_channel` ONLINE or POS. An online pickup order is completed under its original order and reference; staff cannot create a second sale for it. |
| Failure cases | POS attempts a new sale for items on an existing pickup order: blocked, staff directed to pickup flow. Missing or invalid channel: request rejected. A channel-specific stock copy would drift: not permitted by design. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR01-1** Orders from storefront and POS land in the same table with the correct channel and appear in one admin list. **AT-BR01-2** Completing an online pickup at POS keeps the original order number and ONLINE channel, creates no new order and deducts stock once. **AT-BR01-3** A POS stock change is visible to the storefront on the next availability fetch. |
| Decisions / flags | D-05; Q-13 |
| Status | Draft — pending owner sign-off |

#### BR-02 — Roles

| Field | Analysis |
| --- | --- |
| Actor | Owner, manager, cashier, stock keeper, customer; technician in V2 |
| Trigger | Any API request to a protected resource; any change to roles or permissions |
| Preconditions | Authenticated identity; role and permission assignments exist |
| Expected behavior | Role and object-level permissions are enforced server-side on every sensitive endpoint. The owner configures manager and staff permissions. Sensitive actions require explicit authorization. Every privileged change is audited with actor, action, target, time and before/after where applicable. Default role responsibilities follow the BRD role table (see [role-matrix.md](role-matrix.md)). |
| Failure cases | Frontend bypassed with a direct API call: 403 with no data leakage. Horizontal access to another customer's object: 404/403. Manager attempts to grant a permission they do not hold or the owner role: rejected. Removing the last owner: rejected. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR02-1** Each role's denied endpoints return 403 when called directly. **AT-BR02-2** A customer cannot read or modify another customer's order, address or warranty. **AT-BR02-3** Privilege escalation and last-owner removal are rejected and audited. **AT-BR02-4** Every privileged change produces an audit record naming the actor and action. |
| Decisions / flags | D-06, D-07; Q-12 |
| Status | Draft — pending owner sign-off |

#### BR-03 — Product scope

| Field | Analysis |
| --- | --- |
| Actor | Owner, manager (catalog maintenance); customer (browsing) |
| Trigger | Catalog setup and maintenance |
| Preconditions | Catalog module available |
| Expected behavior | Sell new and second-hand smartphones, accessories and compatible add-ons. Brands (proposed Apple, Samsung, Honor, OPPO, Vivo, Tecno, Xiaomi) and categories are configurable data, not code. Repair services appear only as a V2 module. |
| Failure cases | A brand or category referenced by products is archived, not deleted. An attempt to list a repair service in V1: not supported. |
| Release / priority | V1 / Must (repair: V2) |
| Acceptance test | **AT-BR03-1** An admin can add a new brand and category without a code change and publish a product under them. **AT-BR03-2** New, used and accessory products can coexist and be filtered by type. |
| Decisions / flags | D-31, D-44 |
| Status | Draft — pending owner sign-off |

#### BR-04 — Currency and localization

| Field | Analysis |
| --- | --- |
| Actor | Customer, staff; owner (rate approval) |
| Trigger | Page render, price display, order creation, payment creation |
| Preconditions | Approved accepted currencies, exchange rate and rounding (pending) |
| Expected behavior | Khmer and English UI with a persistent language preference. USD and KHR display. Each order and payment records its actual currency, decimal amount and the exchange-rate snapshot where a conversion was applied. Payment currency is never inferred from display preference. |
| Failure cases | A displayed KHR estimate differs from the payable amount: the estimate is labeled as an estimate, and the payable currency and amount are shown at review. Missing or expired exchange rate: conversion display is hidden; transactional prices are unaffected. Floating-point money: prohibited (see BR-26). |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR04-1** Language preference persists across sessions and devices for signed-in users. **AT-BR04-2** Switching display currency does not change the order or payment currency. **AT-BR04-3** Orders that used a conversion store the rate snapshot; later rate changes do not alter them. |
| Decisions / flags | D-10, D-11, D-12, D-13; Q-10 |
| Status | Draft — pending owner sign-off |

#### BR-05 — Customer data

| Field | Analysis |
| --- | --- |
| Actor | Customer, guest, staff |
| Trigger | Registration, sign-in, recovery, profile/address edits, staff look-ups |
| Preconditions | Approved identity and recovery channel (D-09) |
| Expected behavior | Registration, login, logout, password recovery, profile and address management. Guests can browse. Guest checkout is proposed and subject to owner approval. Staff see only the personal data their task needs. Full IMEI, supplier cost and private customer records are never publicly exposed. |
| Failure cases | Recovery for an unknown account returns the same response as for a known one. Expired or reused reset token is rejected. Public API responses never include cost, full IMEI or other customers' data. |
| Release / priority | V1 / Must (guest checkout: pending D-20) |
| Acceptance test | **AT-BR05-1** Register, sign in, sign out, recover and change password end to end. **AT-BR05-2** Recovery responses do not reveal whether an account exists. **AT-BR05-3** Public product and order endpoints contain no cost, full IMEI or other-customer fields. **AT-BR05-4** A cashier's customer look-up returns only the minimum fields. |
| Decisions / flags | D-09, D-20, D-39; Q-15 |
| Status | Draft — pending owner sign-off |

**Section acceptance (BRD 02):** the role-permission matrix is approved; unauthorized API access fails even if the frontend is bypassed; audit records identify actor and action.

### 2.2 Catalog, stock and purchasing

#### BR-06 — Catalog

| Field | Analysis |
| --- | --- |
| Actor | Manager, owner (maintain); customer (browse) |
| Trigger | Catalog create, edit, publish, archive; customer search and comparison |
| Preconditions | Brands and categories exist |
| Expected behavior | Manage categories, brands, models, descriptions, images, specifications, publish state, SKU, price, cost and warranty terms. Variants differ by storage, RAM, color and condition; each sellable variant has its own SKU and inventory record. Specifications are searchable and filterable; comparisons and explicit accessory compatibility are supported. |
| Failure cases | Duplicate SKU or duplicate variant attribute combination: rejected. Negative or malformed price: rejected. Unsafe or oversized image upload: rejected. Archiving a referenced product hides it without deleting history. Catalog forms cannot edit stock quantities. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR06-1** SKU uniqueness and variant attribute uniqueness are enforced by the database. **AT-BR06-2** Unpublished and archived products are absent from public endpoints. **AT-BR06-3** Compatibility is explicit: an accessory appears as compatible only with models it is mapped to. **AT-BR06-4** Public serializers exclude cost. |
| Decisions / flags | D-03, D-29 |
| Status | Draft — pending owner sign-off |

#### BR-07 — Device identity

| Field | Analysis |
| --- | --- |
| Actor | Stock keeper (capture, inspect); manager; system |
| Trigger | Receiving a phone, inspecting a used device, allocating a unit |
| Preconditions | Serialized product exists (section 1.5) |
| Expected behavior | Each phone is tracked by internal unit ID, serial number and one or more IMEIs where applicable. Identifiers are unique and the unit's variant and location are correct. Used devices record condition grade, battery health if available, inspection results, repair history (known/unknown), actual images and device-specific warranty. Inspection results are never invented; unknown stays unknown. Accessories may be quantity-tracked. |
| Failure cases | Duplicate IMEI or serial at receipt: rejected with the conflicting unit referenced (masked). Missing battery health: stored as unknown, not defaulted. Unit associated with the wrong variant: correction only through an audited, approved adjustment. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR07-1** A second unit with an existing IMEI1/IMEI2 or serial is rejected. **AT-BR07-2** Dual-IMEI devices store both identifiers and are found by either. **AT-BR07-3** Used-device fields left blank display as "unknown", never as a default value. **AT-BR07-4** Public views show masked identifiers only. |
| Decisions / flags | D-31, D-39 |
| Status | Draft — pending owner sign-off |

#### BR-08 — Inventory

| Field | Analysis |
| --- | --- |
| Actor | System; stock keeper; manager |
| Trigger | Any stock read or stock-changing service |
| Preconditions | Single location (section 1.2) |
| Expected behavior | Track sellable on-hand, reserved and available per variant and location. Available = sellable on-hand − reserved. Quarantined, damaged and returned-under-inspection units are excluded from sellable stock but included in physical custody; reconciliation distinguishes the two. Reserved never exceeds sellable on-hand. For serialized items, unit statuses and quantity balances agree. |
| Failure cases | Any operation that would make on-hand, reserved or available negative, or reserved exceed on-hand, is rejected and rolled back. A unit/balance mismatch found by reconciliation is reported as a discrepancy, not silently corrected. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR08-1** 10 sellable on-hand and 3 reserved shows 7 available; POS can sell at most 7. **AT-BR08-2** Fulfilling one reserved unit leaves 9 on-hand, 2 reserved, 7 available. **AT-BR08-3** Quarantining a unit lowers sellable on-hand but not physical custody. **AT-BR08-4** Database constraints reject negative balances and reserved > on-hand. **AT-BR08-5** Serialized unit counts reconcile with balances after every service in a scripted scenario. |
| Decisions / flags | D-05, D-25 |
| Status | Draft — pending owner sign-off |

#### BR-09 — Reservation and allocation

| Field | Analysis |
| --- | --- |
| Actor | Customer (online checkout), cashier (POS), system (expiry) |
| Trigger | Accepted online checkout; POS sale before external payment; reservation expiry; fulfillment |
| Preconditions | Available stock; approved hold durations (pending D-21, D-22) |
| Expected behavior | Stock is reserved at accepted checkout, not at add-to-cart. Concurrent POS/online overselling is prevented by database transactions with row locks or equivalent atomic updates. Unique units are allocated before fulfillment, or at checkout for individually listed used devices. POS uses the same availability rules. Stock is reserved briefly before external payment; database locks are never held during network calls. Payment timeout (proposed 15 minutes), COD/pickup hold and late-payment handling are owner-approved. When payment status is uncertain, expiry verifies or reconciles payment before releasing stock. |
| Failure cases | Two simultaneous requests for the last unit: exactly one succeeds. Multi-item checkout with one item short: whole reservation rolls back. Expiry while a payment attempt is pending: no release until provider status is final, or the case goes to manual review. Duplicate checkout submission: same result returned, no second reservation. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR09-1** Adding to cart does not change reserved quantity. **AT-BR09-2** Concurrent last-unit online vs POS on MySQL with independent connections: one success, one OUT_OF_STOCK, no negative stock. **AT-BR09-3** Multi-SKU reservation is all-or-nothing. **AT-BR09-4** Expiry with an unverified pending payment does not release stock. **AT-BR09-5** No external call executes while inventory row locks are held (code review plus instrumented test). |
| Decisions / flags | D-21, D-22, D-24, D-33; Q-08 |
| Status | Draft — pending owner sign-off |

#### BR-10 — Stock movements

| Field | Analysis |
| --- | --- |
| Actor | System; stock keeper; manager; cashier |
| Trigger | Every stock-changing service |
| Preconditions | Stock services are the only write path to balances |
| Expected behavior | Record receipt, sale, reservation and release, return, damage/quarantine, count adjustment and approved corrections with quantity, before/after, source reference, actor, time and reason. History is immutable; corrections are compensating entries. Direct balance editing and double deduction are impossible. Returned stock re-enters sellable stock only after inspection. |
| Failure cases | Attempt to update or delete a movement row: rejected. Repeated fulfillment or receipt request: no second movement (idempotent). Adjustment without reason or approval: rejected. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR10-1** Each stock service writes exactly one movement per affected balance with before/after values. **AT-BR10-2** Movements cannot be updated or deleted through the API or service layer. **AT-BR10-3** Replaying a fulfillment or receipt with the same idempotency key changes nothing. **AT-BR10-4** No API or admin form can set a balance directly. |
| Decisions / flags | D-06 |
| Status | Draft — pending owner sign-off |

#### BR-11 — Purchasing

| Field | Analysis |
| --- | --- |
| Actor | Manager (purchase orders), stock keeper (receiving), owner |
| Trigger | Restocking need; goods arrival; stock count |
| Preconditions | Supplier and catalog records exist |
| Expected behavior | Manage suppliers, purchase orders, receiving (including partial receipts), quantities, cost snapshots and device identifiers. Duplicate receipt processing is prevented. Only accepted units increase sellable stock; defective units go to quarantine. Low-stock thresholds and count-discrepancy approval support restocking. |
| Failure cases | Receiving more than ordered: rejected or held for approval. Same receipt submitted twice: one effect. Identifier collision during receipt: that unit rejected, others unaffected only if the operation is explicitly per-unit; otherwise the receipt rolls back. Count discrepancy: adjustment requires approval. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR11-1** Partial receipts accumulate correctly against the PO. **AT-BR11-2** A duplicate receipt submission has no second stock effect. **AT-BR11-3** Defective units on receipt enter quarantine, not sellable stock. **AT-BR11-4** Cost snapshot on the receipt is preserved after a later cost change. **AT-BR11-5** Low-stock list reflects configured thresholds. |
| Decisions / flags | D-06, D-18 |
| Status | Draft — pending owner sign-off |

**Section acceptance (BRD 03):** 10 sellable with 3 reserved allows a POS sale of at most 7; fulfilling one reserved unit leaves 9 on-hand, 2 reserved, 7 available; two simultaneous last-unit attempts cannot both succeed; repeated receipt or fulfillment changes stock once. Worked examples: [workflows.md §12](workflows.md#12-worked-stock-examples).

### 2.3 Online commerce and customer experience

#### BR-12 — Storefront

| Field | Analysis |
| --- | --- |
| Actor | Customer, guest |
| Trigger | Visiting home, shop, brand/category and product pages |
| Preconditions | Published catalog; approved brand and assets for production |
| Expected behavior | Home has cinematic hero, featured and new arrivals, best sellers derived from approved sales data, brand navigation, bento categories, promotion banners and support information. Shop supports search; brand, category, price, specification and condition filters; pagination; sorting; empty states; accurate stock status. Product detail shows gallery, variant selection, specs, price, warranty, condition, availability and compatible accessories. |
| Failure cases | No sales data yet: "best sellers" is not shown; a labeled "featured" section is used. No results: clear empty state with filter reset. Unavailable variant: shown as unavailable, never buyable. API error: recoverable error state. |
| Release / priority | V1 / Must (best sellers: Should, data-dependent) |
| Acceptance test | **AT-BR12-1** Filters, sort and pagination return correct published results from the database and survive reload via URL state. **AT-BR12-2** Variant selection updates SKU, price and availability. **AT-BR12-3** Best sellers come only from recorded sales; otherwise the section is labeled featured. **AT-BR12-4** Out-of-stock variants cannot be added to the cart. |
| Decisions / flags | D-01, D-03, D-30, D-32; Q-05 |
| Status | Draft — pending owner sign-off |

#### BR-13 — Shopping tools

| Field | Analysis |
| --- | --- |
| Actor | Customer |
| Trigger | Wishlist, compare, cart actions; checkout |
| Preconditions | Published products |
| Expected behavior | Wishlist, side-by-side comparison of two or three phones, compatibility recommendations and a persistent cart. Cart quantities are checked against current stock but do not reserve. The server recalculates prices, discounts and shipping at checkout; if totals changed, the customer must reconfirm. The smart finder (budget, brand, condition, gaming/camera/battery preferences, explainable ranking of real catalog products) is V2. |
| Failure cases | Cart quantity exceeds availability: warning and cap at checkout. Price or fee changed since cart: PRICE_CHANGED, explicit reconfirmation. Client-submitted price: ignored. Comparing more than three phones: prevented. |
| Release / priority | V1 / Must (smart finder: V2 / Could) |
| Acceptance test | **AT-BR13-1** Cart survives sign-out/sign-in (and reload for guests if D-20 allows). **AT-BR13-2** Tampered client price has no effect on the order total. **AT-BR13-3** A price change between cart and checkout forces reconfirmation. **AT-BR13-4** Comparison of 2–3 phones highlights differences and shows unknown values as unknown. |
| Decisions / flags | D-20, D-30; Q-04, Q-15 |
| Status | Draft — pending owner sign-off |

#### BR-14 — Checkout and fulfillment

| Field | Analysis |
| --- | --- |
| Actor | Customer; manager/stock keeper (process, pack, ship); cashier (pickup handover) |
| Trigger | Checkout submission; order processing; customer arrival for pickup |
| Preconditions | Configured delivery zones, fees, couriers and COD eligibility (pending D-23, D-24) |
| Expected behavior | Delivery and store pickup; address and contact validation; fee calculation; order review; payment selection; confirmation; order history and tracking. Pickup requires an authorized pickup reference; fulfillment records the actual allocated unit and prevents a duplicate POS sale. Admin can process, pack, ship, hand over and complete orders. Customers see their own status history. |
| Failure cases | Address outside delivery zones: delivery unavailable, pickup offered. COD selected for an ineligible zone or order: rejected. Wrong or expired pickup reference: no handover. Handing over a different unit than allocated: blocked until the allocation is corrected. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR14-1** Delivery and pickup orders complete end to end from real API data. **AT-BR14-2** Pickup handover requires a valid reference and records the allocated unit. **AT-BR14-3** The customer's order page shows the real backend status history and only their own orders. |
| Decisions / flags | D-22, D-23, D-24, D-25; Q-03 |
| Status | Draft — pending owner sign-off |

#### BR-15 — Order lifecycle

| Field | Analysis |
| --- | --- |
| Actor | System; staff; customer |
| Trigger | Every order state change |
| Preconditions | Order exists |
| Expected behavior | Order, payment and fulfillment states are separate. Typical order path: Pending → Confirmed → Processing → Shipped or Ready for Pickup → Delivered/Picked Up → Completed. POS may complete directly once payment and handover are recorded. Cancellation follows valid transitions only; shipped orders use the return workflow. Snapshots of variant name, SKU, price, discount, tax if applicable, cost, currency and delivery fee preserve history. Tax and invoice legal requirements need owner/accountant confirmation. |
| Failure cases | Invalid transition: rejected with CONFLICT and no side effect. Cancelling a shipped order: rejected, return workflow offered. A product price change after the order: order totals unchanged. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR15-1** Every allowed transition succeeds and every disallowed one returns CONFLICT (table-driven test). **AT-BR15-2** Editing a variant's name, price or cost after an order leaves the order snapshot unchanged. **AT-BR15-3** Status history records each transition with actor and time. |
| Decisions / flags | D-15, D-16, D-26; Q-01, Q-06 |
| Status | Draft — pending owner sign-off |

#### BR-16 — Communications

| Field | Analysis |
| --- | --- |
| Actor | Customer; staff; system (notification worker) |
| Trigger | Order and payment events; failures |
| Preconditions | Notification channels configured (D-40) |
| Expected behavior | The UI shows order and payment confirmations, status updates and failure recovery. Optional Telegram notifications go to authorized staff; email and in-app messages go out when configured. Notifications never block checkout, are retry-safe and avoid sensitive identifiers. Contact/support and policy pages cover delivery, returns, privacy and warranty, with content approved before launch. |
| Failure cases | Notification provider down: order proceeds; delivery retried with backoff; failure logged. Duplicate event: one notification. Message would contain full IMEI or unnecessary PII: prevented by template design. |
| Release / priority | V1 / Must for in-UI messages and policy pages; Should for Telegram and email |
| Acceptance test | **AT-BR16-1** A failing notification channel does not fail checkout or payment. **AT-BR16-2** Retried deliveries are deduplicated. **AT-BR16-3** Notification content contains no full IMEI, cost or payment secrets. **AT-BR16-4** Policy pages exist in both languages and are marked as pending content until approved. |
| Decisions / flags | D-04, D-40 |
| Status | Draft — pending owner sign-off |

**Section acceptance (BRD 04):** the customer navigates from discovery to a paid order or an unpaid COD/pickup order; invalid quantities, expired offers and price changes are handled explicitly; order detail shows real backend status; a retry cannot duplicate an order.

### 2.4 Physical sales, returns and warranty

#### BR-17 — POS

| Field | Analysis |
| --- | --- |
| Actor | Cashier; manager (authorized discounts) |
| Trigger | In-store sale |
| Preconditions | Authenticated staff, open register session (BR-18), connectivity |
| Expected behavior | Staff-only, responsive, touch-friendly POS with search, SKU/barcode scanner input, variant selection, IMEI/serial allocation, cart, quantity changes, authorized discounts, optional customer association and payment. Cashier sees sellable stock and cannot use stock reserved for another order. Completing a sale atomically records order, cash or verified payment, stock movement, unit status and receipt. External payments use a staged flow (reserve, pay, verify, hand over). |
| Failure cases | Unit reserved for an online order or not sellable: blocked. Double-click on complete: one sale. Discount above the cashier's limit: requires authorized approval. Connectivity lost: explicit offline state, no new sale. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR17-1** Cash sale updates order, payment, movement, unit status and receipt in one transaction. **AT-BR17-2** A unit reserved online cannot be scanned into a POS sale. **AT-BR17-3** Repeated completion requests produce one sale. **AT-BR17-4** Over-limit discount is rejected without approval. |
| Decisions / flags | D-05, D-07 |
| Status | Draft — pending owner sign-off |

#### BR-18 — Cash handling

| Field | Analysis |
| --- | --- |
| Actor | Cashier; manager (review) |
| Trigger | Shift open, cash sale, cash refund, shift close |
| Preconditions | Register and approved shift process (D-08) |
| Expected behavior | Accept cash amount received and calculate change in the configured currency; reject insufficient tender. Record cashier, register/session, opening float and closing count. Reconcile cash sales, refunds and discrepancies with manager review. Cash and bank receipts are distinct. Split tender is V2. |
| Failure cases | Tender less than total: rejected. Tender in a different currency than configured: rejected (pending D-14). Sale without an open session: blocked. Closing count differs from expected: discrepancy recorded and routed to manager review; not auto-adjusted. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR18-1** Insufficient tender fails with no side effects. **AT-BR18-2** Change is calculated with decimal arithmetic and the approved rounding. **AT-BR18-3** Shift close computes expected cash from opening float + cash sales − cash refunds ± cash movements and records the discrepancy. **AT-BR18-4** Only one active session per register and cashier policy (D-08). |
| Decisions / flags | D-08, D-13, D-14; Q-11 |
| Status | Draft — pending owner sign-off |

#### BR-19 — Receipt and pickup

| Field | Analysis |
| --- | --- |
| Actor | Cashier; customer |
| Trigger | Completed sale or handover; reprint request; customer pickup |
| Preconditions | Approved business details and receipt format (D-16) |
| Expected behavior | Uniquely numbered printable and digital receipts with business information, items, totals, currency, discounts, payment method and status, reference and warranty summary. Print failure allows reprint without repeating the sale. Authorized staff can collect payment for an existing online pickup and fulfill it once under the original order reference. |
| Failure cases | Printer unavailable: digital receipt and reprint available; sale not repeated. Reprint: never mutates order, payment or stock. Pickup already completed: second handover rejected. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR19-1** Receipt numbers are unique (database constraint). **AT-BR19-2** Reprinting returns the same content and changes no record other than an audit entry. **AT-BR19-3** Pickup collection and handover happen once under the original order. |
| Decisions / flags | D-16, D-22; Q-06 |
| Status | Draft — pending owner sign-off |

#### BR-20 — Cancel, return and refund

| Field | Analysis |
| --- | --- |
| Actor | Customer (request); cashier/manager (cancel, receive return); stock keeper (inspect); manager/owner (approve refund) |
| Trigger | Cancellation request; return request; refund approval |
| Preconditions | Approved return and refund policy (D-26, D-27, D-28) |
| Expected behavior | Authorized cancellation before fulfillment releases the reservation after payment status is resolved. Paid cancellation requires a tracked refund or other approved resolution. For delivered sales, capture return reason, items, serial/IMEI match, inspection and disposition. Restock only approved sellable units; damaged items stay unavailable. Refunds are separate payment events; cumulative refunds never exceed the eligible captured amount. Partial and rejected returns follow approved policy. Completed sales are never deleted. |
| Failure cases | Returned device's IMEI does not match the sold unit: return blocked. Refund over the remaining refundable amount: rejected. Second restock of the same unit: rejected. Refund approved but provider refund fails: refund stays failed/pending, visible in exceptions. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR20-1** Cancelling an unpaid order before fulfillment releases its reservation once. **AT-BR20-2** Cancelling a paid order creates a refund requirement; stock and money effects are separate records. **AT-BR20-3** Wrong-IMEI return is rejected. **AT-BR20-4** Cumulative refunds cannot exceed captured amount (including concurrent requests). **AT-BR20-5** A refund does not restock; an inspected sellable return does; a damaged return does not. |
| Decisions / flags | D-26, D-27, D-28; Q-03 |
| Status | Draft — pending owner sign-off |

#### BR-21 — Warranty

| Field | Analysis |
| --- | --- |
| Actor | Cashier, manager (look-up); customer (view own) |
| Trigger | Eligible device sale reaches the approved warranty start event |
| Preconditions | Approved coverage, exclusions and start-date rule (D-29) |
| Expected behavior | Record warranty terms and start/end dates per sold device, linked to serial/IMEI and order item. V1 provides internal look-up and customer viewing of relevant terms. V2 adds claim submission, assessment, repair/replacement and claim history. |
| Failure cases | Look-up by IMEI for a device not sold by the store: "not found", no data leak. Return of the device: warranty marked void or ended per policy, not deleted. |
| Release / priority | V1 / Must (claims: V2) |
| Acceptance test | **AT-BR21-1** Warranty record is created once per eligible sold unit with a terms snapshot. **AT-BR21-2** Staff find warranty by IMEI, serial or order; customers see only their own. **AT-BR21-3** Later terms changes do not alter existing warranty records. |
| Decisions / flags | D-29; Q-09 |
| Status | Draft — pending owner sign-off |

**Section acceptance (BRD 05):** a POS sale reduces available and on-hand once; reserved online units cannot be sold; pickup uses the original order; insufficient cash fails; receipt reprint is non-mutating; return and refund are independently traceable.

### 2.5 Payments, reconciliation and failure handling

#### BR-22 — Methods

| Field | Analysis |
| --- | --- |
| Actor | Customer; cashier |
| Trigger | Payment method selection |
| Preconditions | Method enabled in settings; provider approval for KHQR live use |
| Expected behavior | V1 supports dynamic KHQR (online and POS), cash (POS), cash on delivery and pay at store pickup. Proposed first gateway ABA PayWay; Bakong is the alternative subject to access. Static QR is an optional manual fallback only if approved and independently verified. V2 adds split payments, cards, installments and additional gateways. |
| Failure cases | Method disabled or not eligible for the order: not offered, and rejected server-side if submitted. Live KHQR requested without approval: unavailable; mock only in dev/test. |
| Release / priority | V1 / Must (static QR: Could, pending D-38) |
| Acceptance test | **AT-BR22-1** Each method's availability follows settings and eligibility on the server. **AT-BR22-2** Mock gateway is impossible to enable in production settings. |
| Decisions / flags | D-34, D-38 |
| Status | Draft — pending owner sign-off |

#### BR-23 — Payment workflow

| Field | Analysis |
| --- | --- |
| Actor | System; customer; cashier; payment provider |
| Trigger | KHQR payment selected |
| Preconditions | Order and reservation exist; provider contract verified (D-35) |
| Expected behavior | The backend creates the order/reservation and a unique payment attempt with the authoritative amount and currency. The provider transaction is created outside the inventory lock. The UI shows the QR or supported mobile handoff. The provider callback is accepted only per its documented authentication; the transaction status is independently queried when required. Reference, amount, currency, merchant and final state are verified. Verified events are persisted idempotently; payment and order update in one transaction. The frontend polls or refetches backend status. Screenshots, redirects and user claims never prove payment. |
| Failure cases | Callback fails authentication: rejected and logged (redacted). Amount, currency or merchant mismatch: exception queue, not paid. Duplicate or out-of-order callback: no repeated effect. Provider timeout on create: existing attempt is verified before any new attempt. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR23-1** Mock success path marks the order paid only after server-side verification. **AT-BR23-2** Invalid callback authentication is rejected. **AT-BR23-3** Mismatched amount, currency or merchant enters the exception queue. **AT-BR23-4** Duplicate and out-of-order events have one effect. **AT-BR23-5** No client request can set a payment to paid. |
| Decisions / flags | D-21, D-34, D-35; Q-08 |
| Status | Draft — pending owner sign-off |

#### BR-24 — Payment state

| Field | Analysis |
| --- | --- |
| Actor | System; manager/owner (exceptions) |
| Trigger | Attempt creation, provider events, timeouts, refunds |
| Preconditions | Payment domain in place |
| Expected behavior | Track unpaid, pending, paid, failed, expired, partially refunded and refunded. Attempt status is separate from aggregate payment status. An uncertain or network-timeout result stays pending review, not failed. Late or mismatched payments enter an exception queue; released stock is not silently confirmed. Stock is reacquired only if available and authorized, otherwise refunded through the approved process. Repeated attempts cannot create repeated sales; duplicate successful charges require reconciliation/refund. |
| Failure cases | Late success after release with stock gone: exception, refund path. Two successful attempts for one order: one applied, the other flagged for refund. Timeout: pending review, never auto-failed. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR24-1** State transition table test for attempt and aggregate states. **AT-BR24-2** Timeout leaves the attempt pending review. **AT-BR24-3** Late payment after release creates an exception and does not mark the order fulfilled or reserve stock without authorization. **AT-BR24-4** Duplicate successful charge creates one applied payment and one refund-required exception. |
| Decisions / flags | D-33; Q-02 |
| Status | Draft — pending owner sign-off |

#### BR-25 — Settlement and reconciliation

| Field | Analysis |
| --- | --- |
| Actor | Manager, owner; accountant (consulted); courier (COD remittance) |
| Trigger | End of day; provider statement import; COD collection |
| Preconditions | Payment records; provider statements or manual evidence |
| Expected behavior | Funds move through the provider to the merchant account, not the application. Record provider reference, internal payment ID, method, amount, currency, verified time, refund and settlement references where available. Daily reports compare verified system entries with provider/bank statements and POS cash counts. COD stays unpaid until documented collection; courier remittance is tracked separately. Staff confirmations and exceptions are audited. |
| Failure cases | Statement entry with no system match, or system entry with no statement match: listed as exception, never auto-marked paid. Amount mismatch: exception. COD delivered but not remitted: shown as outstanding remittance. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR25-1** Reconciliation of a fixture day lists missing, duplicate and mismatched entries exactly. **AT-BR25-2** COD order remains unpaid until a collection record with evidence exists. **AT-BR25-3** Courier remittance is a separate record and does not change sale revenue. **AT-BR25-4** Every exception resolution is audited. |
| Decisions / flags | D-24, D-36 |
| Status | Draft — pending owner sign-off |

#### BR-26 — Refund and safeguards

| Field | Analysis |
| --- | --- |
| Actor | Manager/owner; system |
| Trigger | Refund execution; any money calculation; payment configuration |
| Preconditions | Approved refund process (D-28); provider capability known (D-37) |
| Expected behavior | Use provider refund APIs where supported, otherwise a controlled manual refund with evidence and approval. Never store raw card data, merchant secrets or unmasked sensitive payloads in the frontend or logs. Use Decimal or integer minor units, never floating point. Integration order: mock → sandbox → approved production credentials and controlled live verification. All live methods stay disabled until approved. |
| Failure cases | Provider refund unsupported: manual workflow with evidence; never reported as successful without evidence. Secret appears in a log: redaction test fails the build. Float used for money: rejected by lint/test. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR26-1** Money fields are DECIMAL/integer in schema; arithmetic tests use Decimal. **AT-BR26-2** Log redaction test with synthetic secrets. **AT-BR26-3** Manual refund requires approver and evidence fields. **AT-BR26-4** Live gateway flag defaults to disabled in every environment. |
| Decisions / flags | D-28, D-37 |
| Status | Draft — pending owner sign-off |

**Section acceptance (BRD 06):** sandbox/mock tests cover success, failure, timeout, expired QR, invalid callback, amount/currency mismatch, duplicate/out-of-order events, late payment, double charge and refund failure; no unverified transaction becomes paid. The BRD itself records that the gateway contract, fees, capabilities and merchant eligibility are unconfirmed.

### 2.6 Administration, reporting and future features

#### BR-27 — Admin operations

| Field | Analysis |
| --- | --- |
| Actor | Owner, manager, stock keeper |
| Trigger | Back-office work |
| Preconditions | Permissions per [role-matrix.md](role-matrix.md) |
| Expected behavior | Dashboard; catalog, brand, category and variant management; inventory and unit views; receiving; suppliers; purchase orders; count/adjustment approval; orders and fulfillment; customers; payment exceptions; refunds and returns; warranty look-up; banner/content; configurable settings. Tables are searchable, filterable and paginated, with confirmation dialogs and meaningful empty/error states. Privileged exports use role checks and audit events. |
| Failure cases | Unauthorized module: hidden in navigation and 403 from the API. Export by an unauthorized role: denied and audited. CSV formula injection: neutralized. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR27-1** Every listed module is reachable by an authorized role and denied to others at the API. **AT-BR27-2** Exports record actor, time and filter; formula-leading cells are escaped. **AT-BR27-3** Destructive or financial actions require confirmation. |
| Decisions / flags | D-04, D-06 |
| Status | Draft — pending owner sign-off |

#### BR-28 — Reports

| Field | Analysis |
| --- | --- |
| Actor | Owner, manager; accountant (consulted) |
| Trigger | Report request for a period |
| Preconditions | Approved recognition event, COGS method and reporting currency (D-11, D-17, D-18) |
| Expected behavior | Daily, weekly, monthly, yearly and custom sales by ONLINE/POS: quantity, revenue, discounts, refunds, net sales, COGS and gross profit using sale-time cost snapshots. Cash received, unpaid COD and settlement are separate from sales revenue. Stock on-hand, reserved, available, low stock, adjustments and top sellers. Business timezone Asia/Phnom_Penh; consistent report currency and rounding; unlike currencies are never summed without approved conversion. Gross profit is distinguished from net profit (operating expenses not in V1). CSV export and printable summary, subject to permissions. |
| Failure cases | Unapproved conversion: totals shown per currency, never summed. Transaction at 23:59:59 vs 00:00:00 Phnom Penh time: assigned to the correct business date. Return in a later period: affects that period once. Unauthorized role: no cost or profit fields. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-BR28-1** A deterministic fixture dataset produces documented totals by channel and currency. **AT-BR28-2** Midnight boundary uses Asia/Phnom_Penh. **AT-BR28-3** Returns affect totals once. **AT-BR28-4** Roles without profit permission receive no cost/profit fields. **AT-BR28-5** USD and KHR are reported separately unless an approved conversion is configured. |
| Decisions / flags | D-11, D-17, D-18, D-19; Q-07, Q-13 |
| Status | Draft — pending owner sign-off |

#### BR-29 — V2 AI and repair

| Field | Analysis |
| --- | --- |
| Actor | Customer; technician; manager |
| Trigger | V2 approval and feature-flag activation |
| Preconditions | V1 released and frozen; V2 scope, budget and privacy review approved (D-44) |
| Expected behavior | Recommendations use approved catalog and stock, budget and explainable criteria; AI may interpret needs but cannot invent specs or availability. Diagnostic assistant asks symptoms and suggests safe basic checks with stated uncertainty, not definitive diagnosis. AI makes no payment, price or repair decision. Repair workflow: request → inspection → quote → customer approval → repair → quality check → pickup/close, with parts, labor, technician, consent and warranty. Parts stock uses shared inventory rules. Customer data sent to AI is protected. |
| Failure cases | AI returns a SKU or spec not in the catalog: rejected, deterministic fallback used. AI outage: deterministic fallback. Repair started without approval: blocked. |
| Release / priority | V2 / Could |
| Acceptance test | **AT-BR29-1** Every recommendation references an existing published SKU and real availability. **AT-BR29-2** Fabricated SKU or spec output is rejected. **AT-BR29-3** Repair ticket cannot enter repair without recorded customer approval. **AT-BR29-4** Feature is disabled by default until approved. |
| Decisions / flags | D-44 |
| Status | Draft — pending owner sign-off (V2 not approved) |

#### BR-30 — V2 loyalty and services

| Field | Analysis |
| --- | --- |
| Actor | Customer; staff; owner |
| Trigger | V2 approval per submodule |
| Preconditions | Business policy and privacy approval per submodule (D-44) |
| Expected behavior | Trade-in needs real inspection, approved valuation and customer acceptance; no automatic guaranteed quote. Verified-purchase reviews, loyalty ledger, alerts, live chat, advanced discounts and installments each need explicit policy, privacy controls and separate release acceptance. A prototype is never activated in production automatically. |
| Failure cases | Unapproved submodule: disabled behind its feature flag. Review from a non-purchaser: rejected. Concurrent loyalty redemption: no double spend. |
| Release / priority | V2 / Could |
| Acceptance test | **AT-BR30-1** Each submodule is disabled by default and independently switchable. **AT-BR30-2** Each released submodule passes its own integrity and privacy tests (defined in Phase 20). |
| Decisions / flags | D-44 |
| Status | Draft — pending owner sign-off (V2 not approved) |

**Section acceptance (BRD 07):** a known sales dataset gives matching report totals by channel and currency; returns affect totals once; unauthorized roles cannot see cost/profit; future features are disabled or isolated until released.

### 2.7 UI, architecture and quality

#### NFR-01 — Design

| Field | Analysis |
| --- | --- |
| Actor | All users; owner (brand approval) |
| Trigger | Any UI |
| Preconditions | Brand approval for production (D-01) |
| Expected behavior | Premium technology, futuristic minimalism and cinematic product presentation, with consistent tokens, typography, spacing, icons and component states. Proposed palette Obsidian #09090B, Graphite #18181B, Porcelain #F8FAFC, Indigo #6366F1, Cyan #22D3EE, Emerald #10B981; fonts Inter/Plus Jakarta Sans and Kantumruy Pro. Light/dark and Khmer/English persist. Storefront is experience-first, POS speed-first, admin productivity-first. |
| Failure cases | Khmer text clipped by Latin line heights: fails review. Token drift between panels: fails design review. |
| Release / priority | V1 / Must (brand values pending approval) |
| Acceptance test | **AT-NFR01-1** Shared token package used by all three surfaces. **AT-NFR01-2** Screenshots at 320–1440 px in both themes and languages reviewed against the design spec. |
| Decisions / flags | D-01, D-03 |
| Status | Draft — pending owner sign-off |

#### NFR-02 — Motion and accessibility

| Field | Analysis |
| --- | --- |
| Actor | All users |
| Trigger | Any UI |
| Preconditions | Design system and motion spec (Phase 02) |
| Expected behavior | Purposeful hero reveals, restrained parallax, product rotation, shared transitions, cart feedback and skeletons. 3D lazy-loaded with static fallback. No mandatory motion in checkout. Reduced motion respected; keyboard navigation, visible focus, labels, readable contrast and screen-reader status updates. WCAG 2.2 AA target, tested from 320 px mobile to desktop and on touch devices. Licensed or owner-supplied assets only; no copied brand layouts. |
| Failure cases | `prefers-reduced-motion` ignored: fails. Keyboard trap in dialogs: fails. Unlicensed asset in production build: fails asset register check. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-NFR02-1** Automated accessibility scan plus manual keyboard and screen-reader checklist on core flows. **AT-NFR02-2** Reduced-motion mode disables non-essential motion. **AT-NFR02-3** Asset register lists a license or owner source for every production asset. |
| Decisions / flags | D-03 |
| Status | Draft — pending owner sign-off |

#### NFR-03 — Performance

| Field | Analysis |
| --- | --- |
| Actor | Customer |
| Trigger | Customer-facing page loads and interactions |
| Preconditions | Agreed representative pages and test profile (D-41) |
| Expected behavior | Proposed targets: LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1 at the 75th percentile where field data exists; Lighthouse mobile performance ≥ 90 on agreed pages and profile. Responsive images, code splitting, caching and query optimization. Baseline and test conditions recorded. Stock and payment truth never come only from stale cache. |
| Failure cases | Field INP claimed from lab data alone: not acceptable. Cached availability used as checkout truth: not acceptable. |
| Release / priority | V1 / Should (targets proposed; measurement is Must) |
| Acceptance test | **AT-NFR03-1** Lighthouse runs on agreed pages and profile with recorded settings. **AT-NFR03-2** Checkout revalidates stock and price server-side regardless of cache. |
| Decisions / flags | D-41; Q-14 |
| Status | Draft — pending owner sign-off |

#### NFR-04 — Architecture

| Field | Analysis |
| --- | --- |
| Actor | Development team |
| Trigger | All implementation |
| Preconditions | Phase 01 architecture approved |
| Expected behavior | Proposed: React + TypeScript + Vite, Tailwind/shadcn, Motion, optional GSAP/Three.js; TanStack Query, Zustand for client state only, React Hook Form/Zod, i18next. Django + DRF, MySQL/InnoDB modular monolith with service layer, selectors, versioned REST/OpenAPI and transactional stock and order logic. Redis/Celery only where justified; durable jobs for expiry, reconciliation and notifications. Shared frontend UI package; separate route and permission boundaries for three panels. External payment, notification and storage adapters. Docker/Nginx and CI/CD. |
| Failure cases | Domain logic duplicated across panels: fails review. Microservice introduced without ADR: fails review. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-NFR04-1** Architecture review against ADRs. **AT-NFR04-2** Generated OpenAPI is valid and matches the client types. **AT-NFR04-3** CI runs lint, type check, tests and build. |
| Decisions / flags | D-46, D-47 |
| Status | Draft — pending owner sign-off |

#### NFR-05 — Security

| Field | Analysis |
| --- | --- |
| Actor | All; development team |
| Trigger | All requests and data handling |
| Preconditions | — |
| Expected behavior | HTTPS; secure authentication and password hashing; CSRF protection for cookie sessions; safe CORS; server-side RBAC and object permissions; throttling; validated uploads; parameterized ORM; output escaping; secret management; audit logs. Minimize PII and IMEI access; redact logs; verify backups and restore; define retention with the owner. No real credentials in the repository or demo. |
| Failure cases | CSRF-less state-changing request with cookie session: rejected. Brute-force sign-in: throttled. Upload with spoofed content type: rejected. Secret committed: secret scan fails CI. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-NFR05-1** Security test suite (CSRF, IDOR, escalation, throttling, upload validation). **AT-NFR05-2** Secret and dependency scans in CI. **AT-NFR05-3** Backup restore drill on an isolated environment. |
| Decisions / flags | D-39, D-42 |
| Status | Draft — pending owner sign-off |

#### NFR-06 — Operations

| Field | Analysis |
| --- | --- |
| Actor | Operator; owner |
| Trigger | Deployment and running service |
| Preconditions | Hosting decision (D-02) |
| Expected behavior | Separate development, staging and production; migrations; health checks; structured logs; alerts; backup/restore drills; deployment rollback; incident runbooks. Errors and payment/stock discrepancies are tracked. POS requires connectivity in V1 and never silently queues unverified offline sales. External outages show honest status and recover safely. |
| Failure cases | POS loses connectivity: sale blocked with explicit message. Provider outage: payments show pending/unavailable, no false success. Failed migration: rollback per runbook. |
| Release / priority | V1 / Must |
| Acceptance test | **AT-NFR06-1** Staging deployment with health checks, rollback and restore exercised. **AT-NFR06-2** POS offline simulation blocks new sales. **AT-NFR06-3** Alerts fire for stuck reservations and payment exceptions in staging. |
| Decisions / flags | D-02, D-42, D-45 |
| Status | Draft — pending owner sign-off |

---

## 3 Flagged contradictions and ambiguities

These are reported, not resolved. Each needs either a BRD clarification or an owner decision. Phase 01 must not design around an unresolved item without stating the assumption.

| ID | Requirements | Issue | Why it matters | Proposed handling | Decision |
| --- | --- | --- | --- | --- | --- |
| Q-01 | BR-15 | The BRD requires separate order, payment and fulfillment states, but its "typical order" path (Shipped, Ready for Pickup, Delivered, Picked Up) uses fulfillment states as order states. | Without a rule, two state fields can contradict each other. | Phase 01 defines order status as the commercial lifecycle and fulfillment status as the physical one, with a documented mapping that gives the BRD's customer-facing labels. Owner confirms the labels. | — (Phase 01) |
| Q-02 | BR-24 | The listed payment states (unpaid, pending, paid, failed, expired, partially refunded, refunded) omit the "pending review" state the same requirement mandates for uncertain results. | An uncertain timeout could be forced into "pending" or "failed" and lose its review meaning. | Add a review state at attempt level (for example UNKNOWN / PENDING_REVIEW) and surface it in aggregate status. Confirm in Phase 01 state tables. | — (Phase 01) |
| Q-03 | BR-09, BR-14, BR-15, BR-20 | "Before fulfillment" is undefined for delivery: it could mean before packing, before dispatch to the courier, or before delivery. | Sets when on-hand decreases, when cancellation stops and whether a refused COD parcel is a cancellation or a return. | Proposed default: custody leaves sellable stock at dispatch to the courier; cancellation is allowed until dispatch; after dispatch, refusal or failed delivery is a return-to-store case that requires inspection. | D-25 |
| Q-04 | BR-13, BR-15, BR-17, BR-30 | The online checkout recalculates "discounts", but V1 has no coupon or promotion engine (advanced promotions are V2) and BR-17 discounts are POS staff-authorized. The source of online discounts in V1 is undefined. | Pricing service scope and reconfirmation logic depend on it. | Proposed default: V1 online discounts are only admin-set sale prices on variants; no coupons. | D-30 |
| Q-05 | BR-12, BR-30 | "Promotion banners" are V1 while "advanced promotions" are V2. | A banner could be mistaken for a price rule. | Banners are content only: they link to products or collections and never change prices. | D-30 |
| Q-06 | BR-15, BR-19, release table | The V1 release scope lists "invoices", BR-19 specifies "receipts", and BR-15 says tax and invoice legal requirements are unconfirmed. | Issuing a document labeled as a tax invoice without confirmed legal requirements is a compliance risk. | V1 issues receipts. Nothing is labeled "tax invoice" until the accountant confirms requirements. | D-15, D-16 |
| Q-07 | BR-28 | COGS and gross profit "using sale-time cost snapshots" are required, but neither the sale recognition event nor the cost method for quantity-tracked stock is defined. | Report totals depend on both. COD orders can be delivered but unpaid. | Proposed: recognize a sale at handover to the customer (or dispatch, per D-25); serialized COGS = actual unit cost; quantity-tracked COGS = moving weighted average at sale time. Accountant to confirm. | D-17, D-18 |
| Q-08 | BR-09, BR-23 | The proposed 15-minute payment hold is fixed before the provider's QR lifetime and status-verification behavior are known. | If the provider's QR stays payable longer than the hold, valid payments will routinely arrive after release and become exceptions. | Hold must be ≥ provider QR lifetime plus a verification grace period. Confirm after the provider contract is verified (Phase 10). | D-21 |
| Q-09 | BR-21 | The warranty start date is undefined (payment, handover or delivery). | Determines warranty end dates and their interaction with returns. | Proposed default: start at handover to the customer. | D-29 |
| Q-10 | BR-04, BR-28 | The BRD requires USD and KHR display and per-order actual currency, but does not say whether a SKU has one price currency or prices in both, or whether one order may mix currencies. | Pricing, cart totals and reporting all depend on it. | Proposed default: one price currency per SKU (USD), single currency per order and payment, KHR shown only as a labeled estimate unless KHR pricing is approved. **Resolved by D-10 (approved 2026-12-14):** one price currency per SKU, USD or KHR; one currency per order and payment. | D-10, D-12 |
| Q-11 | BR-18 | Cash must be received and change given "in the configured currency". In Cambodian retail, customers commonly pay in USD and receive change in KHR or a mix. | The BRD rule may not fit store practice; changing it affects cash reconciliation by currency. | Keep the BRD rule as the development default. Owner decides whether mixed-currency tender/change is a V1 change request; if so the BRD must be updated first. | D-14 |
| Q-12 | BR-02 | Managers approve adjustments and refunds "only within delegated permissions", but no delegation limits are defined. | Permission service needs concrete thresholds. | Propose amount/quantity thresholds above which owner approval is needed. | D-06, D-07 |
| Q-13 | BR-01, BR-28 | An online pickup order paid at the store counter stays an ONLINE order (BR-01), but the BRD does not say how channel reports treat it. | ONLINE vs POS report totals depend on it. | Proposed: report channel = order origin channel; payment location reported as a separate dimension. | D-17 |
| Q-14 | NFR-03 | The Lighthouse target applies to "agreed representative pages/test profile", which are not yet agreed. | The target cannot be verified without them. | Propose pages (home, shop, product detail, cart) and a documented mobile profile in Phase 02/15. | D-41 |
| Q-15 | BR-05, BR-13 | Guest checkout is proposed and the cart must be persistent, but guest cart persistence and guest order access (tracking, pickup reference) are not specified. | Guest access tokens are a security surface. | Development default: account required for checkout; guest cart in browser storage only. If guest checkout is approved, use a scoped, expiring order-access token. | D-20 |

## 4 Change control

Any change to a requirement must update the BRD, this file, the architecture/API contract and affected tests before acceptance (BRD section 09). Record the change in [decision-register.md](decision-register.md) with approver and date.
