# SMCS transactions, locking, idempotency and events

**Phase:** 01 — Architecture
**Status:** Proposed. Implements ADR-0002 and ADR-0007. Sequence diagrams: [sequences.md](sequences.md).

## 1 Rules every write path follows

1. **Short transactions.** One request = one database transaction for its business effect, targeted under 200 ms. Request paths set `innodb_lock_wait_timeout = 5`; worker jobs use 10 seconds.
2. **No external calls inside a transaction that holds locks.** Gateway, email and Telegram calls happen before the transaction or after commit. Where a call's result must be persisted, the pattern is *commit intent → call → apply result in a new transaction*.
3. **Resolve, lock, re-validate.** Find the IDs to lock with plain reads; acquire locks in the global order (§2); re-read and re-check every guard on the locked rows before writing.
4. **All-or-nothing.** Multi-line reservations, receipts and handovers either fully apply or roll back.
5. **Idempotency first.** Unsafe operations claim their idempotency record as the first statement (§3).
6. **Events with the state.** Outbox rows are inserted in the same transaction as the state they describe (§4).
7. **Retry only idempotent work.** Deadlock (1213) and lock-wait timeout (1205) retry up to three times with jitter, only for operations that carry an idempotency key or operation ID.
8. **Isolation level** READ COMMITTED; guards rely on locking reads (`SELECT … FOR UPDATE`), never on plain reads.

## 2 Global lock order

Every transaction acquires row locks in this order and skips levels it does not need. Within a level, rows are locked in the stated sort order.

| Level | Rows | Sort order |
| --- | --- | --- |
| L0 | `core_idempotency_record` (insert claim on unique key) | — |
| L1 | `pos_shift` | id |
| L2 | `orders_order` | id |
| L3 | `orders_order_line` (returns only) | id |
| L4 | `fulfillment_fulfillment` | id |
| L5 | `payments_payment_intent`, then `payments_payment_attempt`, `payments_refund`, `payments_exception` | id within each |
| L6 | `returns_return_request`, then `returns_return_line` | id |
| L7 | `purchasing_purchase_order`, then `purchasing_po_line` | id |
| L8 | `inventory_adjustment_request`, `inventory_count_session` | id |
| L9 | `inventory_balance` | (location_id, variant_id) |
| L10 | `inventory_unit` | id |
| L11 | `inventory_reservation`, then `inventory_allocation` | id |
| L12 | `core_number_sequence` | name — numbering is the last step of a transaction |

Rationale: business documents (shift, order, payment) are locked before the stock they move, so two flows on the same order serialize on the order row before they contend on stock; stock rows are always locked in one global order across all flows, which prevents deadlocks between checkout, POS, fulfillment and expiry.

## 3 Idempotency

