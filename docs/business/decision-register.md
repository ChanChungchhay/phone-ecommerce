# SMCS decision register

**Phase:** 00 — Business analysis
**Prepared:** 13 December 2026
**Summary:** 47 decisions · **15 Approved** · 25 Proposed · 7 Blocked

Fifteen decisions are approved, each by the owner's written answer in the development chat and quoted in the phase report its row links: D-46 and D-47 (Phase 03, 14 December 2026); D-10 (with a change) and D-31 (Phase 05, the same day); D-18 (Phase 06, 15 December 2026); D-12 (Phase 07); D-20, D-21, D-22, D-23, D-24 and D-26 (Phase 08); D-34 (Phase 10, 16 December 2026); and D-07 (with a change) and D-08 (Phase 11, the same day). No signed approval exists for the others, so their approval fields are empty. Development may proceed on a **Proposed** default, but nothing that depends on a Proposed or Blocked decision may go live until the approval fields are completed.

## Status definitions

| Status | Meaning | Development | Live use |
| --- | --- | --- | --- |
| **Approved** | Approver named, date and evidence recorded below. | Use the approved value. | Allowed once other gates pass. |
| **Proposed** | A development default exists. It is not signed off. | Build on the default and keep it configurable. Label it as provisional in UI copy where customers would see it. | Not allowed until approved. |
| **Blocked** | An external party (provider, accountant, legal) must supply information before a responsible default can be chosen. | Build behind a disabled, mock or neutral path. | Not allowed. |

Approver codes: **O** owner · **A** accountant/tax advisor · **P** payment provider · **L** legal advisor · **T** technical lead.

## How to record an approval

Fill in the last three fields of the decision (Approved by, Date, Evidence), change its status to Approved and, if the approved value differs from the default, update the BRD, [requirements.md](requirements.md), affected tests and the summary counts above. Evidence is a reference to a signed document, email or meeting minute, not a statement in this file.

---

## A. Brand, deployment and content

| ID | Decision | Proposed development default | Approver | Status | Needed by | Affects | Approved by | Date | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D-01 | Brand name, logo, palette and typography | Working name "SMCS"; BRD palette (Obsidian, Graphite, Porcelain, Indigo, Cyan, Emerald); Inter/Plus Jakarta Sans + Kantumruy Pro. All marked "pending brand approval". | O | Proposed | Phase 02 (design), Phase 17 (launch) | NFR-01, BR-12 | | | |
| D-02 | Domain, hosting provider and environments | Local Docker Compose for development; staging and production hosts not chosen. No public deployment. | O, T | Proposed | Phase 17 | NFR-06 | | | |
| D-03 | Product imagery and media licensing | Labeled placeholder or generated illustrations in development only; production requires owner-supplied or licensed photos and real photos for each used device. | O | Proposed | Phase 07 (placeholders), Phase 15 (production assets) | NFR-01, NFR-02, BR-06, BR-07 | | | |
| D-04 | Policy and support page content (delivery, returns, privacy, warranty, contact) | Pages exist with clearly marked "draft policy — not in force" content. | O, L | Proposed | Phase 07 (pages), Phase 17 (content) | BR-16, BR-27 | | | |

## B. Location, people and roles

