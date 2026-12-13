# SMCS state machines

**Phase:** 01 — Architecture
**Status:** Proposed. Resolves Q-01 and Q-02 from [requirements.md](../business/requirements.md) by keeping the order, payment and fulfillment lifecycles separate (ADR-0008). Permission keys come from [role-matrix.md](../business/role-matrix.md). Transaction IDs (T01…) refer to [transactions.md](transactions.md).

## 0 Conventions

- Every transition is a named command in the owning module. No code sets a status column directly.
- Each transition row lists **actor** (permission key or `system`), **guard** (checked on locked rows), **effects** (in the same transaction) and the **error** returned when the guard fails.
- A command whose start state is not listed returns `409 INVALID_TRANSITION` with `{current_state, allowed_actions}`. A stale `version` returns `409 CONFLICT`. Missing permission returns `403 FORBIDDEN` (or `404 NOT_FOUND` when the caller may not know the object exists).
- Repeating a command that already reached its target state with the same idempotency key replays the result; with a new key it returns `409 INVALID_TRANSITION`.
- Every transition writes a history row (`orders_order_status_history`, `fulfillment_event`, audit event for staff actions).
- State lists are enforced by CHECK constraints ([data-model.md](data-model.md)); transition tables are tested table-driven: every (state, command) pair, allowed or not.

## 1 Order

The order is the commercial agreement. It does not encode payment or shipping detail; those live in §2 and §6 and are mirrored on the order (`payment_status`, `fulfillment_status`) for queries only.

### 1.1 States

| State | Meaning | Stock |
| --- | --- | --- |
| `PENDING` | Placed with an online payment still required (KHQR) | Reserved with a hold expiry |
| `CONFIRMED` | Store accepted: paid, or COD/pay-at-pickup accepted | Reserved, no expiry for paid; policy hold for unpaid pickup |
| `IN_FULFILLMENT` | Staff working on it, or goods have left the store | Reserved / allocated, or deducted after dispatch |
| `COMPLETED` | Goods handed over and fully paid | Deducted |
| `CANCELLED` | Will not be fulfilled | Released or returned |

```mermaid
stateDiagram-v2
    [*] --> PENDING: checkout (KHQR) / POS reserve for QR
    [*] --> CONFIRMED: checkout (COD, pay at pickup)
    [*] --> COMPLETED: POS cash sale (T06)
    PENDING --> CONFIRMED: payment captured
    PENDING --> CANCELLED: cancel / hold expired
    CONFIRMED --> IN_FULFILLMENT: fulfillment started
    CONFIRMED --> COMPLETED: POS handover after payment
    CONFIRMED --> CANCELLED: cancel
    IN_FULFILLMENT --> COMPLETED: handed over and paid
    IN_FULFILLMENT --> CANCELLED: cancel before dispatch / returned to store / lost
    CANCELLED --> CONFIRMED: reinstate after late payment (owner)
    COMPLETED --> [*]
```

### 1.2 Transitions

