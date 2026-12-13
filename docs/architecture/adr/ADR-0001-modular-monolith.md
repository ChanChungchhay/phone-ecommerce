# ADR-0001 — Modular monolith with layered domain modules

**Status:** Proposed — pending technical lead and owner review
**Date:** 13 December 2026
**Requirements:** NFR-04, BR-01

## Context

SMCS has three surfaces (storefront, POS, administration) that must share one inventory, one orders table and one payment record (BR-01). The team is small, the deployment target is one store with modest load, and the strongest requirement is transactional integrity across stock, orders and payments. Distributed transactions across services would make the core invariants (no overselling, no double deduction, no paid-without-verification) harder to guarantee and test.

## Decision

Build one Django + Django REST Framework application, deployed as one API process type plus one worker process type, against one MySQL/InnoDB database. Split the code into domain modules under `backend/apps/<module>`, each owning its tables. Modules are layered; a module may depend only on modules in lower layers:

| Layer | Modules |
| --- | --- |
| 0 Kernel | `core` (money, errors, idempotency, outbox, numbering, clock), `audit`, `storeconfig`, `locations` |
| 1 Identity and catalog | `accounts`, `catalog` |
| 2 Stock and price | `pricing`, `inventory`, `purchasing` |
| 3 Payment | `payments` |
| 4 Commerce | `carts`, `orders`, `fulfillment`, `pos`, `returns`, `warranty` |
| 5 Read and notify | `reporting`, `notifications` |

Rules:

1. A module's tables are written only by that module's `services.py`. Other modules call its public service functions or read through its `selectors.py`. No module imports another module's models to write them.
2. Lower layers never import higher layers. Upward communication uses domain events (ADR-0007): synchronous in-transaction handlers where consistency requires it, the transactional outbox otherwise.
3. Within the commerce layer, dependencies are acyclic: `carts → orders`, `pos → orders, fulfillment`, `fulfillment → orders`, `returns → orders`, `warranty` listens to events only.
4. Database foreign keys across modules are allowed, declared with lazy string references. They protect referential integrity; they are not a licence to write across modules. The cross-module FK graph must stay acyclic so migrations have a clean order ([data-model.md §1](../data-model.md#1-conventions)).
5. Views are thin: they validate input with serializers, check permissions, call one service function and serialize the result.
6. These rules are checked in CI with import contracts (see [test-plan.md](../test-plan.md)).

Introducing a separately deployed service requires a new ADR.

## Consequences

- One database transaction can cover order creation, reservation and payment-intent creation, which keeps the critical invariants simple.
- Module boundaries keep the code splittable later without paying the distributed-systems cost now.
- One deployable unit means one release pipeline. A defect in a low-traffic module can still affect the whole API; mitigated by tests and staged rollout.
- The existing development build uses a single `commerce` app; it does not follow this layering (see [existing-build-gap-analysis.md](../existing-build-gap-analysis.md)).

## Alternatives considered

- **Microservices per domain:** rejected for V1; cross-service stock and payment consistency would need sagas for every sale.
- **Single unstructured Django app:** rejected; it invites cross-domain writes that bypass the stock and payment services.
