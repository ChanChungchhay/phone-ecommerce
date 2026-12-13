# SMCS architecture test plan

**Phase:** 01 — Architecture
**Status:** Proposed. This plan defines the tests that keep the architecture honest. Tools are pinned in Phase 03 ([technology.md](technology.md)); tests are written in the phase that builds each module. Acceptance test IDs (AT-…) come from [traceability.md](../business/traceability.md).

## 1 Test levels

| Level | Tool (candidate) | Database | Runs in CI | Purpose |
| --- | --- | --- | --- | --- |
| Unit | pytest | none or in-memory fakes | every push | Pure rules: money, pricing, state tables, Luhn, label derivation |
| Service / integration | pytest + pytest-django | MySQL 8.4 (CI service container) | every push | Transactions, constraints, permissions, idempotency |
| Concurrency | pytest-django `TransactionTestCase`, threads with separate connections | MySQL 8.4 only | every push (marked `concurrency`) | Locking and race conditions (§4) |
| API contract | pytest + OpenAPI schema validation | MySQL 8.4 | every push | Responses match [openapi.yaml](../api/openapi.yaml) |
| Architecture | import-linter, custom checks | none | every push | Module boundaries, migrations, schema drift |
| Frontend unit | Vitest | none | every push | Components, stores, formatting, i18n keys |
| End-to-end | Playwright | MySQL 8.4 + mock gateway | every push for smoke, nightly for full | UAT-01…UAT-12 journeys |
| Accessibility | axe via Playwright | — | nightly | WCAG 2.2 AA checks on key pages |

SQLite is not used for any test that touches stock, payments or locking: its locking model differs from InnoDB and would hide the races these tests exist to catch.

## 2 Architecture checks

| ID | Check | How | Fails when |
| --- | --- | --- | --- |
| AR-01 | Layer contract | import-linter `layers` contract over `apps.*` in the order of [modules.md](modules.md) | A lower layer imports a higher one |
| AR-02 | Public surface only | import-linter `forbidden` contracts: other modules may import only `services`, `selectors`, `events`, `errors` of a module | Cross-module import of `models` or internals |
| AR-03 | Table ownership | Test lists every model's `db_table` and compares with the owner column in [data-model.md](data-model.md) | A table not in the data model, or in the wrong app |
| AR-04 | Migrations complete | `manage.py makemigrations --check --dry-run` | Model changes without migrations |
| AR-05 | Migrations apply | Fresh MySQL 8.4 schema: `migrate` from zero; then `migrate <app> <previous>` and forward again for reversible migrations of the change | Migration error or irreversible migration not flagged |
| AR-06 | Cross-module FK graph is acyclic | Script builds the app-level FK graph from model metadata | A cycle |
| AR-07 | Schema drift | drf-spectacular generates the schema; a script compares paths, methods, operationIds, required request fields and response codes with [openapi.yaml](../api/openapi.yaml) | Unreviewed difference |
| AR-08 | Idempotency coverage | Every view whose operation has `x-idempotency-scope` uses the idempotency decorator; test sends a request without the header | Missing `400 IDEMPOTENCY_KEY_REQUIRED` |
| AR-09 | Append-only tables | In the MySQL CI service the runtime user has only `SELECT, INSERT` on AO tables; a test attempts UPDATE/DELETE | Statement succeeds |
| AR-10 | Deploy settings | `manage.py check --deploy` with staging settings; startup check refuses the mock gateway and debug in production | Warnings or mock enabled |
| AR-11 | No external calls under lock (AT-BR09-5) | Gateway, email and Telegram adapters assert that no transaction is open (`connection.in_atomic_block` is false) when called | Adapter called inside `atomic()` |

## 3 Invariant tests

