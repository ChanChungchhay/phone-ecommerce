# SMCS business workflows

**Phase:** 00 — Business analysis
**Status:** Business narratives for owner review. They describe required behavior, not implemented behavior. Technical sequence diagrams, lock order and state tables follow in Phase 01.

Notation used for stock: **OH** = sellable on-hand, **R** = reserved, **A** = available (OH − R), **Q** = non-sellable custody (quarantine, inspection, damaged). Hold durations and fees are proposed development defaults from [decision-register.md](decision-register.md), not approved values.

Every workflow obeys these invariants:

- The server calculates every price, discount, fee and total. Client values are ignored.
- Stock changes only through stock services, each writing an immutable movement record.
- No network call to a payment provider or notification channel happens while inventory rows are locked.
- Every request with a side effect is idempotent: a retry returns the original result.
- Payment is "paid" only after server-side verification or documented cash/COD collection.

---

## 1 Goods receipt

**Actors:** manager (purchase order), stock keeper (receiving, inspection), owner (exceptions)
**Trigger:** goods arrive from a supplier
**Preconditions:** supplier and purchase order exist; variants exist in the catalog with a tracking mode
**Requirements:** BR-07, BR-08, BR-10, BR-11

**Happy path**

1. Manager creates a purchase order with variant, quantity and unit cost per line.
2. Goods arrive. Stock keeper opens the PO and starts a receipt with a unique receipt reference (idempotency key).
3. For serialized lines, the stock keeper scans or types serial and IMEI1/IMEI2 per unit. The system checks uniqueness across all units.
4. New sealed units pass a basic receiving check (packaging, identifiers match box). Used units are set to "under inspection".
5. Stock keeper marks each unit or quantity accepted or defective.
6. On submit, in one transaction: accepted units/quantities increase OH; defective ones go to quarantine (Q); the receipt stores the PO cost snapshot; the PO's received quantities update; movements are written per balance with before/after values.
7. Used units complete inspection (condition grade, battery health or "unknown", repair history known/unknown, photos). Only after inspection passes do they move to sellable OH and become listable.

**Alternate and failure paths**

| Situation | Behavior |
| --- | --- |
| Partial delivery | Receipt records only what arrived; PO stays partially received; later receipts add to it. |
| Same receipt submitted twice (double click, retry) | Second request returns the first result; no second movement. |
| Same receipt reference with different content | Rejected as CONFLICT. |
| IMEI or serial already exists | That unit is rejected with a masked reference to the existing unit; receipt cannot complete until resolved. |
| More received than ordered | Rejected, or held for manager approval as an over-receipt. |
| Defective on arrival | Unit goes to quarantine; supplier return handled outside V1 scope or as an adjustment with approval. |

**Example:** PO for 5 × Phone X 256 GB. 3 arrive; 1 has a cracked screen. Result: OH +2, Q +1, PO 3 of 5 received.

## 2 Online checkout

**Actors:** customer, system
**Trigger:** customer submits checkout
**Preconditions:** signed-in customer (guest checkout pending D-20); cart with published variants; delivery zone or pickup selected
**Requirements:** BR-09, BR-13, BR-14, BR-15

**Happy path**

1. Customer reviews cart. Cart shows current availability as information only; nothing is reserved.
2. Customer chooses delivery (address validated against zones) or pickup, then a payment method allowed for that choice.
3. Customer submits with a checkout idempotency key generated once per checkout attempt.
4. Server recalculates prices, discounts (D-30), delivery fee and totals. If anything differs from what the customer saw, it returns PRICE_CHANGED with the new totals and creates nothing.
5. Customer reconfirms. In one transaction the server locks the inventory rows in a stable order, checks availability for every line, increments R for each line (or reserves the specific unit for a used-device listing), creates the order (channel ONLINE, status Pending) with price/cost/currency/fee snapshots, and creates the initial payment record.
6. Transaction commits. Cart is cleared only now.
7. Next step depends on payment method: KHQR → workflow 3; COD → workflow 4; pay at pickup → workflow 5.

