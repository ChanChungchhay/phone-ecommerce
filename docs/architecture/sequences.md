# SMCS sequence diagrams

**Phase:** 01 — Architecture
**Status:** Proposed. Transaction IDs (T01…) and lock levels (L0…) refer to [transactions.md](transactions.md). Endpoints refer to [openapi.yaml](../api/openapi.yaml) (all under `/api/v1`). "API" is the Django process; "DB" is MySQL; "GW" is the payment gateway adapter (mock in development).

Index:

| # | Flow | Workflow ([workflows.md](../business/workflows.md)) |
| --- | --- | --- |
| S1 | Simultaneous POS and online purchase of the last unit | 2, 6, §12.2 |
| S2 | Online checkout, reservation and expiry | 2, 11 |
| S3 | Successful KHQR payment | 3 |
| S4 | Duplicate and out-of-order callbacks | 3 |
| S5 | Late payment after reservation release | 11 |
| S6 | Cash POS sale | 6 |
| S7 | POS KHQR sale | 7 |
| S8 | Store pickup with payment at the counter | 5 |
| S9 | Partial purchase receipt | 1 |
| S10 | Return, inspection and refund | 8 |
| S11 | COD dispatch, delivery, collection and remittance | 4 |
| S12 | Cancellation of a paid order before dispatch | 8.1 |
| S13 | Daily reconciliation | 9 |
| S14 | Daily reporting and export | 10 |

## S1 Simultaneous POS and online purchase of the last unit

```mermaid
sequenceDiagram
    autonumber
    participant C as Customer (storefront)
    participant P as Cashier (POS)
    participant API
    participant DB
    C->>API: POST /checkout (Idempotency-Key kc)
    P->>API: POST /pos/sales (Idempotency-Key kp)
    API->>DB: T01 BEGIN · claim kc (L0)
    API->>DB: T06 BEGIN · claim kp (L0) · lock shift (L1)
    API->>DB: T01 SELECT balance(W) FOR UPDATE (L9) — granted
    API->>DB: T06 SELECT balance(W) FOR UPDATE (L9) — waits
    API->>DB: T01 check available=1 ≥ 1 · reserved+=1 · insert order, lines, reservation, RESERVE movement
    API->>DB: T01 COMMIT
    API-->>C: 201 order PENDING (KHQR) / CONFIRMED (COD, pickup)
    DB-->>API: T06 lock granted · reads available=0
    API->>DB: T06 ROLLBACK (idempotency claim rolled back too)
    API-->>P: 409 OUT_OF_STOCK {lines:[W]}
    P->>API: POST /pos/lookup {query: W} (refetch)
    API-->>P: W reserved, not sellable
```

If T06 locks first, T01 receives `409 OUT_OF_STOCK` and nothing is reserved. The serialized case also locks the unit row (L10) and the functional unique index on active reservations per unit is the final backstop. Test: two independent MySQL connections (AT-BR09-2).

## S2 Online checkout, reservation and expiry

```mermaid
sequenceDiagram
    autonumber
    participant C as Customer
    participant API
    participant DB
    participant J as Worker (expire_reservations)
    participant GW
    C->>API: POST /checkout/quote {lines, fulfillment, zone}
    API-->>C: 200 quote {totals, quote_hash}
    C->>API: POST /checkout {quote_hash, …} Idempotency-Key k1
    API->>DB: T01 BEGIN · claim k1 · re-price · compare quote_hash
    alt totals changed
        API->>DB: ROLLBACK
        API-->>C: 409 PRICE_CHANGED {new quote}
    else unchanged
        API->>DB: lock balances (L9, sorted) · reserve all lines · order PENDING · intent UNPAID · expires_at = now + 15 min (D-21)
        API->>DB: COMMIT
        API-->>C: 201 order {order_ref, expires_at}
    end
    Note over C: customer starts KHQR (S3) but never pays
    J->>DB: find ACTIVE reservations with expires_at ≤ now
    J->>GW: get_status(attempt)  (outside any transaction)
    GW-->>J: EXPIRED (final, unpaid)
    J->>DB: T05 BEGIN · lock order (L2), intent+attempts (L5), balances (L9), reservations (L11)
    J->>DB: re-check · EXPIRE movement (reserved−1) · reservation EXPIRED · attempt EXPIRED · intent EXPIRED · order CANCELLED (HOLD_EXPIRED) · outbox orders.cancelled
    J->>DB: COMMIT
    C->>API: GET /orders/{ref}
    API-->>C: CANCELLED · reason "payment time expired"
```