| Scope | Endpoint | Principal | Retention | Stored result |
| --- | --- | --- | --- | --- |
| `checkout.create` | `POST /checkout` | customer | 7 days | 201 order |
| `payment.attempt.create` | `POST /orders/{ref}/payment-attempts`, `POST /pos/orders/{ref}/payment-attempts` | customer or staff | 24 h | 201 attempt |
| `payment.attempt.cancel` | `POST /payment-attempts/{ref}/cancel` | customer or staff | 24 h | 200 |
| `pos.sale.complete` | `POST /pos/sales` | cashier | 7 days | 201 order + receipt |
| `pos.sale.reserve` | `POST /pos/sales/reservations` | cashier | 7 days | 201 order |
| `pos.order.handover` | `POST /pos/orders/{ref}/handover` | cashier | 7 days | 200 order + receipt |
| `pos.cash.movement` | `POST /pos/shifts/{id}/cash-movements` | cashier | 24 h | 201 |
| `pos.shift.open` / `pos.shift.close` | `POST /pos/shifts`, `POST /pos/shifts/{id}/close` | cashier | 24 h | 201/200 |
| `order.cancel` | `POST /orders/{ref}/cancel`, `POST /admin/orders/{ref}/cancel`, `POST /pos/orders/{ref}/cancel` | customer or staff | 24 h | 200 |
| `order.reinstate` | `POST /admin/orders/{ref}/reinstate` | owner | 7 days | 200 |
| `fulfillment.action` | `POST /admin/orders/{ref}/fulfillment/actions` | staff | 24 h | 200 |
| `fulfillment.allocate` | `PUT /admin/orders/{ref}/allocations` | staff | 24 h | 200 |
| `cod.collection` | `POST /admin/orders/{ref}/cod-collections` | staff | 7 days | 201 |
| `cod.remittance` | `POST /admin/cod-remittances`, `POST /admin/cod-remittances/{id}/receive` | staff | 7 days | 201/200 |
| `payment.manual_confirm` | `POST /admin/payment-attempts/{ref}/manual-confirm` | owner | 7 days | 200 |
| `payment.exception.resolve` | `POST /admin/payment-exceptions/{id}/resolve` | staff | 7 days | 200 |
| `purchasing.receipt` | `POST /admin/purchase-orders/{id}/receipts` | staff | 7 days | 201 receipt |
| `inventory.unit.action` | `POST /admin/inventory/units/{ref}/inspections`, `POST /admin/inventory/units/{ref}/actions` | staff | 24 h | 201/200 |
| `inventory.adjustment.decide` | `POST /admin/inventory/adjustments/{id}/approve` / `reject`, `POST /admin/inventory/counts/{id}/approve` | staff | 24 h | 200 |
| `returns.*` | `returns.request`, `returns.cancel`, `returns.receive`, `returns.decide` | customer or staff | 7 days | 201/200 |
| `refunds.*` | `refunds.request`, `refunds.approve`, `refunds.reject`, `refunds.execute` | staff | 7 days | 201/200 |
| `webhook.<provider>` | `POST /webhooks/payments/{provider}` | provider | per event row (permanent) | 200 ack |

Request hash: SHA-256 over `method + path template + path params + canonical JSON body` (keys sorted, decimals as normalized strings, no insignificant whitespace). Outcomes:

| Situation | Response |
| --- | --- |
| New key | Execute; store 2xx result |
| Same key, same hash, completed | Replay stored status and body, header `Idempotent-Replayed: true` |
| Same key, same hash, first request still running | Second request blocks on the unique index until the first commits, then replays; if the first rolled back, the second executes |
| Same key, different hash | `409 IDEMPOTENCY_KEY_REUSED` |
| Missing key on a required endpoint | `400 IDEMPOTENCY_KEY_REQUIRED` |

Business rejections (`OUT_OF_STOCK`, `PRICE_CHANGED`, validation) are not stored; the client can fix and retry with the same key only if the body is unchanged, otherwise it must use a new key.

## 4 Events and the outbox

| Kind | Mechanism | Use |
| --- | --- | --- |
| Synchronous | `core.events.dispatch_sync` calls registered handlers inside the current transaction | Mirrors and confirmations that must commit together: `payments.captured` → orders confirm; status mirrors |
| Asynchronous | Insert into `core_outbox_event` in the same transaction; worker delivers | Notifications, warranty creation, staff alerts, follow-up jobs |

Worker loop (`run_worker`):

1. `SELECT … FROM core_outbox_event WHERE status='PENDING' AND available_at <= now ORDER BY id LIMIT 50 FOR UPDATE SKIP LOCKED`; set `PROCESSING`, lease 60 s; commit.
2. For each event and each subscribed consumer: in a new transaction insert `core_processed_event(consumer, event_id)`; if it already exists, skip; else run the handler; commit.
3. Success → `DONE`. Failure → `attempts += 1`, `available_at = now + min(10 s × 2^attempts, 30 min) ± jitter`, back to `PENDING`; after 12 attempts → `DEAD` and a staff alert.
4. Expired leases are returned to `PENDING` by the lease-recovery job.

Scheduled jobs (each guarded by `core_job_lease`):

| Job | Interval | Purpose |
| --- | --- | --- |
| `expire_reservations` | 1 min | §6 |
| `poll_pending_payments` | 30 s | Status query for `PENDING`/`UNKNOWN` attempts older than 20 s, with backoff per attempt |
| `expire_pickup_holds` | 15 min | Unpaid pickup orders past hold (D-22) |
| `deliver_notifications` | 15 s | Send pending notifications with retry |
| `reconcile_stock` | nightly | Units vs buckets; movements replay vs balance; mismatch event |
| `recover_leases` | 1 min | Outbox and job leases |
| `prune_retention` | nightly | Idempotency, processed events, done outbox rows, notifications, sessions |