**Alternate and failure paths**

| Situation | Behavior |
| --- | --- |
| One line unavailable | Whole checkout rolls back; OUT_OF_STOCK names the line; nothing is reserved. |
| Duplicate submit with same key | Returns the existing order. |
| Same key, different cart content | CONFLICT; no order. |
| Client sends its own price | Ignored; server price used. |
| Address outside delivery zones | Delivery not offered; pickup suggested. |
| Network drops after submit | Customer reloads; the idempotency key or order history shows the created order. |

**Example:** Stock OH 4, R 1, A 3 for Phone Y. Customer checks out 1 → OH 4, R 2, A 2.

## 3 KHQR verification (online)

**Actors:** customer, system, payment provider
**Trigger:** order created with KHQR selected
**Preconditions:** order Pending with reservation; gateway enabled (mock in development; sandbox/live only after approval)
**Requirements:** BR-09, BR-22, BR-23, BR-24, BR-26

**Happy path**

1. Server creates a payment attempt with a unique reference, authoritative amount and currency, and expiry. The attempt is saved before calling the provider.
2. Outside any inventory lock, the server asks the provider to create the dynamic KHQR transaction and stores the provider reference.
3. Customer sees the QR, amount, currency and a countdown based on the server's expiry time.
4. Customer pays in their banking app.
5. Provider sends a callback. Server authenticates it according to the provider's documented method, then queries the provider's status endpoint where required.
6. Server verifies reference, amount, currency, merchant and final status. In one transaction it records the verified event (unique per provider event), marks the attempt succeeded and the order's payment paid, and moves the order to Confirmed. Stock stays reserved; nothing is deducted at payment.
7. The customer's page, which polls the backend, shows "Paid". Fulfillment continues in workflow 4 (delivery) or 5 (pickup).

**Alternate and failure paths**

| Situation | Behavior |
| --- | --- |
| Duplicate callback | Recognized by event/reference; no second effect; acknowledged. |
| Out-of-order events (e.g., "pending" after "success") | Final state is not downgraded. |
| Callback fails authentication | Rejected, logged with redaction, no state change. |
| Amount, currency or merchant mismatch | Attempt goes to exception queue; order not paid. |
| Provider create call times out | Attempt marked unknown; server checks status for that reference before ever creating another attempt. |
| Customer shows a screenshot | Not evidence. Staff use the exception workflow if needed. |
| QR expires unpaid | See workflow 11. |
| Late success after release | See workflow 11. |

## 4 Cash on delivery (COD)

**Actors:** customer, manager/stock keeper, courier, manager (remittance)
**Trigger:** order created with COD
**Preconditions:** delivery zone is COD-eligible (D-24)
**Requirements:** BR-09, BR-14, BR-15, BR-22, BR-25

**Happy path**

1. Order Pending with reservation; payment status unpaid. Staff confirm the order → Confirmed. Payment stays unpaid.
2. Processing: stock keeper picks items, allocates specific serialized units by scanning (unit becomes allocated to the order line), packs.
3. Dispatch to courier. Proposed default (D-25): custody leaves the store here. In one transaction OH and R both decrease by the quantity; movements written; fulfillment status Shipped; tracking reference stored.
4. Courier delivers and collects cash. Fulfillment status Delivered.
5. Manager records COD collection with evidence (courier slip/reference). Payment becomes paid only now.
6. Courier remits funds to the store. Manager records the remittance separately, linking the COD collections it covers.
7. Order Completed.

**Alternate and failure paths**

| Situation | Behavior |
| --- | --- |
| Customer cancels before dispatch | Reservation released; no payment existed. |
| Customer refuses parcel / delivery fails | Fulfillment exception; parcel returns to store; unit goes to inspection on arrival, not straight to sellable. No automatic restock while in transit. |
| Parcel lost | Exception for owner; stock written off by approved adjustment; courier claim outside the system. |
| Courier collected but has not remitted | Order paid (collection recorded); remittance outstanding on reconciliation report. |
| Collected amount differs from order total | Exception; payment not marked paid until resolved. |