| # | From → To | Command | Actor | Guard | Effects | Error |
| --- | --- | --- | --- | --- | --- | --- |
| O1 | — → `PENDING` | `checkout` (KHQR), `create_pos_order(RESERVE_FOR_QR)` | customer; `pos.sell` | quote valid; all lines reservable | reserve with hold; intent `UNPAID`; fulfillment `NOT_STARTED` (T01, T07) | `409 OUT_OF_STOCK`, `409 PRICE_CHANGED`, `422 VALIDATION_FAILED` |
| O2 | — → `CONFIRMED` | `checkout` (COD, PAY_AT_PICKUP) | customer | as O1; COD zone eligible and ≤ COD limit; pickup enabled | reserve (hold `COD` without expiry or `PICKUP_HOLD`); intent `UNPAID` | as O1, `422 COD_NOT_AVAILABLE` |
| O3 | — → `COMPLETED` | `complete_cash_sale` | `pos.sell` + open shift | tendered ≥ total; units sellable | T06 | `409 OUT_OF_STOCK`, `422 INSUFFICIENT_TENDER`, `409 SHIFT_NOT_OPEN` |
| O4 | `PENDING` → `CONFIRMED` | `confirm` (sync on `payments.captured`) | system | intent `PAID`; reservations `ACTIVE` | reservation hold → `PAID`, no expiry; `orders.confirmed` | if reservations not active: stays/turns `CANCELLED` and `LATE_PAYMENT` exception (§13) |
| O5 | `PENDING` → `CANCELLED` | `cancel` | customer (own order), `orders.cancel`, system (expiry T05) | no attempt in `PENDING`/`UNKNOWN`/`PENDING_REVIEW` after a fresh status query; for expiry, provider status final-unpaid | release reservations; intent `VOIDED`/`EXPIRED`; open attempts cancelled | `409 PAYMENT_PENDING` |
| O6 | `CONFIRMED` → `IN_FULFILLMENT` | sync on fulfillment `start_processing` | system | fulfillment left `NOT_STARTED` | mirror | — |
| O7 | `CONFIRMED` → `COMPLETED` | sync on fulfillment `HANDED_OVER` (POS QR, T08) | system | intent `PAID`; fulfillment `HANDED_OVER` | receipt issued; `orders.completed` | — |
| O8 | `CONFIRMED` → `CANCELLED` | `cancel` | customer (own, fulfillment `NOT_STARTED`, unpaid); `orders.cancel` | fulfillment pre-dispatch | release; allocations cancelled; if captured > 0 → refund `REQUESTED` | `409 INVALID_TRANSITION` |
| O9 | `IN_FULFILLMENT` → `COMPLETED` | `complete` (sync on fulfillment handover or on capture) | system | fulfillment ∈ {`DELIVERED`, `PICKED_UP`, `HANDED_OVER`} **and** intent `PAID` | receipt; `orders.completed` | — (waits for the other condition) |
| O10 | `IN_FULFILLMENT` → `CANCELLED` | `cancel` | `orders.cancel` | fulfillment ∈ {`PROCESSING`, `PACKED`, `READY_FOR_PICKUP`} | as O8 | `409 INVALID_TRANSITION` once `SHIPPED` (use failed delivery / return) |
| O11 | `IN_FULFILLMENT` → `CANCELLED` | sync on fulfillment `RETURNED_TO_STORE` or `LOST` | system / `payments.exception_resolve` for lost | goods back or written off | refund `REQUESTED` if captured; COD nothing captured | — |
| O12 | `CANCELLED` → `CONFIRMED` | `reinstate` (T22) | `payments.manual_confirm` (owner) | cancel reason `HOLD_EXPIRED`; intent `PAID`; open `LATE_PAYMENT` exception; stock reservable now | new reservations (hold `PAID`); exception `RESOLVED` | `409 OUT_OF_STOCK` (resolve by refund instead) |

`COMPLETED` is terminal. Returns and refunds after completion are separate records (§7, §11); the order stays `COMPLETED` and the customer label is derived (§1.3).

### 1.3 Customer-facing labels

Customers see one label derived from the three lifecycles, evaluated top to bottom (first match wins). Translation keys live in `frontend/packages/i18n`; Khmer wording is reviewed by a native speaker before launch.

| # | Condition | Label (en) | i18n key |
| --- | --- | --- | --- |
| 1 | open `LATE_PAYMENT` exception | Payment received after the time limit — we will contact you | `order.label.late_payment` |
| 2 | `CANCELLED` and refund requested/approved/processing | Cancelled — refund in progress | `order.label.cancelled_refunding` |
| 3 | `CANCELLED` and refund succeeded | Cancelled — refunded | `order.label.cancelled_refunded` |
| 4 | `CANCELLED`, reason `HOLD_EXPIRED` | Cancelled — payment time expired | `order.label.expired` |
| 5 | `CANCELLED` | Cancelled | `order.label.cancelled` |
| 6 | `PENDING`, intent `PENDING_REVIEW` | Checking your payment | `order.label.payment_review` |
| 7 | `PENDING` | Awaiting payment | `order.label.awaiting_payment` |
| 8 | `CONFIRMED` | Order confirmed | `order.label.confirmed` |
| 9 | fulfillment `PROCESSING` or `PACKED` | Preparing your order | `order.label.preparing` |
| 10 | fulfillment `READY_FOR_PICKUP` | Ready for pickup | `order.label.ready_for_pickup` |
| 11 | fulfillment `SHIPPED` | Out for delivery | `order.label.shipped` |
| 12 | fulfillment `DELIVERY_FAILED`, `RETURNING`, `LOST` | Delivery problem — we will contact you | `order.label.delivery_issue` |
| 13 | fulfillment `DELIVERED`, intent not `PAID` | Delivered — payment being confirmed | `order.label.delivered_unconfirmed` |
| 14 | `COMPLETED`, open return | Return in progress | `order.label.return_in_progress` |
| 15 | `COMPLETED`, intent `REFUNDED` | Refunded | `order.label.refunded` |
| 16 | `COMPLETED`, intent `PARTIALLY_REFUNDED` | Partially refunded | `order.label.partially_refunded` |
| 17 | `COMPLETED` | Completed | `order.label.completed` |

