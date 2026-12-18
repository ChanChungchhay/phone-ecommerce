# SMCS stakeholders, RACI and permission matrix

**Phase:** 00 — Business analysis
**Source:** BRD BR-02 role table, BR-05, BR-17–28
**Status:** Proposed defaults. The owner has not approved this matrix (BRD section 02 acceptance requires approval). Thresholds marked *proposed* come from [decision-register.md](decision-register.md) D-06; the D-07 discount limits are approved (note 3).

## 1 Stakeholder map

| Stakeholder | Type | Interest | Influence | Uses | V1 involvement |
| --- | --- | --- | --- | --- | --- |
| Owner | Internal, decision maker | Revenue, stock and cash integrity, brand, compliance | Highest: approves scope, policies, roles, live payments | Admin console, reports, POS if needed | Approver for all policies and UAT sign-off |
| Manager | Internal | Daily operations, staff supervision, exceptions | High within delegated limits | Admin console, POS | Operates catalog, orders, reconciliation; UAT participant |
| Cashier | Internal | Fast, correct sales and pickups | Low | POS | Sales, cash shift, pickup; UAT participant |
| Stock keeper | Internal | Accurate receiving, counts, device records | Low | Admin inventory screens, scanner | Receiving, inspection, counts; UAT participant |
| Customer | External | Clear prices, availability, trustworthy payment, warranty | Indirect (conversion, complaints) | Storefront | Synthetic test customers in UAT |
| Technician | Internal, V2 | Repair tickets and inspection records | Low | V2 repair module | None in V1 |
| Accountant / tax advisor | External advisor | Tax, invoice format, COGS, currency, retention | High on accounting decisions | Reports, exports | Consulted on D-11, D-13, D-15–D-19, D-39 |
| Payment provider (PayWay proposed, Bakong alternative) | External | Merchant contract, API use, settlement | High on payment capability | Provider portal, API | Merchant eligibility, sandbox access, contract verification |
| Courier(s) | External | Parcel handover, COD collection, remittance | Medium | Shipment records (indirect) | COD remittance evidence |
| Development / operations team | Internal or contracted | Correct, secure, maintainable system | Medium on technical decisions | All, plus infrastructure | Build, test, deploy, runbooks |

## 2 RACI for business activities

R = responsible (does the work), A = accountable (approves, one per row), C = consulted, I = informed. "System" activities are automated; the A column names who owns exceptions.

| # | Activity | Owner | Manager | Cashier | Stock keeper | Customer | Accountant | Provider / courier | Dev / ops |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Approve BRD, scope and business policies | A, R | C | I | I | — | C | C | C |
| 2 | Assign roles and permissions | A, R | C | I | I | — | — | — | I |
| 3 | Create and edit catalog (products, variants, specs, media, compatibility) | A | R | — | C | — | — | — | — |
| 4 | Publish or archive products | A | R | — | — | I | — | — | — |
| 5 | Change selling prices | A | R (if delegated) | I | — | I | C | — | — |
| 6 | Create purchase orders | A | R | — | C | — | — | C (supplier) | — |
| 7 | Receive goods, capture identifiers, inspect units | I | A | — | R | — | — | — | — |
| 8 | Stock count | I | A | — | R | — | — | — | — |
| 9 | Stock adjustment (request and approval) | A (above threshold) | A (within threshold) / R | — | R (request) | — | C | — | — |
| 10 | Open and close cash shift | I | A | R | — | — | — | — | — |
| 11 | POS sale (cash or KHQR) | I | A | R | — | I | — | — | — |
| 12 | Discount at POS | A (above manager limit) | A (within limit) | R (request / within limit) | — | I | — | — | — |
| 13 | Process, pack and dispatch online orders | I | A | — | R | I | — | C (courier) | — |
| 14 | Pickup handover under original order | I | A | R | C | I | — | — | — |
| 15 | KHQR payment verification | I | I | I | — | I | — | C (provider) | R (system), A owner for exceptions |
| 16 | Payment exception resolution (late, mismatch, duplicate) | A | R | I | — | I | C | C (provider) | C |
| 17 | COD collection and courier remittance record | A | R | — | — | I | C | R (courier) | — |
| 18 | Return receipt and inspection | I | A | R (receive) | R (inspect) | R (request) | — | — | — |
| 19 | Refund approval and execution | A (above threshold) | A (within threshold) / R | R (request only) | — | I | C | C (provider) | — |
| 20 | Daily reconciliation (cash, provider, COD) | A | R | C | — | — | C | C | — |
| 21 | Reports and exports | A | R | — | — | — | C | — | — |
| 22 | Store settings (fees, holds, exchange rate, receipt details) | A, R | C | — | — | — | C | — | I |
| 23 | Content, banners and policy pages | A | R | — | — | I | — | — | — |
| 24 | Warranty look-up | I | A | R | C | R (own view) | — | — | — |
| 25 | Release, deployment and live-payment activation | A | I | I | I | — | — | C (provider) | R |
| 26 | Backups and restore drills | A | I | — | — | — | — | — | R |
| 27 | UAT execution and sign-off | A | R | R | R | — | C | C | R (support) |