Each invariant in [data-model.md §4](data-model.md#4-invariant-enforcement) has two tests where it has DB enforcement: one that the service refuses the violation with the documented error, and one that a raw SQL write violating it is rejected by MySQL (`IntegrityError` or `CHECK` failure). The nightly `reconcile_stock` job is tested by corrupting a balance in a test database and asserting a `inventory.reconciliation_mismatch` event.

## 4 Concurrency tests (MySQL, independent connections)

Each test starts two or more threads, each with its own database connection, synchronized with a barrier so the critical sections overlap. Every test asserts final balances, unit statuses, movement counts and that exactly the expected number of operations succeeded.

| ID | Scenario | Expected | Sequence | AT |
| --- | --- | --- | --- | --- |
| CC-01 | POS cash sale and online checkout on the last unit | Exactly one succeeds; other gets `OUT_OF_STOCK`; available = 0, never negative | S1 | AT-BR09-2 |
| CC-02 | Ten concurrent checkouts on 3 units of a quantity item | 3 succeed, 7 `OUT_OF_STOCK`; reserved = 3 | S1 | AT-BR09-2 |
| CC-03 | Checkout reserving variants A,B while another reserves B,A | Both complete or one fails cleanly; no deadlock beyond retry; locks in global order | S1 | AT-BR09-3 |
| CC-04 | Verified callback racing the expiry job | Either captured with stock kept, or expired then `LATE_PAYMENT` exception; never captured and released silently | S5 | AT-BR24-3, AT-BR09-4 |
| CC-05 | Same callback delivered twice concurrently | One `APPLIED`, one `DUPLICATE`; one capture | S4 | AT-BR23-4 |
| CC-06 | Same checkout request with the same Idempotency-Key concurrently | One order; second replays it | S2 | AT-BR10-3 |
| CC-07 | Two approvers approving refunds that together exceed the captured amount | One succeeds; the other `INVALID_TRANSITION`/`CONFLICT`; refunded ≤ captured | S10 | AT-BR20-4 |
| CC-08 | Two receipts posting the same IMEI | One succeeds; other `IDENTIFIER_CONFLICT`; one unit | S9 | AT-BR07-1 |
| CC-09 | Cancel and dispatch on the same order | One wins; no shipped unit on a cancelled order | S12 | AT-BR15-1 |
| CC-10 | Double-click pickup handover with different keys | One handover; second `INVALID_TRANSITION` | S8 | AT-BR14-2, AT-BR17-3 |
| CC-11 | Two cashiers opening a shift on one register | One open shift | S13 | AT-BR18-4 |
| CC-12 | Count approval while a sale happens on a counted variant | Sale applies; count line reports "moved during count"; no lost update | — | AT-BR08-5 |
| CC-13 | Two returns for the last returnable unit of a line | One accepted; Σ returned ≤ sold | S10 | AT-BR20-4 |

Deadlock handling (`1213`) and lock-wait timeouts (`1205`) are asserted by injecting a forced deadlock in a test and checking the operation retries and then succeeds or fails with `CONFLICT`.

## 5 State machine tests

For each machine in [state-machines.md](state-machines.md) (order, fulfillment, reservation, allocation, unit, attempt, intent, refund, COD remittance, shift, purchase order, return, adjustment, count, exception), a table-driven test enumerates **every state × every command**:

- allowed pairs reach the target state, write history and produce the listed effects;
- every other pair returns `409 INVALID_TRANSITION` with `current_state` and `allowed_actions`, and changes nothing (row versions and movement counts unchanged);
- guards are tested individually (for example O9 waits until both handover and payment are true, in either order).

The customer label table (§1.3) is tested with one case per row plus precedence cases.

## 6 Idempotency tests

For every operation with `x-idempotency-scope` in [openapi.yaml](../api/openapi.yaml):

1. Same key, same body → same status and body, `Idempotent-Replayed: true`, no second effect (row and movement counts).
2. Same key, different body → `409 IDEMPOTENCY_KEY_REUSED`.
3. Missing key → `400 IDEMPOTENCY_KEY_REQUIRED`.
4. Same key, different principal → independent.
5. Business rejection (for example `OUT_OF_STOCK`) is not stored: the same key succeeds after stock is added.

The list of operations is read from the OpenAPI file so new operations are covered automatically.

## 7 Permission tests

The permission matrix in [role-matrix.md](../business/role-matrix.md) is turned into a fixture. For every staff operation (its `x-permission`) and every role, the test asserts allowed or `403`. Additional cases:

- customer A reading customer B's order, receipt, return or warranty → `404`;
- requester approving their own adjustment, refund or count → `403`/`409`;
- discount or refund above the actor's limit → `403 APPROVAL_REQUIRED`;
- removing the last owner → `409 CONFLICT`;
- identifier masking: without `devices.view_identifier` only last 4 digits appear in every staff DTO;
- every access to customer PII and every export writes an audit event.

## 8 Payment tests with the mock gateway

The mock adapter implements the same interface as real adapters and supports the outcomes in the `MockSimulation` schema: `PAID`, `FAILED`, `EXPIRED`, `PAID_LATE`, `DUPLICATE_CALLBACK`, `AMOUNT_MISMATCH`, `CALLBACK_LOST`, `STATUS_TIMEOUT`. Each outcome has an end-to-end test through the real webhook path and status-query verification, asserting order, intent, attempt, reservation and exception states. A test asserts that a client-side redirect or a client-supplied "paid" flag never changes payment state.

Sandbox tests against a real provider run only in Phase 08 with sandbox credentials supplied by the owner (D-35); they are reported NOT RUN until then.

## 9 Security tests (architecture-relevant)

CSRF required on unsafe methods; session rotation on login; rate limits on login, checkout, attempt creation and pickup lookup; webhook authentication failure stores `REJECTED` and changes nothing; `/dev/*` returns 404 with production settings; CSV export neutralizes cells starting with `=`, `+`, `-`, `@`; image upload rejects non-images and strips metadata; error bodies never contain stack traces or SQL; identifiers never appear in URLs (lookups use POST).

## 10 Seed and fixture plan

| Rule | Detail |
| --- | --- |
| Synthetic only | No real customer, supplier or device data in seeds, fixtures or tests. Names and phone numbers are clearly fictional. |
| Device identifiers | Generated 15-digit IMEIs that pass the Luhn check, built from the prefix `00` reserved for test IMEIs and a running serial; the prefix choice is confirmed against the GSMA reference before Phase 04. Never copied from a real device. |
| Payment data | Mock gateway references only (`MOCK-…`); no real merchant IDs, keys or account numbers. |
| Media | Placeholder images flagged `is_placeholder = true` until licensed media exist (D-03). |
| Factories | One factory per aggregate; stock created only through `inventory` services so movements and balances agree. |
| Scenarios | Named seed scenarios: `demo` (catalog and stock for demos), `uat` (data for UAT-01…12), `perf` (volume for performance tests). Seeding refuses to run in production. |
| Staff accounts | Seeded staff accounts get random passwords printed once to the console of the person seeding; no shared demo password is published (fixes F-07). |

## 11 Migration and rollback strategy

| Topic | Rule |
| --- | --- |
| DDL is not transactional | MySQL commits each DDL statement implicitly; a failed multi-statement migration can leave a partial schema. Migrations are kept small (one concern each) and reviewed with `sqlmigrate`. |
| Expand → migrate → contract | Additive change first (new nullable column or table), deploy code that writes both, backfill, switch reads, then remove the old structure in a later release. |
| Data migrations | Idempotent, batched, restartable; never inside the same migration as DDL on the same table. |
| Online DDL | Prefer `ALGORITHM=INSTANT` or `INPLACE, LOCK=NONE` where MySQL allows; large table changes are scheduled outside opening hours. |
| Backups | Logical backup before every production deploy that includes migrations; restore drill before go-live (Phase 10). |
| Rollback | Prefer forward fix. Code rollback is safe when the previous release is compatible with the expanded schema; schema rollback means restore from backup and is an owner decision. |
| Existing build data | Not migrated: it is demo data in SQLite (F-06). The new schema starts empty (D-46 proposed default). |

## 12 Gate evidence per later phase

Each build phase's gate report lists: test counts by level, the concurrency suite result on MySQL 8.4, schema drift result (AR-07), migration check results, and any test marked skipped with its reason.