**Example:** OH 9, R 2, A 7. One COD order dispatched → OH 8, R 1, A 7. Delivered and collected: stock unchanged, payment paid.

## 5 Store pickup

**Actors:** customer, cashier, stock keeper
**Trigger:** order created with pickup (prepaid KHQR or pay at store)
**Preconditions:** pickup reference issued to the customer; hold period per D-22
**Requirements:** BR-01, BR-14, BR-19, BR-22

**Happy path**

1. Order Pending with reservation. Staff prepare it; serialized unit allocated; fulfillment Ready for Pickup; customer notified with the pickup reference.
2. Customer arrives. Cashier looks up the order by pickup reference in the POS pickup screen (not the new-sale screen).
3. Cashier verifies the customer (reference plus name/phone) and shows the outstanding amount.
4. If unpaid, cashier collects cash (shift must be open) or a POS KHQR payment (workflow 7, steps 3–6) against this order.
5. Cashier scans the allocated unit to confirm the device matches, then confirms handover. In one transaction: OH and R decrease, unit status sold, fulfillment Picked Up, order Completed, receipt issued under the original order number. Channel stays ONLINE.

**Alternate and failure paths**

| Situation | Behavior |
| --- | --- |
| Wrong or unknown reference | No order shown; no sale possible from this screen. |
| Order already picked up | Second handover rejected; receipt reprint available. |
| Scanned unit differs from allocation | Handover blocked until the allocation is corrected by authorized staff. |
| Customer does not come within hold period | Proposed: unpaid order cancelled and reservation released after the hold expires; prepaid order is not auto-cancelled and goes to manager follow-up (D-22). |
| Cashier tries to sell the same items as a new POS sale | Items show as reserved; blocked. |

## 6 Cash POS sale

**Actors:** cashier, manager (discount approval)
**Trigger:** walk-in customer buys
**Preconditions:** cashier signed in; shift open on the register; POS online
**Requirements:** BR-01, BR-17, BR-18, BR-19

**Happy path**

1. Cashier scans or searches items. For phones, cashier scans the unit's IMEI or serial; the POS checks the unit is sellable and not reserved.
2. Optional: attach customer; apply discount within limit or request approval.
3. Cashier enters cash received. The POS shows change; insufficient tender is rejected before submission.
4. Cashier completes the sale with a completion idempotency key. In one transaction: order created (channel POS), lines with snapshots, cash payment captured, stock reserved-and-deducted (OH decreases), unit status sold, movements written, receipt number assigned, cash entry added to the shift.
5. Receipt prints. If printing fails, cashier reprints; the sale is not repeated.

**Alternate and failure paths**

| Situation | Behavior |
| --- | --- |
| Last unit just taken by an online checkout | Completion fails with OUT_OF_STOCK; cart shows refreshed availability. |
| Double tap on complete | One sale; second request returns the same receipt. |
| Tender in another currency | Rejected under current rule (Q-11, D-14). |
| Network lost before response | POS shows "status unknown — check"; on reconnect, the idempotency key returns the outcome. No new sale until resolved. |
| No open shift | Sale blocked. |

**Example:** OH 9, R 2, A 7. POS sells 1 → OH 8, R 2, A 6.

## 7 POS KHQR sale

**Actors:** cashier, customer, system, provider
**Trigger:** walk-in customer chooses KHQR
**Preconditions:** as workflow 6; gateway enabled for the environment
**Requirements:** BR-09, BR-17, BR-22, BR-23, BR-24

**Happy path**

1. Cashier builds the cart as in workflow 6.
2. Cashier selects KHQR. In one transaction the server creates the POS order (Pending) and reserves stock (R increases, specific units held).
3. Outside the lock, the server creates the payment attempt and provider transaction. The POS displays the QR for the customer.
4. Customer pays. Callback and status verification as in workflow 3.
5. POS polls the backend and shows "Paid" once verified.
6. Cashier confirms handover. In one transaction: OH and R decrease, unit sold, order Completed, receipt issued.