Staff screens show the three raw statuses side by side.

## 2 Fulfillment

Custody leaves the store at `SHIPPED` (D-25): stock is deducted at dispatch for delivery and at handover for pickup and counter.

```mermaid
stateDiagram-v2
    [*] --> NOT_STARTED
    NOT_STARTED --> PROCESSING: start_processing
    NOT_STARTED --> HANDED_OVER: POS counter handover
    PROCESSING --> PACKED: pack
    PACKED --> READY_FOR_PICKUP: mark_ready (pickup)
    PACKED --> SHIPPED: dispatch (delivery)
    READY_FOR_PICKUP --> PICKED_UP: pickup handover
    SHIPPED --> DELIVERED: mark_delivered
    SHIPPED --> DELIVERY_FAILED: mark_delivery_failed
    DELIVERY_FAILED --> SHIPPED: re-dispatch
    DELIVERY_FAILED --> RETURNING: mark_returning
    RETURNING --> RETURNED_TO_STORE: mark_returned_to_store
    SHIPPED --> LOST: mark_lost
    DELIVERY_FAILED --> LOST: mark_lost
    RETURNING --> LOST: mark_lost
    NOT_STARTED --> CANCELLED: order cancelled
    PROCESSING --> CANCELLED: order cancelled
    PACKED --> CANCELLED: order cancelled
    READY_FOR_PICKUP --> CANCELLED: order cancelled / pickup hold expired
```

| # | From → To | Command | Actor | Guard | Effects |
| --- | --- | --- | --- | --- | --- |
| F1 | `NOT_STARTED` → `PROCESSING` | `start_processing` | `orders.fulfill` | order `CONFIRMED`; method `DELIVERY` or `PICKUP` | order → `IN_FULFILLMENT` |
| F2 | `PROCESSING` → `PACKED` | `pack` | `orders.fulfill` | every serialized line fully allocated (T10); quantity lines picked | — |
| F3 | `PACKED` → `READY_FOR_PICKUP` | `mark_ready` | `orders.fulfill` | method `PICKUP` | `pickup_hold_expires_at` = now + policy (D-22) if unpaid; notification with pickup code |
| F4 | `PACKED` → `SHIPPED` | `dispatch` | `orders.fulfill` | method `DELIVERY`; courier given; for non-COD, intent `PAID` | T11: on-hand and reserved −; units `SHIPPED`; cost snapshots |
| F5 | `SHIPPED` → `DELIVERED` | `mark_delivered` | `orders.fulfill` | — | T12: units `SOLD`; order completes if paid |
| F6 | `SHIPPED` → `DELIVERY_FAILED` | `mark_delivery_failed` | `orders.fulfill` | reason given | staff notification |
| F7 | `DELIVERY_FAILED` → `SHIPPED` | `dispatch` (re-attempt) | `orders.fulfill` | attempt count ≤ policy | no stock change |
| F8 | `DELIVERY_FAILED` → `RETURNING` | `mark_returning` | `orders.fulfill` | — | — |
| F9 | `RETURNING` → `RETURNED_TO_STORE` | `mark_returned_to_store` | `returns.receive` | scanned identifiers match the dispatched units | units → `RETURNED_INSPECTION`, inspection + (return origin `FAILED_DELIVERY`); order → `CANCELLED` |
| F10 | `SHIPPED`, `DELIVERY_FAILED`, `RETURNING` → `LOST` | `mark_lost` | `payments.manual_confirm` (owner) | reason and courier reference | units `LOST`; audit; order → `CANCELLED` (refund if captured; COD courier claim tracked as exception) |
| F11 | `READY_FOR_PICKUP` → `PICKED_UP` | `hand_over_pickup` | `orders.pickup_handover` (+ `payments.cash_capture` if collecting) | pickup code and customer verification match; scanned identifiers = allocated units; intent `PAID` after optional collection in the same transaction | T09 |
| F12 | `NOT_STARTED` → `HANDED_OVER` | `hand_over_counter` | `pos.sell` | channel POS; intent `PAID` | T06 / T08 |
| F13 | pre-dispatch → `CANCELLED` | sync on order cancel | system | state ∈ {`NOT_STARTED`, `PROCESSING`, `PACKED`, `READY_FOR_PICKUP`} | allocations cancelled |
| F14 | `READY_FOR_PICKUP` → `CANCELLED` | `expire_pickup_holds` job | system | unpaid; hold expired; no open payment attempt | order cancelled (reason `PICKUP_NOT_COLLECTED`); stock released |

