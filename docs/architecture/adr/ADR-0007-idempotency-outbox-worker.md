# ADR-0007 — Idempotency records, transactional outbox and a database-backed worker

**Status:** Proposed — pending technical lead review
**Date:** 13 December 2026
**Requirements:** BR-09, BR-10, BR-16, BR-23–25, NFR-04, NFR-06

## Context

Retries happen everywhere: double clicks, flaky mobile networks, POS reloads, provider callback redelivery. The BRD requires that every retry, webhook, receipt, stock movement and fulfillment be idempotent, that notifications never block checkout, and that expiry, reconciliation and notifications run as durable jobs. NFR-04 allows Redis/Celery only where justified.

## Decision

### Idempotency

1. Every unsafe endpoint with a business side effect requires an `Idempotency-Key` header (client-generated UUID). The list is in [api README](../../api/README.md#idempotency).
2. `core_idempotency_record` is unique on `(scope, principal_key, key)`. `scope` is the operation (for example `checkout.create`), `principal_key` is the user ID, `provider:<name>` or `anonymous:<session>`.
3. The request hash is SHA-256 over the canonical JSON body (sorted keys, normalized decimal strings) plus path parameters.
4. The record is inserted as the first statement of the business transaction. A concurrent duplicate blocks on the unique index until the first commits, then reads the stored result. Same key with a different hash returns `409 IDEMPOTENCY_KEY_REUSED`. Only successful (2xx) results are stored; a business rejection rolls the record back so a corrected retry can proceed.
5. Internal operations (receipt posting, fulfillment, stock services) also carry an `operation_id`; `inventory_movement` is unique on `(operation_id, balance_id, line_no)` so a replay cannot double-apply.

### Events

6. **Synchronous domain events** (`core.events.dispatch_sync`) run handlers inside the current transaction. Used only where both sides must commit together, for example payment captured → order confirmed.
7. **Transactional outbox.** State changes that others react to asynchronously insert a row in `core_outbox_event` in the same transaction. Consumers record `(consumer, event_id)` in `core_processed_event` before acting, which makes them idempotent.

### Worker and schedule

8. One worker process (`manage.py run_worker`) polls the outbox with `SELECT … FOR UPDATE SKIP LOCKED`, leases events, dispatches them, and retries failures with exponential backoff and jitter up to a maximum, then marks them `DEAD` and raises an alert.
9. The same worker runs scheduled jobs (reservation expiry, pending-payment status polling, pickup hold expiry, notification retries, stale-lease recovery). A `core_job_lease` row per job name ensures one runner at a time even with several workers.
10. Deadlocks (MySQL 1213) and lock wait timeouts (1205) in idempotent service operations are retried up to three times with jitter.

## Consequences

- No Redis or Celery in V1. MySQL 8 `SKIP LOCKED` gives safe concurrent polling. If outbox throughput or scheduling precision becomes a measured problem, a new ADR can introduce a broker.
- Idempotency records are pruned after their retention (proposed 7 days for checkout and POS completion, 24 h otherwise).
- Every handler must be idempotent; the processed-event table makes that the default.

## Alternatives considered

- **Celery + Redis from the start:** rejected as unjustified for one store; adds two components to operate and back up.
- **Idempotency in a separate transaction before the business transaction:** rejected; it needs extra state handling for crashes between the two.