## 3 Permission matrix (default proposal)

Legend: **Y** allowed by default · **L** allowed within a limit or scope (see notes) · **D** denied by default, owner may delegate · **N** never for this role · **Own** only the user's own records.

Permission keys are proposals for Phase 04 implementation. Every key is enforced server-side; hiding UI is not authorization.

| Area | Capability | Permission key | Owner | Manager | Cashier | Stock keeper | Customer |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Product editing | Create/edit products, variants, specs, media, compatibility | `catalog.edit` | Y | Y | N | D | N |
| | Publish/archive products | `catalog.publish` | Y | Y | N | N | N |
| | Change selling price | `pricing.change` | Y | D | N | N | N |
| | View cost price | `catalog.view_cost` | Y | Y | N | D | N |
| Purchases | Manage suppliers | `purchasing.suppliers` | Y | Y | N | D | N |
| | Create/edit purchase orders | `purchasing.create_po` | Y | Y | N | D | N |
| | Receive goods and capture identifiers | `purchasing.receive` | Y | Y | N | Y | N |
| Stock counts | Enter stock counts | `inventory.count` | Y | Y | N | Y | N |
| | Request stock adjustment | `inventory.adjust_request` | Y | Y | N | Y | N |
| | Approve stock adjustment | `inventory.adjust_approve` | Y | L¹ | N | N | N |
| | Inspect units, quarantine, release from quarantine | `inventory.inspect` | Y | Y | N | Y | N |
| | View full IMEI/serial | `devices.view_identifier` | Y | Y | L² | Y | N |
| POS | Open/close own cash shift | `pos.shift` | Y | Y | Y | N | N |
| | Create POS sale | `pos.sell` | Y | Y | Y | N | N |
| | Apply discount | `pos.discount` | Y | L³ | L³ | N | N |
| | Override discount limit / approve other user's discount | `pos.discount_approve` | Y | L³ | N | N | N |
| | Review shift discrepancy | `pos.shift_review` | Y | Y | N | N | N |
| Order fulfillment | View all orders | `orders.view` | Y | Y | L⁴ | L⁴ | Own |
| | Process, pack, allocate units, dispatch | `orders.fulfill` | Y | Y | N | Y | N |
| | Pickup handover | `orders.pickup_handover` | Y | Y | Y | N | N |
| | Cancel order before fulfillment | `orders.cancel` | Y | Y | L⁵ | N | L⁵ |
| Payment confirmation | Capture cash at POS / pickup | `payments.cash_capture` | Y | Y | Y | N | N |
| | Record COD collection and courier remittance | `payments.cod_record` | Y | Y | N | N | N |
| | Resolve payment exceptions | `payments.exception_resolve` | Y | Y | N | N | N |
| | Manual payment confirmation with bank evidence | `payments.manual_confirm` | Y | N | N | N | N |
| | KHQR "paid" status | — | System only, after provider verification. No human role can set it. | | | | |
| Refunds and returns | Receive return request | `returns.receive` | Y | Y | Y | N | Own (request) |
| | Inspect returned unit and set disposition | `returns.inspect` | Y | Y | N | Y | N |
| | Request refund | `refunds.request` | Y | Y | Y | N | N |
| | Approve refund | `refunds.approve` | Y | L¹ | N | N | N |
| | Execute cash refund from register | `refunds.execute_cash` | Y | Y | L⁶ | N | N |
| | Execute provider or manual bank refund | `refunds.execute_provider` | Y | D | N | N | N |
| Exports | Export sales and stock CSV | `exports.operational` | Y | Y | N | N | N |
| | Export customer personal data | `exports.customer_pii` | Y | N | N | N | N |
| Cost and profit | View COGS, gross profit, margin | `reports.profit` | Y | Y | N | N | N |
| | View sales reports (no cost) | `reports.sales` | Y | Y | N | N | N |
| | View own shift summary | `reports.own_shift` | Y | Y | Y | N | N |
| Customers | View customer profile and addresses | `customers.view` | Y | Y | L⁷ | N | Own |
| Settings | Store info, receipt details, banners, policy content | `settings.store` | Y | D | N | N | N |
| | Delivery zones, fees, hold durations, COD rules | `settings.commerce` | Y | D | N | N | N |
| | Exchange rate and currency settings | `settings.currency` | Y | N | N | N | N |
| | Payment provider configuration | `settings.payment` | Y | N | N | N | N |
| Role assignment | Create staff accounts and assign non-owner roles | `roles.assign` | Y | D⁸ | N | N | N |
| | Grant or revoke owner role | `roles.owner` | Y | N | N | N | N |
| Audit | View audit log | `audit.view` | Y | D | N | N | N |
| Warranty | Look up warranty by IMEI/serial/order | `warranty.lookup` | Y | Y | Y | Y | Own |