Terminal: `DELIVERED`, `PICKED_UP`, `HANDED_OVER`, `RETURNED_TO_STORE`, `LOST`, `CANCELLED`. A delivered unit that comes back later is a return (§11), not a fulfillment transition.

## 3 Reservation and allocation

### 3.1 Reservation

```mermaid
stateDiagram-v2
    [*] --> ACTIVE: reserve
    ACTIVE --> ACTIVE: extend / hold changed to PAID
    ACTIVE --> FULFILLED: dispatch / handover
    ACTIVE --> RELEASED: cancel
    ACTIVE --> EXPIRED: expiry job
```

| From → To | Command | Actor | Guard | Bucket effect |
| --- | --- | --- | --- | --- |
| — → `ACTIVE` | `reserve` | checkout, POS | available ≥ qty on the locked balance; unit-specific: unit `AVAILABLE` | reserved + qty (`RESERVE`) |
| `ACTIVE` → `ACTIVE` | `extend` | system (T02, T05) | extended_count < policy max; new expiry ≤ policy ceiling | none |
| `ACTIVE` → `ACTIVE` | `set_paid_hold` | system (T03) | intent `PAID` | none; `expires_at` NULL |
| `ACTIVE` → `FULFILLED` | `fulfill` | fulfillment, POS | allocations complete for serialized lines | on-hand − qty, reserved − qty (`FULFILL_DISPATCH` / `FULFILL_HANDOVER`) |
| `ACTIVE` → `RELEASED` | `release` | order cancel | — | reserved − qty (`RELEASE`) |
| `ACTIVE` → `EXPIRED` | `expire` | system (T05) | `expires_at` ≤ now; intent not `PAID`; provider status final-unpaid or no attempt | reserved − qty (`EXPIRE`) |

### 3.2 Allocation

| From → To | Command | Guard | Unit effect |
| --- | --- | --- | --- |
| — → `ALLOCATED` | `allocate` (T10) | reservation `ACTIVE`; unit `AVAILABLE` (or `RESERVED` for this reservation), same variant and location; open allocations < reservation qty | unit → `ALLOCATED` |
| `ALLOCATED` → `CANCELLED` | `deallocate`, order cancel | fulfillment pre-dispatch | unit → `AVAILABLE` (or back to `RESERVED`) |
| `ALLOCATED` → `DISPATCHED` | dispatch (T11) | — | unit → `SHIPPED` |
| `ALLOCATED` → `HANDED_OVER` | pickup / POS handover (T08, T09) | scanned identifier = unit | unit → `SOLD` |
| `DISPATCHED` → `HANDED_OVER` | mark delivered (T12) | — | unit → `SOLD` |
| `DISPATCHED` → `RETURNED` | returned to store (F9) | — | unit → `RETURNED_INSPECTION` |
| `HANDED_OVER` → `RETURNED` | return received (T16) | — | unit → `RETURNED_INSPECTION` |

## 4 Inventory unit

A unit is one serialized device. Its status always agrees with exactly one balance bucket, or with "outside the store".

| Status | Bucket / custody | Sellable |
| --- | --- | --- |
| `IN_INSPECTION` | `inspection` | no |
| `QUARANTINED` | `quarantine` | no |
| `AVAILABLE` | `on_hand_sellable` (not reserved) | yes |
| `RESERVED` | `on_hand_sellable` (counted in `reserved`) | no |
| `ALLOCATED` | `on_hand_sellable` (counted in `reserved`) | no |
| `SHIPPED` | outside the store, with the courier | no |
| `SOLD` | with the customer | no |
| `RETURNED_INSPECTION` | `inspection` | no |
| `DAMAGED` | `damaged` | no |
| `LOST` | none (missing) | no |
| `WRITTEN_OFF` | none | no |