If the provider answers `PENDING` or is unreachable, T05 extends the hold (bounded) or moves the attempt to `PENDING_REVIEW`; it never releases stock on a timeout alone ([transactions.md §6](transactions.md#6-reservation-expiry-and-uncertain-payments)).

## S3 Successful KHQR payment

```mermaid
sequenceDiagram
    autonumber
    participant C as Customer
    participant B as Bank app
    participant API
    participant DB
    participant GW
    C->>API: POST /orders/{ref}/payment-attempts {method: KHQR} Idempotency-Key k2
    API->>DB: T02 Tx1 · claim k2 · lock order (L2), intent (L5) · guard order PENDING, reservation ACTIVE, no open attempt · insert attempt CREATED · COMMIT
    API->>GW: create_payment(attempt_ref, amount, currency)  (no locks held)
    GW-->>API: provider_ref, qr_payload, provider_expires_at
    API->>DB: T02 Tx2 · lock order, intent, reservation · attempt PENDING · intent PENDING · extend reservation to cover provider expiry + grace (≤ policy max) · COMMIT
    API-->>C: 201 attempt {qr_payload, expires_at, status PENDING}
    C->>B: scan QR, pay
    B->>GW: payment
    GW->>API: POST /webhooks/payments/{provider} (signed)
    API->>DB: T03 Tx0 · insert payment_event (UNIQUE provider_event_key) · authenticated=true · RECEIVED · COMMIT
    API->>GW: get_status(attempt_ref)  (independent verification)
    GW-->>API: PAID, amount, currency, merchant
    API->>DB: T03 Tx1 · lock order (L2), intent+attempt (L5), reservations (L11)
    API->>DB: verify reference, amount, currency, merchant, final state
    API->>DB: attempt SUCCEEDED (verified_at) · intent captured, PAID · sync orders.on_payment_captured → order CONFIRMED · reservation hold PAID, expires_at NULL · event APPLIED · outbox payments.captured
    API->>DB: COMMIT
    API-->>GW: 200 acknowledged
    loop every 2–3 s until final
        C->>API: GET /payment-attempts/{attempt_ref}
        API-->>C: SUCCEEDED · order CONFIRMED
    end
```

No stock is deducted at payment; deduction happens at dispatch or handover. If the callback never arrives, `poll_pending_payments` (T04) performs the same verification from the status query.

## S4 Duplicate and out-of-order callbacks

```mermaid
sequenceDiagram
    autonumber
    participant GW
    participant API
    participant DB
    GW->>API: callback #1 (event E1, PAID)
    API->>DB: insert event E1 · RECEIVED
    API->>DB: T03 Tx1 · apply · attempt SUCCEEDED · event APPLIED
    API-->>GW: 200
    GW->>API: callback #2 (same event E1, redelivery)
    API->>DB: insert event E1 → duplicate key
    API->>DB: read existing E1 (APPLIED)
    API-->>GW: 200 (no state change)
    GW->>API: callback #3 (event E0 "PENDING", older, arrives late)
    API->>DB: insert event E0 · RECEIVED
    API->>DB: T03 Tx1 · lock · attempt already SUCCEEDED (final) · do not downgrade · event IGNORED_STALE → stored as DUPLICATE
    API-->>GW: 200
```

A callback that fails authentication is stored as `REJECTED` (redacted), changes nothing and receives the status the provider documents for rejected calls.

## S5 Late payment after reservation release

```mermaid
sequenceDiagram
    autonumber
    participant J as Worker
    participant GW
    participant API
    participant DB
    participant M as Manager / Owner
    J->>GW: get_status(attempt) at hold expiry
    GW-->>J: EXPIRED
    J->>DB: T05 · release stock · order CANCELLED (HOLD_EXPIRED) · intent EXPIRED
    GW->>API: callback: PAID (provider state changed after its own expiry)
    API->>DB: Tx0 insert event
    API->>GW: get_status → PAID (verified)
    API->>DB: T03 Tx1 · lock order, intent, attempt · attempt EXPIRED → SUCCEEDED (verified) · intent captured · order is CANCELLED → do NOT confirm · exception LATE_PAYMENT (OPEN) · outbox payments.exception_opened
    API-->>GW: 200
    M->>API: GET /admin/payment-exceptions?status=OPEN
    alt stock still available and owner authorizes
        M->>API: POST /admin/orders/{ref}/reinstate Idempotency-Key k5
        API->>DB: T22 · lock order, fulfillment, intent, balances, units, reservations · reserve · order CANCELLED → CONFIRMED · exception RESOLVED (RE_RESERVE)
    else stock gone or customer prefers refund
        M->>API: POST /admin/payment-exceptions/{id}/resolve {resolution: REFUND}
        API->>DB: refund REQUESTED (source PAYMENT_EXCEPTION) → approval → execution (T18, T19)
    end
```

## S6 Cash POS sale

```mermaid
sequenceDiagram
    autonumber
    participant P as Cashier
    participant API
    participant DB
    P->>API: POST /pos/sales/quote {lines, discounts}
    API-->>P: 200 quote {total, quote_hash, discount approvals needed}
    P->>API: POST /pos/sales {lines with scanned unit_refs, tendered, quote_hash} Idempotency-Key k6
    API->>DB: T06 BEGIN · claim k6 · lock shift (L1, OPEN, owned by cashier)
    API->>DB: re-price · check tendered ≥ total (else 422 INSUFFICIENT_TENDER) · discount limits
    API->>DB: lock balances (L9) · lock units (L10) · units AVAILABLE?
    API->>DB: order POS/COUNTER · lines · pos_sale · POS_SALE movements (on_hand−) · units SOLD · cost snapshots
    API->>DB: intent PAID · cash attempt SUCCEEDED (tendered, change) · cash movement SALE
    API->>DB: fulfillment HANDED_OVER · order COMPLETED · receipt number (L12) · outbox
    API->>DB: COMMIT
    API-->>P: 201 {order, receipt, change}
    P->>P: print receipt
    alt printer fails
        P->>API: GET /pos/orders/{ref}/receipt
        API-->>P: same receipt snapshot
        P->>API: POST /pos/orders/{ref}/receipt/reprints (audit only)
    end
    alt network drops before response
        P->>API: POST /pos/sales (same key k6, same body)
        API-->>P: 201 replayed (Idempotent-Replayed: true)
    end
```

## S7 POS KHQR sale

```mermaid
sequenceDiagram
    autonumber
    participant P as Cashier
    participant Cu as Customer phone
    participant API
    participant DB
    participant GW
    P->>API: POST /pos/sales/reservations {lines, unit_refs, quote_hash} Idempotency-Key k7
    API->>DB: T07 · lock shift, balances, units · order POS PENDING · reservations (hold POS_QR) · intent UNPAID · pos_sale · COMMIT
    API-->>P: 201 order {order_ref}
    P->>API: POST /pos/orders/{ref}/payment-attempts {method: KHQR} Idempotency-Key k7a
    API->>GW: (T02) create_payment
    API-->>P: 201 attempt {qr_payload, expires_at}
    Cu->>GW: pay
    GW->>API: callback → T03 (verify via status query) → attempt SUCCEEDED · intent PAID · order CONFIRMED
    loop until final
        P->>API: GET /payment-attempts/{attempt_ref}
    end
    API-->>P: SUCCEEDED
    P->>API: POST /pos/orders/{ref}/handover {scanned identifiers} Idempotency-Key k7b
    API->>DB: T08 · lock shift, order, fulfillment, intent, balances, units, reservations · guard PAID and identifiers match · FULFILL_HANDOVER movements · units SOLD · fulfillment HANDED_OVER · order COMPLETED · receipt · COMMIT
    API-->>P: 200 {order, receipt}
    alt POS closed before handover
        P->>API: GET /admin/orders?channel=POS&payment_status=PAID&fulfillment_status=NOT_STARTED
        Note over P,API: "Paid, awaiting handover" list → handover once (T08)
    end
    alt customer abandons
        P->>API: POST /payment-attempts/{ref}/cancel → provider cancel/status · then POST /pos/orders/{ref}/cancel (T15)
    end
```

## S8 Store pickup with payment at the counter

```mermaid
sequenceDiagram
    autonumber
    participant Cu as Customer
    participant P as Cashier
    participant API
    participant DB
    Note over API,DB: Earlier: checkout (pickup, pay at store) → order CONFIRMED · staff PROCESSING → allocate unit (T10) → READY_FOR_PICKUP (hold 48 h, D-22) → notification with pickup code
    Cu->>P: shows pickup code, name/phone
    P->>API: POST /pos/pickups/lookup {pickup_code}
    API-->>P: order summary · outstanding 649.00 USD · allocated unit (masked) · ONLINE channel
    P->>API: POST /pos/orders/{ref}/handover {pickup_code, verification, scanned identifiers, cash: {tendered}} Idempotency-Key k8
    API->>DB: T09 BEGIN · claim k8 · lock shift (L1), order (L2), fulfillment (L4), intent (L5)
    API->>DB: guard READY_FOR_PICKUP · code and verification match · tendered ≥ outstanding
    API->>DB: cash attempt SUCCEEDED · cash movement PICKUP_COLLECTION · intent PAID
    API->>DB: lock balances (L9), units (L10), reservations/allocations (L11) · scanned identifiers = allocated unit
    API->>DB: FULFILL_HANDOVER movements (on_hand−, reserved−) · unit SOLD · pos_sale PICKUP_HANDOVER · fulfillment PICKED_UP · cost snapshots · order COMPLETED · receipt
    API->>DB: COMMIT
    API-->>P: 200 {order (still ONLINE), receipt, change}
    P->>API: POST /pos/orders/{ref}/handover (accidental repeat, new key)
    API-->>P: 409 INVALID_TRANSITION (already PICKED_UP)
```

## S9 Partial purchase receipt

```mermaid
sequenceDiagram
    autonumber
    participant S as Stock keeper
    participant API
    participant DB
    S->>API: POST /admin/purchase-orders/{po}/receipts {lines:[{po_line, units:[{imei1, imei2, serial, disposition}]}]} Idempotency-Key k9
    API->>DB: T14 BEGIN · claim k9 · lock PO + lines (L7)
    API->>DB: guard PO APPROVED or PARTIALLY_RECEIVED · received + new ≤ ordered
    API->>DB: validate identifiers (Luhn) · lock balances (L9)
    API->>DB: insert units + identifiers (UNIQUE kind,value) · receipt, lines, receipt_units
    API->>DB: movements: RECEIPT_ACCEPT (on_hand+2) · RECEIPT_QUARANTINE (quarantine+1) · update avg cost · PO PARTIALLY_RECEIVED · number (L12)
    alt identifier already exists
        DB-->>API: duplicate key
        API->>DB: ROLLBACK
        API-->>S: 409 IDENTIFIER_CONFLICT {masked: "••••1234"}
    else ok
        API->>DB: COMMIT
        API-->>S: 201 receipt (3 of 5 received)
    end
    S->>API: same request again (retry, same key)
    API-->>S: 201 replayed · no second stock effect
```

Used phones received with disposition `INSPECTION` go to the inspection bucket; they become sellable only after `POST /admin/inventory/units/{ref}/inspections` with a passing result (INSPECTION_PASS movement).

## S10 Return, inspection and refund

```mermaid
sequenceDiagram
    autonumber
    participant Cu as Customer
    participant P as Cashier / Stock keeper
    participant M as Manager
    participant API
    participant DB
    Cu->>API: POST /orders/{ref}/return-requests {lines, reason} Idempotency-Key kr
    API->>DB: guard policy window (D-27) · lock order + lines (L2, L3) · Σ requested ≤ sold − returned · return REQUESTED
    API-->>Cu: 201 return
    P->>API: POST /admin/returns/{id}/receive {scanned identifiers} Idempotency-Key kr1
    API->>DB: T16 · lock order, lines, return, balances, units · identifier = sold unit?
    alt mismatch
        API-->>P: 409 IDENTIFIER_MISMATCH (nothing changes)
    else match
        API->>DB: RETURN_TO_INSPECTION movement (inspection+1) · unit RETURNED_INSPECTION · return RECEIVED · COMMIT
        API-->>P: 200
    end
    P->>API: POST /admin/returns/{id}/lines/{line}/inspection {result, disposition: RESTOCK}
    API-->>P: 200 (disposition recorded, stock unchanged)
    M->>API: POST /admin/returns/{id}/approve Idempotency-Key kr2
    API->>DB: T17 · RESTOCK movement (inspection−1, on_hand+1) · unit AVAILABLE · return APPROVED · outbox returns.approved
    API-->>M: 200
    M->>API: POST /admin/refunds {intent, amount 10.00 USD, source RETURN} Idempotency-Key kf
    API->>DB: T18 · lock order, intent, refunds · amount ≤ captured − refunded − pending · REQUESTED
    Note over M,API: a different authorized user approves (requester ≠ approver)
    M->>API: POST /admin/refunds/{id}/approve · POST /admin/refunds/{id}/execute {method: CASH, shift}
    API->>DB: T19 · lock shift, order, intent, refund · cash movement REFUND_PAYOUT · refund SUCCEEDED · intent PARTIALLY_REFUNDED
    API-->>M: 200
```

Stock and money are separate records: the refund did not touch stock, and the restock did not touch payments. A provider refund uses T19 Tx1 → gateway → Tx2; a failure leaves the refund `FAILED` with a `REFUND_FAILED` exception.

## S11 COD dispatch, delivery, collection and remittance

```mermaid
sequenceDiagram
    autonumber
    participant S as Stock keeper
    participant M as Manager
    participant API
    participant DB
    Note over API,DB: Checkout COD → order CONFIRMED · intent UNPAID · reservation (hold COD)
    S->>API: POST /admin/orders/{ref}/fulfillment/actions {action: start_processing}
    S->>API: PUT /admin/orders/{ref}/allocations {line → unit_ref}  (T10)
    S->>API: POST …/fulfillment/actions {action: pack}
    S->>API: POST …/fulfillment/actions {action: dispatch, courier, tracking} Idempotency-Key kd
    API->>DB: T11 · lock order, fulfillment, balances, units, reservations · FULFILL_DISPATCH (on_hand−1, reserved−1) · unit SHIPPED · cost snapshot · fulfillment SHIPPED
    S->>API: POST …/fulfillment/actions {action: mark_delivered}
    API->>DB: T12 · unit SOLD · fulfillment DELIVERED · order stays IN_FULFILLMENT (unpaid)
    M->>API: POST /admin/orders/{ref}/cod-collections {amount, evidence_ref} Idempotency-Key kc
    API->>DB: T13 · amount = due? · COD attempt SUCCEEDED · intent PAID · order COMPLETED (sync)
    M->>API: POST /admin/cod-remittances {courier, items:[attempt…], declared_amount}
    M->>API: POST /admin/cod-remittances/{id}/receive {received_amount, evidence_ref}
    API->>DB: items_total = declared? → RECEIVED else DISCREPANCY (owner resolves)
    alt refused at the door
        S->>API: …/actions {action: mark_delivery_failed} → {action: mark_returning} → {action: mark_returned_to_store}
        API->>DB: RETURN_TO_INSPECTION (inspection+1) · unit RETURNED_INSPECTION · return request (origin FAILED_DELIVERY) · order CANCELLED (nothing captured)
    end
```

## S12 Cancellation of a paid order before dispatch

```mermaid
sequenceDiagram
    autonumber
    participant M as Manager
    participant API
    participant DB
    M->>API: POST /admin/orders/{ref}/cancel {reason} Idempotency-Key kx
    API->>DB: T15 · lock order, fulfillment, intent, balances, units, reservations/allocations
    API->>DB: guard fulfillment ∈ {NOT_STARTED, PROCESSING, PACKED, READY_FOR_PICKUP}
    API->>DB: RELEASE movements (reserved−) · allocations CANCELLED · units AVAILABLE · order CANCELLED
    API->>DB: intent PAID → refund REQUESTED (source ORDER_CANCELLATION, full captured amount)
    API->>DB: COMMIT
    API-->>M: 200 {order CANCELLED, refund_required}
    Note over M,API: refund approval and execution as in S10 (T18, T19)
```

Cancelling an order with an open KHQR attempt first asks the provider for status (and cancels the transaction if supported) outside the transaction; if the status is uncertain the API returns `409 PAYMENT_PENDING` and nothing changes.

## S13 Daily reconciliation

```mermaid
sequenceDiagram
    autonumber
    participant P as Cashier
    participant M as Manager
    participant O as Owner
    participant API
    participant DB
    P->>API: POST /pos/shifts/{id}/close {counted_amount}
    API->>DB: T21 · expected = opening + Σ IN − Σ OUT (pos_cash_movement) · discrepancy · CLOSED
    M->>API: POST /admin/pos/shifts/{id}/review {note}
    M->>API: POST /admin/reconciliation/batches {provider, business_date, lines[]} (statement import)
    API->>DB: match by provider_reference + amount + currency → MATCHED / MISSING_IN_SYSTEM / MISSING_IN_STATEMENT / AMOUNT_MISMATCH / DUPLICATE · exceptions for non-matches
    M->>API: GET /admin/payment-exceptions?status=OPEN · resolve each (audited)
    M->>API: GET /admin/cod-remittances?status=DISCREPANCY
    O->>API: POST /admin/reconciliation/batches/{id}/approve
    API->>DB: guard no OPEN exceptions for the batch (or owner override with reason) · APPROVED
```

## S14 Daily reporting and export

```mermaid
sequenceDiagram
    autonumber
    participant M as Manager / Owner
    participant API
    participant DB
    M->>API: GET /admin/dashboard
    API->>DB: read selectors (orders, payments, inventory, exceptions) for business_date in Asia/Phnom_Penh
    API-->>M: sales today, queues, low stock (profit only with reports.profit)
    M->>API: GET /admin/reports/sales?date_from=…&date_to=…&group_by=payment_method
    API->>DB: completed orders by completed_at (UTC → business date) · captured and refunded amounts per currency (no cross-currency totals, D-11)
    API-->>M: report rows and totals per currency
    M->>API: POST /admin/exports {report: sales, date_from, date_to}
    API->>DB: same query · audit_event (reports.export, filters, row count)
    API-->>M: CSV (cells starting with = + - @ neutralized)
```

Reports read committed data only and never lock business rows. Revenue is counted from completed orders and captured payments; COD remittances and settlements are reconciliation records and do not change revenue (AT-BR25-3).
