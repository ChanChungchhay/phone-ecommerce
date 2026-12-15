# ADR-0002 — One authoritative stock engine with pessimistic locking

**Status:** Proposed — pending technical lead review
**Date:** 13 December 2026
**Requirements:** BR-07–11, BR-17, BR-20; Phase 00 workflows §12

## Context

Online checkout and POS sell from the same shelf. The BRD requires available = sellable on-hand − reserved, reserved ≤ sellable on-hand, no negative values, units and balances that agree, immutable movement history and no double deduction. Two buyers for the last unit must never both succeed.

## Decision

1. **Balance row per variant and location** (`inventory_balance`) with explicit buckets: `on_hand_sellable`, `reserved`, `inspection`, `quarantine`, `damaged`. `available` is a stored generated column (`on_hand_sellable − reserved`). Database CHECK constraints enforce `reserved ≤ on_hand_sellable` and every bucket ≥ 0. MySQL 8.0.16 or later is required so that CHECK constraints are enforced.
2. **Unit rows** (`inventory_unit`) for serialized products, with identifiers in `inventory_unit_identifier` (IMEI1, IMEI2, serial) unique per kind and value. Each unit status maps to exactly one balance bucket (see [state-machines.md §4](../state-machines.md#4-inventory-unit)).
3. **Reservations** (`inventory_reservation`) record who holds stock and why, with expiry. Cart lines never reserve.
4. **Movements** (`inventory_movement`) are append-only. Every service call that changes a balance writes one movement per affected balance (and unit) with deltas and before/after values, the operation ID and the source document. Corrections are compensating movements.
5. **Only stock services mutate stock**: `receive`, `reserve`, `release`, `expire`, `allocate`, `deallocate`, `fulfill`, `sell_now` (POS reserve-and-fulfill in one transaction), `return_to_inspection`, `restock`, `quarantine`, `release_quarantine`, `mark_damaged`, `write_off`, `apply_adjustment`. No API or admin form edits balances.
6. **Pessimistic locking**: each stock service runs inside the caller's transaction, locks balance rows with `SELECT … FOR UPDATE` in ascending `(location_id, variant_id)` order, then unit rows in ascending `id`, re-checks guards and writes. Lock order across modules is defined in [transactions.md](../transactions.md#2-global-lock-order).
7. **No network calls while stock rows are locked.** Payment and notification calls happen before the transaction starts or after it commits.
8. **Isolation:** READ COMMITTED (Django's default for MySQL). All guards are evaluated on rows read with locking reads.

## Consequences

- Overselling is prevented by the database, not by application timing. The concurrency tests must use independent connections against MySQL.
- Contention on a hot variant serializes its writers; acceptable for one store. Transactions are kept short; lock waits are bounded (`innodb_lock_wait_timeout` lowered for request paths) and deadlocks are retried (ADR-0007).
- Reconciliation can recompute every balance from units and movements and flag differences.

## Alternatives considered

- **Optimistic version counters on balances:** workable, but retries under contention are noisier and multi-row reservations become harder to reason about.
- **Atomic `UPDATE … SET reserved = reserved + n WHERE available >= n` without row locks:** fine for quantity items, but serialized units and multi-item all-or-nothing reservations still need locking reads; one approach for both is simpler.
- **Redis counters:** rejected; would create a second source of truth.

## Phase 06 outcome

Built on 15 December 2026 on the existing models (ADR-0010), not on the target tables named above. Owner answers are recorded in [phase-06.md](../../phase-status/phase-06.md#2-owner-decisions). What was built, and where it differs:

| Point | Built in Phase 06 |
| --- | --- |
| 1 Balance row | `commerce.Inventory`, one row per variant and location: `on_hand` (sellable), `reserved`, `quarantined` (quantity stock only) and `average_cost`. `available` is computed (`on_hand − reserved`), not a stored column. The database enforces `reserved ≤ on_hand` and non-negative values (positive integer columns plus CHECK constraints). There are no `inspection` or `damaged` buckets: for serial stock the device status is the custody record (`QUARANTINED`, `DAMAGED`). |
| 2 Units | `DeviceUnit` with a serial number and `DeviceIdentifier` rows (IMEIs); every value is unique in the database. IMEIs must pass the Luhn check; up to 4 per device. Each device keeps its receipt cost (`unit_cost`). |
| 3 Reservations | Held by order lines (quantity) and by the reserved devices of those lines (serial), not by a separate table. Reconciliation recomputes reservations from open orders. |
| 4 Movements | `StockMovement` rows carry before and after values for on hand, reserved and quarantined. Append-only is enforced in the application (updates and deletes raise `AppendOnlyError`), **not** by database triggers: MySQL with binary logging would need an extra privilege. |
| 5 Only stock services | `commerce/stock.py` `apply_movement` is the only code that writes a balance. Receiving, checkout, POS, fulfilment, cancellation, expiry, returns, counts, inspections, quarantine, restock and write-off all call it. No API edits a balance. |
| 6 Locking | Business record first (order, purchase order, count), then balances in ascending variant ID (one location, `MAIN`, so far), then devices in ascending ID. A MySQL lock timeout or deadlock (1205, 1213) is replayed up to three times, then answered with `409`. |
| 7 No network calls in locks | As decided. |
| 8 Isolation | Django's default (READ COMMITTED on MySQL); guards are re-checked on locked rows. |

Cost of a sale (D-18, approved): devices use their receipt cost; quantity stock uses a moving average of accepted receipts, rounded to 4 decimal places; the order line stores the cost at the moment of sale. `manage.py check_stock` and `GET /api/v1/admin/inventory/reconciliation/` check balances against devices, open orders and the ledger.