```mermaid
stateDiagram-v2
    [*] --> AVAILABLE: receipt accepted
    [*] --> IN_INSPECTION: receipt to inspection (used)
    [*] --> QUARANTINED: receipt quarantined
    IN_INSPECTION --> AVAILABLE: inspection pass
    IN_INSPECTION --> QUARANTINED: inspection fail
    IN_INSPECTION --> DAMAGED: damaged
    QUARANTINED --> AVAILABLE: release (manager)
    QUARANTINED --> DAMAGED: damaged
    QUARANTINED --> WRITTEN_OFF: write off
    AVAILABLE --> RESERVED: unit-specific reserve
    RESERVED --> AVAILABLE: release / expire
    AVAILABLE --> ALLOCATED: allocate
    RESERVED --> ALLOCATED: allocate
    ALLOCATED --> AVAILABLE: deallocate / cancel
    ALLOCATED --> SHIPPED: dispatch
    ALLOCATED --> SOLD: pickup / POS handover
    AVAILABLE --> SOLD: POS cash sale
    SHIPPED --> SOLD: delivered
    SHIPPED --> RETURNED_INSPECTION: returned to store
    SHIPPED --> LOST: lost in transit
    SOLD --> RETURNED_INSPECTION: return received
    RETURNED_INSPECTION --> AVAILABLE: restock
    RETURNED_INSPECTION --> QUARANTINED: quarantine
    RETURNED_INSPECTION --> DAMAGED: damaged
    RETURNED_INSPECTION --> SOLD: return rejected, given back
    AVAILABLE --> QUARANTINED: quarantine
    AVAILABLE --> DAMAGED: damaged
    AVAILABLE --> LOST: missing in count (approved)
    LOST --> AVAILABLE: found (approved)
    DAMAGED --> WRITTEN_OFF: write off
```

| From → To | Command | Actor | Guard | Movement (bucket deltas) |
| --- | --- | --- | --- | --- |
| — → `AVAILABLE` | `receive` | `purchasing.receive` | identifiers unique, IMEI Luhn-valid; new devices only | `RECEIPT_ACCEPT` (on-hand +1) |
| — → `IN_INSPECTION` | `receive` | `purchasing.receive` | used devices always; new optional | `RECEIPT_INSPECTION` (inspection +1) |
| — → `QUARANTINED` | `receive` | `purchasing.receive` | reason | `RECEIPT_QUARANTINE` (quarantine +1) |
| `IN_INSPECTION` → `AVAILABLE` | `record_inspection` PASS | `inventory.inspect` | used: grade, battery health (or explicit unknown) and checklist complete; at least one photo for UNIT listings | `INSPECTION_PASS` (inspection −1, on-hand +1) |
| `IN_INSPECTION` → `QUARANTINED` | `record_inspection` FAIL | `inventory.inspect` | reason | `INSPECTION_FAIL` (inspection −1, quarantine +1) |
| `IN_INSPECTION`, `QUARANTINED`, `RETURNED_INSPECTION`, `AVAILABLE` → `DAMAGED` | `mark_damaged` | `inventory.adjust_approve` | reason; `AVAILABLE` only if not reserved | `DAMAGE` (source bucket −1, damaged +1) |
| `QUARANTINED` → `AVAILABLE` | `release_quarantine` | `inventory.adjust_approve` | passing inspection recorded | `QUARANTINE_RELEASE` (quarantine −1, on-hand +1) |
| `AVAILABLE` → `QUARANTINED` | `quarantine` | `inventory.adjust_request` | not reserved/allocated | `QUARANTINE` (on-hand −1, quarantine +1) |
| `AVAILABLE` → `RESERVED` | `reserve` (unit listing, POS QR) | system | available ≥ 1 on the locked balance | `RESERVE` (reserved +1) |
| `RESERVED` → `AVAILABLE` | `release` / `expire` | system | — | `RELEASE` / `EXPIRE` (reserved −1) |
| `AVAILABLE`/`RESERVED` → `ALLOCATED` | `allocate` | `orders.fulfill` | §3.2 | none (already counted in `reserved`) |
| `ALLOCATED` → `AVAILABLE` | `deallocate` | `orders.fulfill` | pre-dispatch | none, or `RELEASE` when the order is cancelled |
| `ALLOCATED` → `SHIPPED` | `fulfill(DISPATCH)` | `orders.fulfill` | F4 | `FULFILL_DISPATCH` (on-hand −1, reserved −1) |
| `ALLOCATED` → `SOLD` | `fulfill(HANDOVER)` | `orders.pickup_handover`, `pos.sell` | identifier scan matches | `FULFILL_HANDOVER` (on-hand −1, reserved −1) |
| `AVAILABLE` → `SOLD` | `sell_now` | `pos.sell` | unit scanned at counter | `POS_SALE` (on-hand −1) |
| `SHIPPED` → `SOLD` | `mark_delivered` | `orders.fulfill` | — | none; `inventory.unit_delivered` |
| `SHIPPED` → `RETURNED_INSPECTION` | `return_to_inspection` | `returns.receive` | F9 | `RETURN_TO_INSPECTION` (inspection +1) |
| `SHIPPED` → `LOST` | `mark_lost` | owner | F10 | none (already out of on-hand); audit |
| `SOLD` → `RETURNED_INSPECTION` | `return_to_inspection` | `returns.receive` | return `REQUESTED` or in-store; identifier matches sold unit | `RETURN_TO_INSPECTION` (inspection +1) |
| `RETURNED_INSPECTION` → `AVAILABLE` | `restock` (return approved) | `returns.inspect` + approver | disposition `RESTOCK`; passing inspection | `RESTOCK` (inspection −1, on-hand +1) |
| `RETURNED_INSPECTION` → `QUARANTINED` | return approved | as above | disposition `QUARANTINE` | `QUARANTINE` (inspection −1, quarantine +1) |
| `RETURNED_INSPECTION` → `SOLD` | return rejected | as above | disposition `RETURN_TO_CUSTOMER` | `RETURN_TO_CUSTOMER` (inspection −1) |
| `AVAILABLE` → `LOST` | approved count adjustment | `inventory.adjust_approve` (≠ requester) | not reserved | `ADJUST_OUT` (on-hand −1) |
| `LOST` → `AVAILABLE` | approved adjustment (found) | `inventory.adjust_approve` | identifier scanned | `ADJUST_IN` (on-hand +1) |
| `QUARANTINED`, `DAMAGED` → `WRITTEN_OFF` | `write_off` | `inventory.adjust_approve` | reason | `WRITE_OFF` (source bucket −1) |

