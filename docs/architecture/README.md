# SMCS architecture (Phase 01)

Design for the Smart Mobile Commerce System: a modular-monolith Django + DRF backend on MySQL 8.4 and a React + TypeScript frontend (storefront, POS, admin) on the same origin. Business inputs are in [docs/business](../business/requirements.md). The gate report is [phase-01.md](../phase-status/phase-01.md).

## Reading order

| # | Document | What it answers |
| --- | --- | --- |
| 1 | [system-context.md](system-context.md) | Who uses the system, what it talks to, containers and trust boundaries |
| 2 | [modules.md](modules.md) | The 18 backend modules, what each owns, their services and events |
| 3 | [data-model.md](data-model.md) | ERD, data dictionary, constraints and the invariant enforcement matrix |
| 4 | [state-machines.md](state-machines.md) | Lifecycles of orders, fulfillment, stock units, payments, refunds, returns and more |
| 5 | [transactions.md](transactions.md) | Transaction boundaries, global lock order, idempotency, outbox, expiry and compensation |
| 6 | [sequences.md](sequences.md) | Step-by-step flows for the business-critical workflows |
| 7 | [../api/README.md](../api/README.md) and [../api/openapi.yaml](../api/openapi.yaml) | API conventions and the OpenAPI 3.1 contract |
| 8 | [test-plan.md](test-plan.md) | Architecture, concurrency, state, idempotency and permission tests; seeds; migrations |
| 9 | [technology.md](technology.md) | Observed versions, target stack and pinning rules |
| 10 | [existing-build-gap-analysis.md](existing-build-gap-analysis.md) | How the current code maps to this design |
| — | [adr/](adr/ADR-0001-modular-monolith.md) | Architecture decision records ADR-0001…ADR-0010 (ADR-0010: keep and evolve the existing build, Phase 03) |

## How to trace stock and money

- **Stock:** a balance row per variant and location holds five buckets ([data-model.md §3.8](data-model.md#38-inventory)); every change is one append-only movement with deltas and after values; units follow [state-machines.md §4](state-machines.md#4-inventory-unit); reservations and allocations link stock to order lines. Deduction happens at dispatch (delivery) or handover (pickup, counter) — never at payment.
- **Money:** one payment intent per order; each try is an attempt; only a verified attempt captures money ([state-machines.md §5](state-machines.md#5-payment-attempt)); refunds are separate records with a cumulative limit; cash at the counter is a shift cash movement; COD collections are reconciled through remittances.

## Phase 01 assumptions

These proposed defaults from the [decision register](../business/decision-register.md) shape the design; each is reversible at the stated cost if the owner decides otherwise.

| Decision | Assumed default | Cost if changed |
| --- | --- | --- |
| D-05 | One location (`MAIN`) and one register; data model is location-aware; no transfers | Low: location columns already exist |
| D-10 (approved), D-12 (approved), D-13 | One price currency per SKU, USD or KHR (D-10 as approved); one currency per order and payment; owner-entered KHR rate for labeled estimates only; rounding once at the total | Low: money objects already carry currency |
| D-21 (approved) | Online KHQR hold 15 minutes (`SMCS_KHQR_HOLD_MINUTES`), bounded extensions while the provider reports pending | Policy value only |
| D-22 (approved) | Pay-at-pickup hold 48 hours from "Ready for pickup" (`SMCS_PICKUP_HOLD_HOURS`); COD held until delivered or cancelled | Policy value only |
| D-25 | Custody leaves the store at dispatch | Medium: changes when on-hand is deducted for delivery |
| D-31 (approved) | Each used phone is listed and sold as its own unit (built as a used variant whose units the customer picks from) | Medium: catalog and listing screens |
| D-46 | Rebuild in the target layout; existing build kept as reference; no data migration | High if the existing code must be evolved in place instead |
| D-47 | Git repository initialised with phase branches before Phase 02 work is committed | Low |

Blocked decisions (D-15 tax, D-16 receipt legal format, D-35 provider credentials, D-36 settlement, D-37, D-39 retention, D-44) appear in the design as reserved fields, disabled features or `x-decision` markers in the API, not as invented values.