**Alternate and failure paths**

| Situation | Behavior |
| --- | --- |
| Customer abandons before paying | Cashier cancels; attempt cancelled at provider if supported; status checked; reservation released only when payment is conclusively not made. |
| Status uncertain at the counter | POS shows "Pending verification"; reservation kept; goods not handed over; manager may resolve via exception queue. |
| Payment verified but handover not confirmed (POS crash) | On reopen, POS lists "paid, awaiting handover" orders; cashier completes handover once. No second sale. |
| Customer pays twice | Second success becomes a duplicate-charge exception and refund case. |

## 8 Cancellation, return and refund

**Actors:** customer, cashier, stock keeper, manager, owner
**Requirements:** BR-15, BR-20, BR-21, BR-24, BR-26

### 8.1 Cancellation before fulfillment

1. Authorized user (customer before Processing; staff before dispatch/handover) requests cancellation.
2. If payment is pending, the server resolves its status first (verify with provider).
3. Unpaid: order Cancelled; reservation released once; movement written.
4. Paid: order Cancelled; reservation released; a refund requirement is created for the captured amount (8.3). Stock and money effects are separate records.

### 8.2 Return after handover

1. Customer requests a return within policy (D-27); staff record reason and items.
2. Customer brings the device. Staff scan its IMEI/serial; it must match the unit sold on that order line.
3. Unit enters "returned, under inspection" (Q). Sellable stock is unchanged.
4. Stock keeper inspects and sets disposition: restock as sellable (OH +1 via compensating movement; for used phones the grade may be updated), quarantine, or damaged.
5. Manager approves or rejects the return per policy. Rejected: device handed back, recorded.
6. Warranty record for the unit is ended or voided per policy (D-29).

### 8.3 Refund

1. Refund request links to the order, payment and (if any) return; amount ≤ remaining refundable amount.
2. Approval by manager within threshold or owner (D-06).
3. Execution: cash from an open shift (recorded as cash movement); provider refund through the adapter if supported; otherwise manual bank refund with evidence (owner).
4. Refund status pending → succeeded or failed. A failed provider refund stays visible in exceptions; it is never shown as succeeded without evidence.
5. Aggregate payment becomes partially refunded or refunded.

**Key rules:** a refund never restocks; a return never implies a refund; a completed sale is never deleted; cumulative refunds never exceed the captured amount, even under concurrent requests.

**Example:** Order of 2 accessories at USD 10 each, paid. One returned undamaged → OH +1 after inspection; refund USD 10; payment partially refunded; refundable remaining USD 10.

## 9 Daily reconciliation

**Actors:** manager (prepares), owner (approves), accountant (consulted)
**Trigger:** end of business day (Asia/Phnom_Penh)
**Requirements:** BR-18, BR-25, BR-28

1. **Cash:** each shift is closed with a counted amount. Expected = opening float + cash sales + COD collected at the counter (if any) − cash refunds ± cash movements. Differences become discrepancy records for manager review.
2. **Provider payments:** manager imports the provider statement, or records controlled manual evidence. The system matches verified KHQR payments by provider reference, amount and currency, and lists: matched, in system but missing from statement, in statement but missing from system, amount/currency mismatches, duplicates.
3. **COD:** list COD orders delivered with collection recorded but not yet remitted, and remittances received.
4. **Exceptions:** manager resolves or escalates each unmatched item. Nothing unmatched is auto-marked paid. Every resolution is audited.
5. Owner reviews and approves the day's reconciliation.

## 10 Daily reporting

**Actors:** manager, owner
**Trigger:** report request for a date or period
**Requirements:** BR-28

Definitions (proposed; accountant confirmation pending D-17, D-18):

