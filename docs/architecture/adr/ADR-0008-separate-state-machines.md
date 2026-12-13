# ADR-0008 — Separate order, payment and fulfillment state machines

**Status:** Proposed — resolves Phase 00 flags Q-01, Q-02 and applies the proposed default of Q-03/D-25; owner to confirm labels
**Date:** 13 December 2026
**Requirements:** BR-14, BR-15, BR-20, BR-24

## Context

BR-15 requires separate order, payment and fulfillment states, yet its "typical order" path mixes fulfillment steps into the order (Q-01). BR-24's payment states omit the review state it also requires (Q-02). "Before fulfillment" is undefined for deliveries (Q-03).

## Decision

1. **Order status** is the commercial lifecycle: `PENDING`, `CONFIRMED`, `IN_FULFILLMENT`, `COMPLETED`, `CANCELLED`.
2. **Fulfillment status** is the physical lifecycle, owned by `fulfillment`: `NOT_STARTED`, `PROCESSING`, `PACKED`, `READY_FOR_PICKUP`, `SHIPPED`, `DELIVERED`, `PICKED_UP`, `HANDED_OVER`, `DELIVERY_FAILED`, `RETURNING`, `RETURNED_TO_STORE`, `LOST`, `CANCELLED`.
3. **Payment status** is the aggregate on the payment intent, owned by `payments`: `UNPAID`, `PENDING`, `PENDING_REVIEW`, `PAID`, `FAILED`, `EXPIRED`, `VOIDED`, `PARTIALLY_REFUNDED`, `REFUNDED`. `PENDING_REVIEW` is the review state Q-02 asked for. Attempt status is separate.
4. **Customer-facing labels** come from a mapping of (order, fulfillment) states, so the BRD's "Pending → Confirmed → Processing → Shipped / Ready for pickup → Delivered / Picked up → Completed" remains what customers see ([state-machines.md §1.3](../state-machines.md#13-customer-facing-labels)).
5. **Custody transfer point (D-25 default):** stock leaves sellable on-hand at dispatch to the courier (`SHIPPED`). Cancellation is possible until dispatch or handover. After dispatch, a failed delivery returns through `DELIVERY_FAILED → RETURNING → RETURNED_TO_STORE` and the unit enters inspection.
6. **Completion** requires a handover state (`DELIVERED`, `PICKED_UP`, `HANDED_OVER`) and payment `PAID`. A delivered COD order therefore stays `IN_FULFILLMENT` until the collection is recorded.
7. Orders store mirrors of `payment_status` and `fulfillment_status` for querying. Only the owning module changes the source state; the mirror is updated by a synchronous event handler in the same transaction.

## Consequences

- Each machine is small and table-testable; impossible combinations are rejected by guards.
- If the owner changes D-25 to "custody at delivery", only the fulfillment `SHIPPED`/`DELIVERED` effects move; order and payment machines are unchanged.

## Alternatives considered

- **One combined order status:** rejected; it cannot express "delivered but unpaid COD" or "paid but not yet packed" without a combinatorial state list.
