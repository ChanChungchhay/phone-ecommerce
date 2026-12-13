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
