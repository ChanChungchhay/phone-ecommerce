# Phase 01 gate report: architecture, domain model, ERD and API contract

**Date:** 2026-12-13
**Status:** Documentation gate — see §5. Owner review of the design and of the proposed decisions it relies on: **NOT RUN** (pending).

> **Changed after this report (Phase 02, 2026-12-13).** Mapping screens found a contract defect and missing read operations, so `docs/api/openapi.yaml` was changed: strict schemas composed with `allOf` were split into `*Fields` plus strict wrappers (the old `placeOrder` examples did not validate), 9 read operations were added, and an incomplete example was completed. The contract now has **190 operations on 160 paths** (this report says 181). `check_phase01.py` gained C22 (no `allOf` over a closed schema) and C23 (every example validates) and now runs **24 checks**. Details: [phase-02.md](phase-02.md) and [screen-map.md §8](../design/screen-map.md#8-contract-changes-and-open-gaps-found-while-mapping-screens). The figures below are left as they were measured at the Phase 01 gate.

## 1 Objective and requirement IDs

Produce the design that later phases build: module boundaries, data model with constraints, state machines with guards, transaction and locking rules, sequence diagrams for the business-critical workflows, and an OpenAPI contract — with no application code.

Requirement IDs in scope (from [traceability.md](../business/traceability.md)): **BR-01 to BR-30** (design coverage) and **NFR-04 to NFR-06**.

Gate (from the development pack): every business-critical workflow has a sequence, state guards, owned tables and an API contract; a reviewer can trace stock and payment without ambiguity.

## 2 Assumptions and scope

- Design only. No backend or frontend code, migrations, dependencies or configuration were changed. The existing development build was only read.
- The design uses the **proposed defaults** of decisions that are not yet approved; the ones that shape it most are listed in [architecture/README.md](../architecture/README.md#phase-01-assumptions) (D-05, D-10/D-12/D-13, D-21, D-22, D-25, D-31, D-46, D-47).
- Blocked decisions (D-15, D-16, D-35, D-36, D-37, D-39, D-44) appear as reserved fields, disabled features or `x-decision` markers — no invented values.
- D-46 and D-47 were raised at the end of Phase 00 and are still open: no Git repository exists yet, so nothing is committed (§8 gives the recommended commit message for when it is).
- The local drive C: is full (0 bytes free). All files were written to D:, and no npm or pip installs were attempted in this phase.

## 3 Artifacts

All new; no existing file outside `docs/` was modified.

| File | Content |
| --- | --- |
| [docs/architecture/README.md](../architecture/README.md) | Index, reading order, how to trace stock and money, assumptions |
| [docs/architecture/adr/](../architecture/adr/ADR-0001-modular-monolith.md) | ADR-0001…ADR-0009 (modular monolith, shared stock engine, session auth, location-aware model, payment gateway adapter, money and currency, idempotency/outbox/worker, separate state machines, frontend workspace) |
| [docs/architecture/system-context.md](../architecture/system-context.md) | C4 context, container and component diagrams; trust boundaries; environments |
| [docs/architecture/modules.md](../architecture/modules.md) | 18 modules in 6 layers: owned tables, services, selectors, guards, events; event catalogue; workflow ownership |
| [docs/architecture/data-model.md](../architecture/data-model.md) | Conventions, 4 ERDs, data dictionary for every table, invariant enforcement matrix (INV-01…29), index plan, data classification |
| [docs/architecture/state-machines.md](../architecture/state-machines.md) | 13 lifecycles with actor, guard, effects and error per transition; customer label table |
| [docs/architecture/transactions.md](../architecture/transactions.md) | Write-path rules, global lock order, idempotency scopes, outbox and jobs, transaction catalogue T01…T22, expiry algorithm, compensation |
| [docs/architecture/sequences.md](../architecture/sequences.md) | Sequence diagrams S1…S14 |
| [docs/architecture/test-plan.md](../architecture/test-plan.md) | Architecture, invariant, concurrency, state, idempotency, permission, payment and security tests; seeds; migration and rollback |
| [docs/architecture/technology.md](../architecture/technology.md) | Observed versions, target stack and pinning rules |
| [docs/architecture/existing-build-gap-analysis.md](../architecture/existing-build-gap-analysis.md) | Existing models and services mapped to the design; D-46 proposal |
| [docs/api/README.md](../api/README.md) | API conventions: versioning, auth/CSRF, money, pagination, projections, idempotency, errors, webhooks |
| [docs/api/openapi.yaml](../api/openapi.yaml) | OpenAPI 3.1 contract |
| [docs/phase-status/checks/check_phase01.py](checks/check_phase01.py) | Read-only consistency checker for this gate |
| docs/phase-status/phase-01.md | This report |

Also created: `.claude/launch.json` was created in the previous turn ("run this project"), not in this phase.

## Workflow coverage

Workflows are those of [workflows.md](../business/workflows.md). "§" refers to [state-machines.md](../architecture/state-machines.md); "S" to [sequences.md](../architecture/sequences.md). The checker (C18) verifies that every item named here exists.

| Workflow | Sequences | State machines | Owned tables | API operations |
| --- | --- | --- | --- | --- |
| 1 Goods receipt | S9 | §4, §10 | `purchasing_purchase_order`, `purchasing_po_line`, `purchasing_receipt`, `purchasing_receipt_line`, `purchasing_receipt_unit`, `inventory_unit`, `inventory_unit_identifier`, `inventory_inspection`, `inventory_balance`, `inventory_movement` | `approvePurchaseOrder`, `postGoodsReceipt`, `listGoodsReceipts`, `recordInspection` |
| 2 Online checkout | S1, S2 | §1, §2, §3 | `carts_cart`, `carts_cart_item`, `orders_order`, `orders_order_line`, `inventory_reservation`, `inventory_balance`, `inventory_movement`, `payments_payment_intent`, `fulfillment_fulfillment`, `core_idempotency_record` | `getCart`, `quoteCheckout`, `placeOrder`, `getMyOrder`, `cancelMyOrder` |
| 3 KHQR payment | S3, S4 | §5, §6, §13 | `payments_payment_intent`, `payments_payment_attempt`, `payments_payment_event`, `payments_exception`, `inventory_reservation` | `createPaymentAttempt`, `getPaymentAttempt`, `receivePaymentCallback`, `cancelPaymentAttempt`, `recheckPaymentAttempt` |
| 4 Cash on delivery | S11 | §1, §2, §4, §5, §8 | `fulfillment_fulfillment`, `fulfillment_event`, `inventory_allocation`, `inventory_movement`, `payments_payment_attempt`, `payments_cod_remittance`, `payments_cod_remittance_item` | `placeOrder`, `setAllocations`, `applyFulfillmentAction`, `recordCodCollection`, `createCodRemittance`, `receiveCodRemittance` |
| 5 Store pickup | S8 | §2, §3.2, §4 | `fulfillment_fulfillment`, `inventory_allocation`, `inventory_movement`, `pos_sale`, `pos_cash_movement`, `orders_receipt` | `applyFulfillmentAction`, `setAllocations`, `lookupPickup`, `posHandover` |
| 6 Cash POS sale | S6, S1 | §1, §4, §9 | `pos_shift`, `pos_sale`, `pos_cash_movement`, `orders_order`, `orders_order_line`, `payments_payment_attempt`, `inventory_movement`, `orders_receipt`, `pos_receipt_print` | `openShift`, `posLookup`, `quotePosSale`, `completePosCashSale`, `getPosReceipt`, `recordReceiptReprint` |
| 7 POS KHQR sale | S7 | §1, §3, §5 | `orders_order`, `inventory_reservation`, `payments_payment_attempt`, `pos_sale` | `reservePosSale`, `createPosPaymentAttempt`, `getPaymentAttempt`, `posHandover`, `posCancelOrder`, `listAwaitingHandover` |
| 8 Cancellation, return and refund | S10, S12 | §1, §7, §11 | `returns_return_request`, `returns_return_line`, `payments_refund`, `inventory_movement`, `warranty_warranty`, `pos_cash_movement` | `adminCancelOrder`, `createReturnRequest`, `receiveReturn`, `recordReturnLineInspection`, `approveReturn`, `rejectReturn`, `requestRefund`, `approveRefund`, `executeRefund` |
| 9 Daily reconciliation | S13 | §8, §9, §13 | `pos_shift`, `pos_cash_movement`, `payments_reconciliation_batch`, `payments_reconciliation_line`, `payments_exception`, `payments_cod_remittance` | `closeShift`, `reviewShift`, `createReconciliationBatch`, `approveReconciliationBatch`, `resolvePaymentException` |
| 10 Daily reporting | S14 | read-only (no state change) | `orders_order`, `orders_order_line`, `payments_payment_attempt`, `payments_refund`, `inventory_balance`, `audit_event` | `getDashboard`, `getSalesReport`, `getStockReport`, `getPaymentsReport`, `createExport` |
| 11 Reservation expiry and late payment | S2, S5 | §1, §3, §5, §13 | `inventory_reservation`, `payments_payment_attempt`, `payments_exception`, `core_job_lease` | `listPaymentExceptions`, `resolvePaymentException`, `reinstateOrder`, `recheckPaymentAttempt` |
| 12 Worked stock examples | S1, S9 | §4 | `inventory_balance`, `inventory_movement`, `inventory_unit` | `listBalances`, `listMovements`, `getUnit` |

### Tracing stock and money (gate condition)

| Question | Where it is answered |
| --- | --- |
| What is "available" and when can it go negative? | Generated column and CHECKs on `inventory_balance` (INV-01, INV-02); never negative |
| Who wins the last unit? | Global lock order (transactions §2) + guard on the locked balance; S1; CC-01 |
| When does stock leave on-hand? | Dispatch (delivery) or handover (pickup, counter) only — reservation §3.1, unit §4, T06/T08/T09/T11 |
| What changes stock, and can it be edited? | Only `inventory` services, each writing one append-only `inventory_movement` row with deltas and after values (INV-07, INV-08) |
| When is an order paid? | Only when an attempt is `SUCCEEDED` after server-side verification (state machine §5 P3/P6; INV-16); callbacks alone never decide |
| What if payment arrives after the hold expired? | `LATE_PAYMENT` exception; owner re-reserve (T22) or refund — S5, transactions §6 |
| Can refunds exceed what was paid? | No: intent row lock + cumulative check + CHECK (INV-13); CC-07 |
| Where is cash at the counter? | `pos_cash_movement` per shift; expected = opening + IN − OUT; S13 |

## 4 Commands and exit status

All commands were run from `D:\Project\phone-ecomerce` in Git Bash on Windows. Exit statuses are as observed.

| # | Command | Exit | Result |
| --- | --- | --- | --- |
| 1 | `./.venv/Scripts/python.exe --version` and an import probe of Django, DRF, drf-spectacular, mysqlclient, PyYAML; `node --version` | 0 | Versions recorded in [technology.md §1](../architecture/technology.md#1-observed-in-this-repository-actual-evidence) |
| 2 | `./.venv/Scripts/python.exe -I docs/phase-status/checks/check_phase01.py` (first run) | 1 | 20 pass, 1 fail, 1 skip. C13 flagged `fulfillment_status`, which is an `orders_order` column, not a table (false positive). The checker got a column allow-list and UTF-8 output. |
| 3 | Same command (second run) | 0 | 21 pass, 0 fail, 1 skip (C21: validator not installed in the project venv) |
| 4 | Fault test: checker run against a copy of `docs/` with 4 planted faults (broken `$ref`, renamed table, unknown error code, extra state); copy deleted afterwards | 1 (expected) | 5 FAIL lines (C04, C10, C12, C13, C18); all planted faults detected |
| 5 | `python -m venv .runtime/tools-venv` then `pip install openapi-spec-validator pyyaml` (TMP and pip cache on D:) | 0 | openapi-spec-validator 0.9.0, jsonschema 4.26.0 installed in a gitignored folder; the project venv was not changed |
| 6 | `./.runtime/tools-venv/Scripts/python.exe -I docs/phase-status/checks/check_phase01.py` | 0 | 22 pass, 0 fail, 0 skip (C21 validates the contract as OpenAPI 3.1) |
| 7 | Mermaid parse check: all diagrams in `docs/architecture` and `docs/api/README.md` run through `mermaid.parse` (Mermaid 11 from jsDelivr) in the browser pane, page served by a temporary local `http.server` (stopped and removed afterwards) | — | First pass: 28 of 29 OK. `system-context.md` diagram 2 failed on an edge label containing `{provider}`. After quoting the label: 29 of 29 OK. (A first attempt from a `file://` page could not load the library: `ERR_BLOCKED_BY_CLIENT`.) |
| 8 | `find backend frontend .github -type f -newer docs/phase-status/phase-00.md` (excluding caches, `node_modules`, `db.sqlite3`) | 0 | 0 files: no application code or CI file changed in this phase |
| 9 | `./.venv/Scripts/python.exe -I docs/phase-status/checks/check_phase00.py docs/business` (regression) | 0 | `RESULT PASS (0 failing checks)` |
| 10 | Final run of command 6 after this report was completed | 0 | 22 passed, 0 failed, 0 skipped |

Checker coverage (C00–C21): YAML hazards; operation hygiene and CSRF on unsafe methods; `$ref` resolution; path parameters; idempotency header ↔ `x-idempotency-scope` ↔ [transactions.md §3](../architecture/transactions.md#3-idempotency); transaction IDs; permission keys against [role-matrix.md](../business/role-matrix.md); error codes across README, Problem schema, operations and prose; decision IDs; state diagrams and tables against OpenAPI enums; table ownership and references; deletion policy; cross-module FK cycle check; links and anchors; endpoints named in prose; workflow coverage; acceptance-test IDs; policy keys and example IMEIs; external OpenAPI 3.1 validation.

## 5 Acceptance checklist

| # | Item | Result | Evidence |
| --- | --- | --- | --- |
| G-01 | Every business-critical workflow has a sequence diagram | PASS | Workflow coverage table; C18; S1–S14 parse (command 7) |
| G-02 | Every workflow has state guards | PASS | [state-machines.md](../architecture/state-machines.md) tables list actor, guard, effects, error per transition; C12, C18. Reporting is read-only. |
| G-03 | Every workflow has owned tables | PASS | C13 (78 tables, ownership in modules.md = dictionary), C18 |
| G-04 | Every workflow has an API contract | PASS | 181 operations; C03–C09, C17, C18; C21 OpenAPI 3.1 validation |
| G-05 | Stock can be traced without ambiguity | PASS (self-assessed) | "Tracing stock and money" table; INV-01…08; lock order; unit and reservation machines. A human reviewer has not yet confirmed. |
| G-06 | Payment can be traced without ambiguity | PASS (self-assessed) | Attempt/intent machines; verification rule; late payment path S5; refund limit INV-13. A human reviewer has not yet confirmed. |
| G-07 | ERD and data dictionary delivered | PASS | [data-model.md](../architecture/data-model.md); C13–C15; ERDs parse |
| G-08 | State-machine documents delivered | PASS | 13 lifecycles; 7 diagrams parse and match enums (C12) |
| G-09 | `docs/architecture/*` and `docs/api/openapi.yaml` delivered | PASS | §3 artifact list |
| G-10 | No application code in this phase | PASS | Command 8: 0 changed files under `backend/`, `frontend/`, `.github/` |
| G-11 | Locking, constraints and idempotency proven on MySQL 8.4 | NOT RUN | Design only; tests CC-01…CC-13, AR-01…AR-11 are specified for Phase 03 onward |
| G-12 | Candidate library versions verified | NOT RUN | Pinned in Phase 03 per [technology.md](../architecture/technology.md) |
| G-13 | Owner review of the design and the proposed decisions it relies on | NOT RUN | Pending; see §7 |

**Gate verdict:** documentation gate PASS; owner review pending. Phase 02 should not start until the owner has reviewed this report and decided D-46 and D-47.

## 6 API examples

The contract carries examples for the key flows (all synthetic):

- `placeOrder` request examples `khqrDelivery` and `pickupPayAtStore` (`components.requestBodies.Checkout`).
- `Conflict` response examples `outOfStock`, `priceChanged`, `invalidTransition` (`components.responses.Conflict`).
- `Order` example in `components.schemas.Order` (a KHQR order awaiting payment with its reservation expiry).
- `GoodsReceiptInput` example with two accepted units and one quarantined unit; IMEIs are Luhn-valid test-range values starting `00`.
- `PosCashSaleRequest` example with a scanned unit and tendered cash.

No screenshots: this phase has no user interface changes.

## 7 Unresolved issues, risks and notes

**Decisions needed from the owner**

| # | Item | Why it matters now |
| --- | --- | --- |
| 1 | D-46: rebuild in the target layout (proposed) or evolve the existing build | Determines whether Phase 03 starts from a fresh `backend/apps/*` layout ([gap analysis](../architecture/existing-build-gap-analysis.md)) |
| 2 | D-47: initialise Git and phase branches | Nothing from Phase 00 or 01 is under version control yet |
| 3 | Review of the proposed defaults in [architecture/README.md](../architecture/README.md#phase-01-assumptions) | D-25 (custody at dispatch) and D-31 (used phones as unit listings) change the data model if reversed |

**Risks**

| # | Risk | Mitigation |
| --- | --- | --- |
| R1 | Drive C: has 0 bytes free. npm, pip and Docker default to C: for caches and temp files; Phase 03 installs will fail. | Free space on C: or point caches and temp to D: before Phase 03. Nothing was deleted from C: in this phase. |
| R2 | Several "unique where …" rules rely on MySQL functional unique indexes or stored generated columns, because Django partial unique constraints are not supported on MySQL. | Prove each one in Phase 03 with migrations on MySQL 8.4 (AR-05) and constraint tests (test plan §3). |
| R3 | The lock order and expiry algorithm are designed but not yet exercised under InnoDB. | Concurrency suite CC-01…CC-13 on MySQL with independent connections before any stock or payment feature is called done. |
| R4 | Payment provider, callback authentication and refund capability are unknown (D-35, D-37 blocked). | Adapter interface (ADR-0005) isolates the provider; refunds fall back to the manual workflow; `x-decision` markers show gated operations. |
| R5 | The contract is large (181 operations). Admin CRUD may change during the build. | Changes go through the drift check AR-07 and are reviewed, not silently accepted. |
| R6 | Khmer full-text search quality with MySQL FULLTEXT is unknown. | Evaluate in Phase 05; fallback options listed in technology.md §3. |
| R7 | The test-IMEI prefix `00` is used for synthetic identifiers. | Confirm against the GSMA reference before seeds are written (Phase 04). |

**Security notes**

- No secrets, credentials or real personal data were created or used. All examples are synthetic.
- Findings F-07 (published demo password in the README) and F-09 (local MySQL key files in `.runtime/`) from Phase 00 remain in the existing build. They were not changed in this design-only phase. The seed plan (test plan §10) removes the shared password in the new build.
- The design keeps device identifiers out of URLs (lookups use POST), masks identifiers by default, and restricts the mock gateway to development and test (startup check and 404 routes).

**Migration and rollback**

- No database, migration or configuration change was made. Rollback for this phase is removing the new files under `docs/`.
- The migration strategy for later phases is in [test-plan.md §11](../architecture/test-plan.md#11-migration-and-rollback-strategy) (expand → migrate → contract; backups before deploys; no data migration from the existing SQLite demo database).

**Housekeeping**

- `.runtime/tools-venv/` (gitignored) holds openapi-spec-validator for re-running C21. It can be deleted at any time; C21 then reports SKIP.
- `.claude/launch.json` received a temporary `mermaid-check` entry for command 7, removed afterwards; it is back to its two original entries.

## 8 Recommended commit message

To use once the repository exists (D-47):

```
docs(architecture): Phase 01 design, data model, state machines and API contract

Add the Phase 01 architecture set: nine ADRs, system context, 18-module
catalogue, ERD and data dictionary with invariant matrix, state machines,
transaction and locking rules, sequences S1-S14, test plan, technology
notes, existing-build gap analysis, API conventions and the OpenAPI 3.1
contract, plus a read-only consistency checker and the gate report.

Design only; no application code changed.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
```