`RETURN_TO_CUSTOMER` is added to the movement type list in [data-model.md](data-model.md#38-inventory). A unit in `RESERVED` or `ALLOCATED` cannot be quarantined or damaged until it is released; a manager must first deallocate or cancel the order.

## 5 Payment attempt

One attempt is one try to collect money by one method.

```mermaid
stateDiagram-v2
    [*] --> CREATED: KHQR attempt committed
    [*] --> SUCCEEDED: cash / COD collection
    [*] --> PENDING_REVIEW: manual evidence
    CREATED --> PENDING: provider accepted
    CREATED --> UNKNOWN: create call timed out
    CREATED --> FAILED: provider rejected
    PENDING --> SUCCEEDED: verified paid
    PENDING --> FAILED: provider failed
    PENDING --> EXPIRED: provider expired
    PENDING --> CANCELLED: cancelled at provider
    PENDING --> PENDING_REVIEW: mismatch or window exceeded
    UNKNOWN --> PENDING: status query
    UNKNOWN --> SUCCEEDED: verified paid
    UNKNOWN --> FAILED: status query
    UNKNOWN --> EXPIRED: status query
    UNKNOWN --> PENDING_REVIEW: window exceeded
    PENDING_REVIEW --> SUCCEEDED: verified or owner confirm
    PENDING_REVIEW --> FAILED: confirmed unpaid
    EXPIRED --> SUCCEEDED: late verified success (exception)
    FAILED --> SUCCEEDED: provider reversal (exception)
    CANCELLED --> SUCCEEDED: provider reversal (exception)
```

| # | From → To | Trigger | Guard | Effects |
| --- | --- | --- | --- | --- |
| P1 | — → `CREATED` | `start_khqr_attempt` Tx1 | order `PENDING`/`CONFIRMED` unpaid; reservation `ACTIVE` with ≥ policy minimum remaining (else extend or 409); no open KHQR attempt | — |
| P2 | `CREATED` → `PENDING` / `UNKNOWN` / `FAILED` | gateway `create_payment` result, Tx2 | attempt still `CREATED` | provider ref, QR, expiry; intent → `PENDING` |
| P3 | `PENDING`/`UNKNOWN` → `SUCCEEDED` | authenticated callback **and** status query, or status query alone (poll) | reference, amount, currency and merchant match; provider state final-paid | `verified_at`; intent captured; `payments.captured` |
| P4 | `PENDING`/`UNKNOWN` → `FAILED`/`EXPIRED`/`CANCELLED` | status query / callback verified by status | provider state final-unpaid | intent → `FAILED` (retry allowed) or `EXPIRED` |
| P5 | `PENDING`/`UNKNOWN` → `PENDING_REVIEW` | verification mismatch, or no final state within the bounded window | — | exception `AMOUNT_MISMATCH` / `CURRENCY_MISMATCH` / `MERCHANT_MISMATCH` / `UNKNOWN_STATUS` |
| P6 | `PENDING_REVIEW` → `SUCCEEDED` | status query final-paid and matching, or `manual_confirm` | manual: `payments.manual_confirm` (owner) with evidence reference and reason; amount/currency equal intent | as P3; audit |
| P7 | `PENDING_REVIEW` → `FAILED` | `payments.exception_resolve` | provider shows not paid | exception resolved |
| P8 | `EXPIRED`/`FAILED`/`CANCELLED` → `SUCCEEDED` | verified status after a final unpaid state | verification as P3 | exception `LATE_PAYMENT` (order cancelled) or `PROVIDER_STATE_CONFLICT`; never confirms a cancelled order silently |
| P9 | — → `SUCCEEDED` | cash at counter / pickup, COD collection | cash: open shift, tendered ≥ amount; COD: `payments.cod_record`, evidence reference | cash movement / remittance item later |
| P10 | `PENDING` → `CANCELLED` | `cancel_attempt` | provider supports cancel and confirms; else status query | intent → `UNPAID` |

Callbacks never move an attempt by themselves: an authenticated callback triggers a status query (P3), and stale or duplicate events are recorded without effect. `SUCCEEDED` is terminal; refunds are §7.

## 6 Payment intent (aggregate)

Status is recomputed by `payments` after every attempt or refund change, under the intent row lock.

| Status | Rule (first match) |
| --- | --- |
| `REFUNDED` | captured > 0 and refunded = captured |
| `PARTIALLY_REFUNDED` | 0 < refunded < captured |
| `PAID` | captured ≥ amount_due (excess opens `DUPLICATE_CHARGE`) |
| `PENDING_REVIEW` | an attempt is `PENDING_REVIEW` |
| `PENDING` | an attempt is `CREATED`, `PENDING` or `UNKNOWN` |
| `VOIDED` | order cancelled before any capture |
| `EXPIRED` | order cancelled by hold expiry before any capture |
| `FAILED` | latest attempt `FAILED`/`CANCELLED`/`EXPIRED`, order still open (customer may retry) |
| `UNPAID` | otherwise |

Partial capture (0 < captured < due) is not supported in V1: an attempt's amount always equals the outstanding amount.

## 7 Refund

```mermaid
stateDiagram-v2
    [*] --> REQUESTED
    REQUESTED --> APPROVED: approve (≠ requester)
    REQUESTED --> REJECTED: reject
    REQUESTED --> CANCELLED: withdraw
    APPROVED --> SUCCEEDED: cash payout
    APPROVED --> PROCESSING: provider / bank refund started
    APPROVED --> CANCELLED: withdraw
    PROCESSING --> SUCCEEDED: provider confirmed / bank evidence
    PROCESSING --> FAILED: provider failed
    FAILED --> PROCESSING: retry
    FAILED --> CANCELLED: switch method (new refund)
```

| From → To | Actor | Guard | Effects |
| --- | --- | --- | --- |
| — → `REQUESTED` | `refunds.request`; system (order cancel, approved return per policy, exception) | amount ≤ captured − refunded − other open refunds (locked intent); currency = intent | — |
| `REQUESTED` → `APPROVED` | `refunds.approve` within limit; approver ≠ requester | sum still within refundable | — |
| `REQUESTED` → `REJECTED` / `CANCELLED` | `refunds.approve` / requester | reason | — |
| `APPROVED` → `SUCCEEDED` (cash) | `refunds.execute_cash` | open shift with enough expected cash | `REFUND_PAYOUT` cash movement; intent refunded +; `payments.refund_succeeded` |
| `APPROVED` → `PROCESSING` (provider) | `refunds.execute_provider` | provider supports refunds (adapter `capabilities`) | Tx1 commit, then gateway call |
| `PROCESSING` → `SUCCEEDED` / `FAILED` | system (gateway result, status query) or `refunds.execute_provider` with bank evidence | verified provider result or evidence reference | intent refunded + / exception `REFUND_FAILED` |

A refund never changes stock. Refund of a COD order uses cash or bank transfer (D-28).

## 8 COD remittance

| From → To | Actor | Guard | Effects |
| --- | --- | --- | --- |
| — → `OPEN` | `payments.cod_record` | items are `SUCCEEDED` COD collections not in another remittance | declared amount, items total |
| `OPEN` → `RECEIVED` | `payments.cod_record` | received amount = items total = declared amount; evidence reference | — |
| `OPEN` → `DISCREPANCY` | system on receive | amounts differ | exception `COD_MISMATCH` |
| `DISCREPANCY` → `RESOLVED` | `payments.exception_resolve` (owner for write-off) | resolution note; adjustment or courier claim recorded | exception resolved |

## 9 POS shift

| From → To | Actor | Guard | Effects |
| --- | --- | --- | --- |
| — → `OPEN` | `pos.shift` | no other `OPEN` shift on the register; cashier has no open shift elsewhere | opening float |
| `OPEN` → `CLOSED` | the shift's cashier; manager force-close with reason (`pos.shift_review`) | no POS order of the shift in `PENDING` with an open attempt (must be handed over, cancelled or transferred) | expected = opening + Σ IN − Σ OUT; counted; discrepancy |
| `CLOSED` → `REVIEWED` | `pos.shift_review`, reviewer ≠ cashier | note required if discrepancy ≠ 0 | audit |

Sales, collections and cash refunds require an `OPEN` shift owned by the actor (`409 SHIFT_NOT_OPEN`).

## 10 Purchase order

| From → To | Actor | Guard | Effects |
| --- | --- | --- | --- |
| — → `DRAFT` | `purchasing.create_po` | supplier active | — |
| `DRAFT` → `APPROVED` | `purchasing.create_po` (manager or owner) | ≥ 1 line; costs ≥ 0 | — |
| `APPROVED`/`PARTIALLY_RECEIVED` → `PARTIALLY_RECEIVED` / `RECEIVED` | `purchasing.receive` (T14) | received ≤ ordered | `RECEIVED` when every line is complete |
| `DRAFT`/`APPROVED` → `CANCELLED` | `purchasing.create_po` | no receipts | — |
| `PARTIALLY_RECEIVED` → `CLOSED` | `purchasing.create_po` | reason (short shipment) | remaining quantity no longer expected |

## 11 Return request

```mermaid
stateDiagram-v2
    [*] --> REQUESTED: customer or staff request
    [*] --> RECEIVED: in-store return / failed delivery
    REQUESTED --> RECEIVED: receive (identifier match)
    REQUESTED --> REJECTED: outside policy
    REQUESTED --> CANCELLED: withdrawn
    RECEIVED --> APPROVED: approve (all lines dispositioned)
    RECEIVED --> REJECTED: reject (unit given back)
    APPROVED --> CLOSED: refund settled or none due
```

| From → To | Actor | Guard | Effects |
| --- | --- | --- | --- |
| — → `REQUESTED` | customer (own order); `returns.receive` | order `COMPLETED` (or `DELIVERED`); within policy window (D-27); Σ requested ≤ sold − returned per line | — |
| `REQUESTED` / — → `RECEIVED` | `returns.receive` | scanned identifier = sold unit | units `RETURNED_INSPECTION`; inspection + (T16) |
| `REQUESTED` → `REJECTED` / `CANCELLED` | `returns.inspect` / customer | reason | — |
| `RECEIVED` → `APPROVED` | `returns.inspect`; approver ≠ receiver when refund > cashier limit | every line has inspection and disposition | restock / quarantine / damage movements (T17); refund requested per policy; warranty ended or voided |
| `RECEIVED` → `REJECTED` | `returns.inspect` | reason visible to customer | units → `SOLD` (`RETURN_TO_CUSTOMER`) |
| `APPROVED` → `CLOSED` | system | linked refunds terminal | — |

## 12 Stock adjustment and count

Adjustment request: `REQUESTED` → `APPROVED` → `APPLIED` (approval and application in one transaction, T20), or `REQUESTED` → `REJECTED`. Approver holds `inventory.adjust_approve` and is not the requester (DB CHECK).

Count session: `OPEN` → `SUBMITTED` (`inventory.count`) → `APPROVED` (`inventory.adjust_approve`, ≠ submitter; creates one adjustment request per discrepancy line, approved in the same step) or `OPEN`/`SUBMITTED` → `CANCELLED`. Stock changes made during an open count are reported as "moved during count" lines rather than discrepancies.

## 13 Payment exception

| From → To | Actor | Guard | Effects |
| --- | --- | --- | --- |
| — → `OPEN` | system | — | staff notification |
| `OPEN` → `IN_REVIEW` | `payments.exception_resolve` | — | assigned |
| `OPEN`/`IN_REVIEW` → `RESOLVED` | `payments.exception_resolve`; `payments.manual_confirm` for `MANUAL_CONFIRM` and `RE_RESERVE` (owner) | resolution action completed (refund requested, order reinstated, attempt confirmed) | audit |
| `OPEN`/`IN_REVIEW` → `DISMISSED` | `payments.exception_resolve` | no money or stock effect (for example a rejected unauthenticated callback) | audit |

`LATE_PAYMENT` resolution: re-reserve (O12) only with owner authorization and available stock; otherwise refund. The decision and actor are audited.