| Measure | Definition |
| --- | --- |
| Business date | Asia/Phnom_Penh calendar date of the recognizing event |
| Recognized sale | Handover to the customer (POS completion, pickup, or dispatch/delivery per D-25) |
| Gross sales | Sum of recognized line prices before discount, per currency |
| Discounts | Sum of recognized line discounts |
| Returns | Value of approved returns recorded in the period |
| Net sales | Gross sales − discounts − returns |
| COGS | Sale-time cost snapshots of recognized lines, less cost of restocked returns |
| Gross profit | Net sales − COGS (not net profit) |
| Receipts | Cash, verified KHQR and COD collections recorded in the period; separate from sales |
| Unpaid COD | Recognized COD sales not yet collected |

Reports show ONLINE and POS separately, and USD and KHR separately unless an approved conversion is configured. Cost and profit fields only reach roles with `reports.profit`.

## 11 Reservation expiry and late payment

**Actors:** system (expiry job), manager/owner (exceptions)
**Requirements:** BR-09, BR-24

1. A KHQR reservation reaches its hold expiry (proposed 15 minutes, D-21).
2. The expiry job checks the attempt. If the provider reports a final unpaid state (expired/failed), the reservation is released and the order cancelled.
3. If the provider status is pending or unavailable, the job does **not** release. It retries status with backoff; after a bounded time the case goes to manual review.
4. If a verified success arrives after the reservation was released:
   - The payment is recorded as a late-payment exception; the order is not silently confirmed.
   - Manager checks availability. If stock is available and the owner authorizes, stock is re-reserved and the order continues.
   - Otherwise the customer is refunded through the approved process.

**Example:** Reserved at 10:00, hold 15 minutes. At 10:15 provider says "pending" → hold kept. At 10:18 provider says "paid" → normal verification, order Confirmed. Alternative: provider says "expired" at 10:15 → released (R −1, A +1). If a success then arrives at 10:20 → exception, manager re-reserves if available with owner approval, otherwise refund.

## 12 Worked stock examples

### 12.1 Ten on-hand, three reserved

Starting point for Phone Z 128 GB (quantity view of serialized units): OH 10, R 3, A 7.

| Step | Event | OH | R | A | Q |
| --- | --- | --- | --- | --- | --- |
| 0 | Start | 10 | 3 | 7 | 0 |
| 1 | POS tries to sell 8 | 10 | 3 | 7 | 0 | 
| | → rejected: only 7 available; nothing changes | | | | |
| 2 | Fulfill one reserved online order (dispatch/handover) | 9 | 2 | 7 | 0 |
| 3 | POS sells 1 (cash) | 8 | 2 | 6 | 0 |
| 4 | One online reservation cancelled | 8 | 1 | 7 | 0 |
| 5 | Stock keeper finds one sellable unit damaged → quarantine | 7 | 1 | 6 | 1 |
| 6 | Repeat of step 2 request (same idempotency key) | 7 | 1 | 6 | 1 |
| | → returns original result; no change | | | | |

Physical custody after step 5 = OH 7 + Q 1 = 8 units, which equals the count of units in sellable, reserved and quarantine statuses.

### 12.2 Last unit: online vs POS race

Starting point: one used Phone W, OH 1, R 0, A 1.

1. 14:00:00.100 — Customer A submits online checkout. Transaction T1 locks the inventory row (and the unit row) for Phone W.
2. 14:00:00.120 — Cashier B scans the same unit and completes a cash sale. Transaction T2 requests the same lock and waits.
3. T1 sees A = 1, reserves the unit: OH 1, R 1, A 0. T1 commits.
4. T2 acquires the lock, sees A = 0 and the unit reserved for another order. T2 rolls back and returns OUT_OF_STOCK. No order, payment, movement or receipt is created for B.
5. The POS refreshes and shows the unit as reserved.

If T2 had won instead, A's checkout would fail with OUT_OF_STOCK and the storefront would show the variant as unavailable on next fetch. Either way, exactly one succeeds and stock never goes negative. Tests must reproduce this with two independent MySQL connections, not a single test connection.

### 12.3 Multi-item rollback

Cart: last Phone W (A 1) and 2 × Case C (A 1). Checkout locks both rows in stable order, reserves Phone W, then finds Case C short. The whole transaction rolls back: Phone W stays A 1, Case C stays A 1, no order is created, and the response names Case C as the short line.