## 5 Transaction catalogue

Each row is one transaction unless "Tx1/Tx2" is shown. Lock levels refer to §2.

| ID | Operation | Locks | Main writes | External call | Events |
| --- | --- | --- | --- | --- | --- |
| T01 | Online checkout | L0, L9, L10 (unit listings), L12 | order, lines, reservations, RESERVE movements, intent (UNPAID), fulfillment (NOT_STARTED), status history; COD/pickup → order CONFIRMED | none | `orders.placed`, `orders.confirmed` (COD/pickup) |
| T02 | Start KHQR attempt | Tx1: L0, L2, L5 · Tx2: L2, L5, L11 | Tx1 attempt CREATED · Tx2 attempt PENDING/UNKNOWN, provider ref, QR, intent PENDING, reservation `expires_at` extended within policy | `create_payment` between Tx1 and Tx2 | — |
| T03 | Ingest callback | Tx0: event row insert (unique) · Tx1: L2, L5, L11 | Tx0 event RECEIVED/REJECTED/DUPLICATE · Tx1 attempt SUCCEEDED, intent captured/PAID, order CONFIRMED (sync), reservation hold → `PAID` (no expiry); or exception | `get_status` between Tx0 and Tx1 | `payments.captured` or `payments.exception_opened` |
| T04 | Poll payment status | L2, L5, L11 | Same as T03 Tx1, or `check_count`/`last_checked_at`; after the bounded window → attempt PENDING_REVIEW + exception UNKNOWN_STATUS | `get_status` before Tx | as T03 |
| T05 | Expire reservation | L2, L4, L5, L9, L10, L11 | See §6 | `get_status` before Tx when an attempt is open | `orders.cancelled` |
| T06 | POS cash sale | L0, L1, L9, L10, L12 | order (POS, COUNTER), lines, `pos_sale`, POS_SALE movements, units SOLD, intent PAID, cash attempt SUCCEEDED, cash movement, fulfillment HANDED_OVER, cost snapshots, order COMPLETED, receipt | none | `orders.completed`, `fulfillment.handed_over` |
| T07 | POS reserve for QR | L0, L1, L9, L10, L12 | order (POS) PENDING, lines, `pos_sale`, reservations (hold `POS_QR`), intent | none (attempt via T02) | — |
| T08 | POS handover after verified payment | L0, L1, L2, L4, L5, L9, L10, L11, L12 | fulfill HANDOVER movements, units SOLD, fulfillment HANDED_OVER, cost snapshots, order COMPLETED, receipt | none | `orders.completed`, `fulfillment.handed_over` |
| T09 | Pickup handover (optional cash in same Tx) | L0, L1, L2, L4, L5, L9, L10, L11, L12 | optional cash attempt + cash movement, intent PAID; fulfill HANDOVER, `pos_sale` (PICKUP_HANDOVER), fulfillment PICKED_UP, cost snapshots, order COMPLETED, receipt | none | `orders.completed`, `fulfillment.handed_over` |
| T10 | Allocate units | L0, L2, L4, L10, L11 | allocations, unit status ALLOCATED | none | — |
| T11 | Dispatch | L0, L2, L4, L9, L10, L11 | FULFILL_DISPATCH movements (OH−, R−), units SHIPPED, allocations DISPATCHED, cost snapshots, fulfillment SHIPPED | none | `fulfillment.shipped` |
| T12 | Mark delivered | L0, L2, L4, L10 | units SOLD, fulfillment DELIVERED; order COMPLETED if paid | none | `inventory.unit_delivered`, `orders.completed` (if paid) |
| T13 | Record COD collection | L0, L2, L5 | COD attempt SUCCEEDED with evidence, intent PAID, order COMPLETED (sync) or exception COD_MISMATCH | none | `payments.captured` |
| T14 | Post purchase receipt | L0, L7, L9, L12 | receipt, lines, units, identifiers, receipt units, movements, PO line received, PO status, average cost | none | `purchasing.receipt_posted` |
| T15 | Cancel order | L0, L2, L4, L5, L9, L10, L11 | reservations RELEASED, allocations CANCELLED, units back to AVAILABLE, intent VOIDED or refund REQUESTED, order CANCELLED | `get_status` / `cancel` before Tx when a KHQR attempt is open | `orders.cancelled` |
| T16 | Receive return | L0, L2, L3, L6, L9, L10 | return lines matched, RETURN_TO_INSPECTION movements, units RETURNED_INSPECTION, return RECEIVED | none | — |
| T17 | Approve / reject return | L0, L2, L6, L9, L10 | RESTOCK / QUARANTINE / DAMAGE movements, or units back to SOLD; return APPROVED/REJECTED | none | `returns.approved` / `returns.rejected` |
| T18 | Request / approve refund | L0, L2, L5 | refund REQUESTED / APPROVED; cumulative check | none | — |
| T19 | Execute refund | Cash: L0, L1, L2, L5 · Provider Tx1: L5 · Tx2: L2, L5 | cash movement REFUND_PAYOUT, refund SUCCEEDED, intent refunded/status · provider: PROCESSING → SUCCEEDED/FAILED | provider `refund` between Tx1 and Tx2 | `payments.refund_succeeded` / `payments.refund_failed` |
| T20 | Decide stock adjustment | L0, L8, L9, L10 | ADJUST movements, request APPLIED | none | `inventory.low_stock` (if crossed) |
| T21 | Close shift | L1 | expected (from movements), counted, discrepancy, CLOSED | none | — |
| T22 | Resolve late payment by re-reserving | L0, L2, L4, L5, L9, L10, L11 | reservations (hold `PAID`), order CANCELLED → CONFIRMED (owner only), exception RESOLVED | none | `orders.confirmed` |