| ID | Decision | Proposed development default | Approver | Status | Needed by | Affects | Approved by | Date | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D-05 | Store locations and registers | One location ("Main store"), one register. Location-aware data model; no transfers. Phase 11: the owner can add registers in Admin, each with one currency; one "Front counter" USD register is seeded. | O | Proposed | Phase 01 | BR-01, BR-08, BR-17 | | | |
| D-06 | Role defaults and manager delegation limits | Permission matrix in [role-matrix.md](role-matrix.md). Manager approves refunds up to USD 100 equivalent per order and adjustments of quantity-tracked items; owner approves serialized-unit adjustments and anything above threshold. | O | Proposed | Phase 04 | BR-02, BR-10, BR-11, BR-20, BR-27 | | | |
| D-07 | Discount authority limits | Cashier: no discount without approval. Manager: up to 10% per line. Owner: unlimited. Every discount needs a reason and is audited. | O | Approved | Phase 11 | BR-02, BR-17 | Owner | 2026-12-16 | Approved value differs from the proposal: the manager's limit is 10% **of the sale subtotal**, not per line (`SMCS_POS_DISCOUNT_RATE`, default 0.10). A cashier cannot apply a discount; a manager or the owner rings the sale. The owner (capability `discount_pos_unlimited`) may give any amount. Every discount needs a reason and is audited. Owner's written answer "Owner unlimited (Recommended)", development chat, recorded in [phase-11.md](../phase-status/phase-11.md#2-owner-decisions) |
| D-08 | Shift and cash process | One open shift per register at a time; opening float counted in the register's configured currency; closing count required; any non-zero discrepancy goes to manager review; discrepancy above USD 5 equivalent escalates to owner. | O | Approved | Phase 11 | BR-18 | Owner | 2026-12-16 | Approved as proposed. Also one open shift per cashier; the cashier records paid-in and paid-out cash with a reason; the owner limit is `SMCS_CASH_OWNER_REVIEW_USD` (5.00), converted at the current owner-entered rate for a riel register (no rate: the owner reviews). Owner's written answer "As proposed (Recommended)", development chat, recorded in [phase-11.md](../phase-status/phase-11.md#2-owner-decisions) |
| D-09 | Customer identity and recovery channel | Email + password with email-based recovery (development mail backend). Phone number stored as contact, not login. SMS/OTP would need a provider decision. | O | Proposed | Phase 04 | BR-05 | | | |

## C. Currency, tax and accounting

| ID | Decision | Proposed development default | Approver | Status | Needed by | Affects | Approved by | Date | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D-10 | Accepted currencies and SKU price currency | Prices set in USD per SKU. Each order and payment has one currency. KHR pricing per SKU not enabled. | O, A | Approved | Phase 05 | BR-04, BR-28 | Owner (accountant not yet consulted) | 2026-12-14 | Approved value differs from the proposal: each SKU has one price currency, **USD or KHR**, set per item; each order and payment still has one currency, so a bag or sale cannot mix them. Owner's written answer "USD or KHR per item", development chat, recorded in [phase-05.md](../phase-status/phase-05.md#2-owner-decisions) |
| D-11 | Base and reporting currency | Reports grouped by transaction currency (USD and KHR separately). No converted totals. | O, A | Proposed | Phase 14 | BR-04, BR-28 | | | |
| D-12 | Exchange-rate source, update and display | Owner-entered rate, versioned with effective time; used only for a labeled KHR display estimate. Orders that use a conversion store the rate snapshot. | O, A | Approved | Phase 07 | BR-04 | Owner | 2026-12-15 | Owner's written answer "Owner sets the rate (Recommended)", development chat, recorded in [phase-07.md](../phase-status/phase-07.md#2-owner-decisions). Approved value matches the default. As built: the owner (or a person the owner grants `manage_exchange_rate`) enters USD→KHR in admin, with an optional start time up to 90 days ahead; rates are append-only and audited; the shop marks converted prices "≈" and names the rate and its date. Customers pay in the product's own currency, so no order converts money and no rate snapshot is stored yet. The development seed sets a demo rate of 4,100, labelled as not real. |
| D-13 | Rounding rules | Store money as DECIMAL. USD to 0.01, half-up. KHR as whole riel; cash KHR amounts rounded to the nearest 100 riel. Rounding applied once at the total, recorded on the order. | O, A | Proposed | Phase 08 | BR-04, BR-18, BR-26 | | | |
| D-14 | Mixed-currency cash tender and change | BRD rule kept: tender and change in the sale's configured currency only. Mixed USD/KHR tender would be a change request (Q-11). Phase 11 (16 December 2026): built on this default, with no split payment; not yet approved. | O | Proposed | Phase 11 | BR-18 | | | |
| D-15 | Tax applicability, rate and price display | No tax computed in development; tax fields present but zero/not applicable and labeled. Tax registration status, rate and tax-inclusive display must come from the accountant. | A, O | **Blocked** | Phase 08 (fields), Phase 17 (launch) | BR-15, BR-28 | | | |
| D-16 | Receipt/invoice legal format, numbering and business details | Unique, sequential receipt numbers per document type; documents titled "Receipt", never "Tax invoice". Legal content, business registration details and invoice requirements unknown. Phase 11 (16 December 2026): built on this default. Receipts are numbered R-000001… from one sequence and carry the store name, address, phone and footer the owner enters in Admin, copied when each receipt is issued; owner answered "Owner-editable details (Recommended)". The legal format still needs the accountant ([phase-11.md](../phase-status/phase-11.md#2-owner-decisions)). | A, O | **Blocked** | Phase 11 (receipts), Phase 17 (launch) | BR-15, BR-19 | | | |
| D-17 | Sale recognition event and report channel attribution | Recognize a sale at handover to the customer (or at dispatch if D-25 keeps the dispatch default). Report channel = order origin channel; payment location reported separately (Q-13). | A, O | Proposed | Phase 14 | BR-28, BR-01 | | | |
| D-18 | COGS cost method | Serialized units: actual unit cost from receipt. Quantity-tracked items: moving weighted average at time of sale. Snapshot stored on the order line. | A, O | Approved | Phase 06 (cost capture), Phase 14 | BR-11, BR-28 | Owner (accountant not yet consulted) | 2026-12-15 | Owner's written answer "Actual purchase cost", development chat, recorded in [phase-06.md](../phase-status/phase-06.md#2-owner-decisions). Approved value matches the default. As built: each device keeps its receipt cost; quantity stock keeps a moving average of accepted receipts (quarantined units excluded); the order line stores the cost at sale. Stock received before Phase 06 uses the catalog cost until its next receipt. |
| D-19 | Accounting integration | CSV exports only; no accounting-system integration in V1. | A, O | Proposed | Phase 14 | BR-28 | | | |

## D. Commerce policy

| ID | Decision | Proposed development default | Approver | Status | Needed by | Affects | Approved by | Date | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D-20 | Guest checkout | Disabled: account required to check out. Guest cart kept in browser storage only. If approved later: scoped, expiring order-access token. | O | Approved | Phase 08 | BR-05, BR-13 | Owner | 2026-12-15 | Owner's written answer "Account required (Recommended)", development chat, recorded in [phase-08.md](../phase-status/phase-08.md#2-owner-decisions) |
| D-21 | Online KHQR hold duration | 15 minutes, configurable; must be at least the provider QR lifetime plus a verification grace period once the provider contract is known (Q-08). | O, P | Approved | Phase 08, confirmed Phase 10 | BR-09, BR-23 | Owner | 2026-12-15 | Owner's written answer "By payment type (Recommended)", development chat, recorded in [phase-08.md](../phase-status/phase-08.md#2-owner-decisions) |
| D-22 | Pay-at-store pickup hold and no-show | Unpaid pickup orders held 48 hours after "Ready for pickup", then cancelled and released. Prepaid pickup orders are never auto-cancelled; they go to manager follow-up after 7 days. | O | Approved | Phase 08, Phase 12 | BR-09, BR-14, BR-19 | Owner | 2026-12-15 | Owner's written answer "By payment type (Recommended)", development chat, recorded in [phase-08.md](../phase-status/phase-08.md#2-owner-decisions) |
| D-23 | Delivery zones, fees and couriers | Two synthetic zones ("Phnom Penh", "Provinces") with placeholder USD fees labeled as demo values; courier is a free-text name and tracking reference. | O | Approved | Phase 08 | BR-14 | Owner | 2026-12-15 | Owner's written answer "Demo zones, I set fees (Recommended)", development chat, recorded in [phase-08.md](../phase-status/phase-08.md#2-owner-decisions) |
| D-24 | COD eligibility and limits | COD only in zones flagged COD-eligible (default: Phnom Penh only). No order value cap in development; owner to set a cap. | O | Approved | Phase 08 | BR-09, BR-14, BR-25 | Owner | 2026-12-15 | Owner's written answer "Demo zones, I set fees (Recommended)", development chat, recorded in [phase-08.md](../phase-status/phase-08.md#2-owner-decisions) |
| D-25 | Custody transfer point for delivered orders | Stock leaves sellable on-hand at dispatch to the courier; cancellation allowed until dispatch; refusal/failed delivery after dispatch is a return-to-store case with inspection (Q-03). | O, A | Proposed | Phase 01 | BR-08, BR-14, BR-15, BR-20, BR-28 | | | |
| D-26 | Cancellation rules | Customer may cancel before Processing. Staff may cancel before dispatch/handover. Paid cancellations always create a refund requirement. | O | Approved | Phase 08 | BR-15, BR-20 | Owner | 2026-12-15 | Owner's written answer "Customer until processing (Recommended)", development chat, recorded in [phase-08.md](../phase-status/phase-08.md#2-owner-decisions) |
| D-27 | Return eligibility and windows | Development placeholder: returns accepted within 7 days of handover for defective or not-as-described items only; change-of-mind returns not accepted. Placeholder text labeled as draft policy. | O, L | Proposed | Phase 13 | BR-20 | | | |
| D-28 | Refund methods, approval and evidence | Refund to the original method where possible; cash refunds from an open shift; provider refunds only via a verified adapter capability; otherwise owner-approved manual bank refund with evidence. Approval thresholds per D-06. | O | Proposed | Phase 13 | BR-20, BR-26 | | | |
| D-29 | Warranty coverage, exclusions and start date | Terms configured per product with a snapshot on each warranty record; seeded terms labeled "demo term". Start date = handover to the customer (Q-09). | O, L | Proposed | Phase 05 (terms fields), Phase 13 | BR-06, BR-21 | | | |
| D-30 | Online discounts and promotion banners in V1 | Online discounts are admin-set sale prices on variants only; no coupons. Banners are content and never change prices (Q-04, Q-05). | O | Proposed | Phase 08 | BR-12, BR-13 | | | |
| D-31 | Used device listing model | Each used phone is listed as an individual unit with its own photos, grade and battery health; reservation fixes that unit at checkout. | O | Approved | Phase 05 | BR-03, BR-07, BR-09 | Owner | 2026-12-14 | Owner's written answer "Each phone separately", development chat, recorded in [phase-05.md](../phase-status/phase-05.md#2-owner-decisions). As built: a used variant lists its available units, and checkout reserves the unit the customer picked |
| D-32 | Best-seller and featured merchandising | "Best sellers" appears only when recorded sales exist over a configurable window (default 30 days) with at least 5 units sold; otherwise a manually curated "Featured" section is shown. | O | Proposed | Phase 07 | BR-12 | | | |
| D-33 | Late payment after reservation release | Exception queue; manager checks availability; owner authorizes re-reservation if available, otherwise refund via approved process. | O | Proposed | Phase 09 | BR-09, BR-24 | | | |

## E. Payments

| ID | Decision | Proposed development default | Approver | Status | Needed by | Affects | Approved by | Date | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D-34 | Payment provider selection | ABA PayWay as first candidate, Bakong as alternative. Development uses a provider-neutral adapter and a mock gateway only. | O | Approved | Phase 10 | BR-22, BR-23 | Owner | 2026-12-16 | Approved value: ABA PayWay KHQR, built from its official documentation ([payment-provider.md](../integrations/payment-provider.md)); Bakong not built. Owner's written answer "ABA PayWay (Recommended)", development chat, recorded in [phase-10.md](../phase-status/phase-10.md#2-owner-decisions) |
| D-35 | Merchant eligibility, contract, sandbox and production credentials | None available. No real or fake credentials in the repository. Sandbox tests are NOT RUN until credentials exist. Phase 10 (16 December 2026): owner answered "Not yet (Recommended)"; sandbox registration is at sandbox.payway.com.kh and the sandbox gate is BLOCKED ([phase-10.md](../phase-status/phase-10.md#6-sandbox-gate)). | P, O | **Blocked** | Phase 10 (sandbox), Phase 17 (live) | BR-23, BR-26 | | | |
| D-36 | Provider fees, settlement schedule and settlement account currency | Unknown. Reconciliation designed to import a statement in a configurable format. | P, O, A | **Blocked** | Phase 14 (format), Phase 17 | BR-25 | | | |
| D-37 | Provider refund capability | Unknown. Refund adapter returns "unsupported" and routes to the manual refund workflow until verified from official documentation. Phase 10 (16 December 2026): PayWay documents a refund API (full or partial, 30 days, RSA-encrypted request). Owner answered "Keep refunds manual (Recommended)"; the adapter reports refunds unsupported and KHQR refunds are recorded manually by the owner with evidence. Stays Blocked until a refund policy is approved and verified in the sandbox. | P | **Blocked** | Phase 10, Phase 13 | BR-26 | | | |
| D-38 | Static QR manual fallback | Disabled. | O | Proposed | Phase 10 | BR-22 | | | |

## F. Privacy, operations and scope

| ID | Decision | Proposed development default | Approver | Status | Needed by | Affects | Approved by | Date | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D-39 | Data retention, deletion and privacy | Financial and order records retained (period pending accountant/legal advice); account deletion anonymizes personal fields but keeps financial records; application logs kept 90 days with redaction; full IMEI visible only to permitted staff. Applicable Cambodian legal requirements need legal review. | O, L, A | **Blocked** | Phase 04 (design), Phase 17 (launch) | BR-05, BR-07, NFR-05 | | | |
| D-40 | Notification channels | In-app notifications on; email via development console backend; Telegram disabled until a bot token and an approved staff recipient are configured server-side. | O | Proposed | Phase 12 | BR-16 | | | |
| D-41 | Performance test pages and profile | Pages: home, shop, product detail, cart. Profile: Lighthouse mobile default emulation, recorded per run. Field data not available before launch. | O, T | Proposed | Phase 02, Phase 15 | NFR-03 | | | |
| D-42 | Backup frequency, retention and recovery targets | Daily encrypted database backup, 30-day retention, proposed RPO 24 h and RTO 4 h; restore drill before launch. | O, T | Proposed | Phase 16, Phase 17 | NFR-05, NFR-06 | | | |
| D-43 | UAT participants and sign-off authority | Owner signs off; manager, one cashier and one stock keeper execute scripts; accountant reviews reports. | O | Proposed | Phase 16 | All V1 | | | |
| D-44 | V2 scope, order and budget | Not approved. All V2 features (BR-29, BR-30, V2 parts of BR-13, BR-18, BR-21, BR-22) are excluded from V1 and disabled by default. | O | **Blocked** | Before Phase 18 | BR-29, BR-30 | | | |
| D-45 | Multi-branch inventory and offline POS | Excluded from V1. POS blocks sales when offline. | O | Proposed | Phase 22 (if ever) | NFR-06, BR-01 | | | |

## G. Project and technical

| ID | Decision | Proposed development default | Approver | Status | Needed by | Affects | Approved by | Date | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D-46 | Disposition of the existing development build | The repository already contains a working development build that predates this phase sequence and diverges from the NFR-04 structure and stack (see [phase-00 report](../phase-status/phase-00.md#existing-repository-findings)). Proposed: keep it as a reference baseline, carry it through Phase 01 as a gap analysis, then decide in Phase 03 whether to restructure it in place or re-scaffold and port proven services and tests. No code is deleted without approval. | O, T | Approved | Before Phase 01 | NFR-04, all V1 | Owner (no technical lead designated) | 2026-12-14 | Approved value: keep and evolve the existing build in place, no re-scaffold ([ADR-0010](../architecture/adr/ADR-0010-evolve-existing-build.md)). Owner's written answer "Yes, start Phase 03" to "Start Phase 03 as a check of what already exists?", development chat, recorded in [phase-03.md](../phase-status/phase-03.md#2-owner-decisions) |
| D-47 | Version control and review workflow | Initialize Git, commit the current state as an unmodified baseline, then work on one branch per phase with review before merge. | O, T | Approved | Before Phase 01 | NFR-04, NFR-06 | Owner (no technical lead designated) | 2026-12-14 | Owner's written answer "Yes, commit baseline", development chat, recorded in [phase-03.md](../phase-status/phase-03.md#2-owner-decisions). Baseline commit `523beff` on `main`; Phase 03 on `phase/03-foundation`; workflow in [development.md](../development.md#7-git-workflow) |

---

## Decisions by blocking status

**Blocked (7):** D-15 tax, D-16 receipt/invoice legal format, D-35 merchant credentials, D-36 fees/settlement, D-37 refund capability, D-39 retention/privacy, D-44 V2 scope.

**Needed before Phase 01 (4):** D-05 locations/registers, D-25 custody transfer point, D-46 existing build (approved 2026-12-14), D-47 version control (approved 2026-12-14). Phase 01 can proceed on the proposed defaults and must state them as assumptions.

**Launch-blocking until approved:** every decision. Phase 17's go-live checklist must show all 47 as Approved, or record an explicit owner waiver for any that are not.