Notes:

1. Manager approval up to the delegated threshold (D-06 proposed: refunds up to USD 100 equivalent per order; adjustments of quantity-tracked items only). Serialized-unit adjustments and anything above threshold need the owner.
2. Cashier allocates a unit by scanning its identifier. The POS confirms the match and displays a masked identifier. Full identifier display is limited to the unit in the current transaction.
3. Discount limits from D-07, approved 16 December 2026 with a change: cashier none; manager up to 10% of the sale subtotal; owner unlimited. Every discount needs a reason and is audited.
4. Cashier sees orders relevant to a pickup look-up; stock keeper sees orders in the fulfillment queue. Neither gets bulk customer browsing.
5. Customer may cancel own order before Processing; cashier may cancel a POS order before completion. Paid cancellations always create a refund requirement (BR-20).
6. Cashier pays out an already-approved cash refund from their open shift; the payout is recorded as a cash movement.
7. Cashier sees name and phone of the customer attached to the current sale or pickup only.
8. If delegated, a manager may create cashier and stock keeper accounts only, and never grant permissions they lack.

## 4 Separation-of-duties rules

| Rule | Enforcement |
| --- | --- |
| A user cannot approve their own stock adjustment, refund or discount override. | Server-side check: requester ≠ approver. |
| A user cannot grant a permission they do not hold. | Permission service validates every grant. |
| The last active owner cannot be removed, demoted or deactivated. | Service guard and test. |
| Paid status for KHQR is set only by verified provider events or reconciliation, never by a staff click. | No API accepts a client "paid" claim. Manual confirmation is a separate, owner-only, evidence-backed exception record. |
| Cash refunds paid from a shift are recorded against that shift and reconciled at close. | Cash movement record linked to refund. |
| Exports of personal data are owner-only and audited. | Permission key plus audit event. |

## 5 Exception approval

| Exception | Raised by | First approver | Escalates to | Evidence required |
| --- | --- | --- | --- | --- |
| POS discount above cashier limit | Cashier | Manager (≤ manager limit) | Owner | Reason |
| Stock adjustment / count discrepancy | Stock keeper | Manager (quantity items within threshold) | Owner (serialized or above threshold) | Count sheet or reason, before/after |
| Release of quarantined/damaged unit to sellable | Stock keeper | Manager | Owner if a used-device grade changes | Inspection record |
| Cash shift discrepancy | System at shift close | Manager | Owner above tolerance (D-08) | Count, explanation |
| Payment exception (late, mismatch, duplicate, unknown) | System | Manager (classify, contact customer) | Owner (re-reserve stock, refund, manual confirm) | Provider reference, statement or bank evidence |
| Manual payment confirmation (provider status unavailable) | Manager | Owner only | — | Independent bank/provider evidence; never a customer screenshot |
| Refund above manager threshold, or any provider/bank refund | Manager | Owner | — | Return inspection or cancellation record, payment reference |
| Return outside policy window | Cashier / manager | Owner | — | Reason |
| Warranty exception | Manager | Owner | — | Device record, reason |
| Re-reserving stock for a late payment | Manager | Owner | — | Availability check, payment verification |
| Data export containing personal data | Owner | — | — | Purpose recorded in audit |

## 6 Object-level rules

- Customers access only their own profile, addresses, cart, wishlist, orders, receipts and warranty records. Requests for other customers' objects return 404.
- Public product and availability views never include cost, supplier, full IMEI/serial or internal stock notes.
- Staff see personal data only where their task needs it (BR-05). Look-ups by staff of customer records are audited.
- A technician (V2) sees only assigned repair tickets and the inspection records attached to them.
- Audit and stock movement records are append-only for every role, including owner.