## 6 Reservation expiry and uncertain payments

```
for each reservation with status ACTIVE and expires_at <= now (oldest first, batch of 100):
    order = reservation.order
    attempt = open KHQR attempt of order.intent, if any
    if attempt exists and attempt.status in (CREATED, PENDING, UNKNOWN):
        result = gateway.get_status(attempt)          # outside any transaction
    begin transaction; lock L2 order, L4 fulfillment, L5 intent + attempts, L9 balances, L10 units, L11 reservations
        re-check reservation still ACTIVE and expired
        if intent.status == PAID:                       -> nothing to expire; set hold PAID, expires_at NULL
        elif result is SUCCEEDED (verified):            -> apply capture (T03 path); keep stock
        elif result is final unpaid (FAILED/EXPIRED/CANCELLED) or no attempt:
                                                         -> EXPIRE movements (R−), reservation EXPIRED,
                                                            order CANCELLED (reason HOLD_EXPIRED), intent EXPIRED
        elif reservation.extended_count < policy.max_extensions:
                                                         -> extend expires_at by policy.extension (stock kept)
        else:                                            -> attempt PENDING_REVIEW, exception UNKNOWN_STATUS,
                                                            reservation kept (no release) until a manager resolves
    commit
```

Stock is never released on a timeout alone. A verified success that arrives after the reservation expired creates a `LATE_PAYMENT` exception (T03 path) and never confirms the order silently; resolution is T22 (re-reserve with owner authorization, only if stock is available) or a refund (T18/T19).

## 7 Compensation

There are no distributed transactions; compensation is needed only where an external effect and a local commit can diverge.

| Divergence | Detection | Compensation |
| --- | --- | --- |
| Provider transaction created, local Tx2 failed or timed out | Attempt left `CREATED`/`UNKNOWN` | Status polling repairs it using the attempt reference; never a second attempt while status is uncertain |
| Payment captured for a cancelled or expired order | T03 guard | `LATE_PAYMENT` exception → re-reserve (T22) or refund |
| Two successful attempts for one order | Captured > due | `DUPLICATE_CHARGE` exception → refund the excess attempt |
| Provider refund call timed out | Refund stays `PROCESSING` | Status query or manual verification; never marked succeeded without evidence |
| Notification failed | Outbox retry | Retries with backoff; `DEAD` after the limit with staff alert; never rolls back the order |
| Stock correction needed | Count or reconciliation | Compensating movement via approved adjustment; movements are never edited |
| Wrong unit allocated | Scan mismatch at handover | Deallocate and allocate the right unit (T10) before handover; no stock change |
