# Phase 09 payment core and reconciliation

**16 December 2026 · Local mock gate passed.** The simulation has no bank connection. Sandbox access, production transactions and deployment are outside this gate.

**Branch:** `phase/08-checkout`. Committed on 2026-12-16 in one commit with Phases 08 and 10 as "Phases 08-10: checkout, verified payments and ABA PayWay KHQR gate", because the three phases change the same files; not merged into `main` yet.

## 1 Objective and requirements

Implement server-verified simulated payments, safe retries, independently tracked refunds and staff reconciliation across the storefront and POS. This covers BR-22 through BR-26, the payment portions of BR-18 through BR-20 and the relevant NFR-05 controls. Phase 08 supplies the order, pricing, cancellation and stock reservation behavior.

## 2 Assumptions and scope

- Changes build on the existing uncommitted Phase 08 checkout. Its hold durations, single-currency orders, permissions and cancellation window remain in effect.
- The original order number identifies the reservation. Each order has one immutable intent. The order carries the aggregate status. Attempts, events, refunds, statement entries and stock movements have separate identities.
- Authorized payment staff choose scenarios in development. Customers and cashiers can check status and retry eligible payments. Only a verified receipt confirms an order. The QR illustration is intentionally non-payable.
- One statement line per capture or completed refund is supported. The preview separates currencies and uses the Phnom Penh business day. Bank imports, fees, netted settlement batches and live dispute handling remain outside this simulation.
- No owner decision, provider approval or deployment is implied by these tests.

## 3 Changes

| Area | Implementation |
| --- | --- |
| Schema | `commerce/migrations/0008_payment_core.py` backfills intents, previous completed refund dates and existing mock references. The migration queues uncertain attempts for verification. |
| Payment service | `commerce/gateways.py` defines the adapter and independent mock ledger. `payments.py` verifies identity, handles events, retries and refunds, and tracks exceptions. `services.py` stages work in the stock or order transaction and dispatches after it ends. |
| Worker | `payment_jobs.py` and `reconcile_payments` use durable jobs, bounded backoff, recoverable leases and the same provider key on refund retries. |
| Reconciliation | `reconciliation.py`, its views and URLs, and `operations/views.py` share settlement and courier evidence. `operations/reports.py` separates verified receipts from fulfilled revenue and excludes duplicate-charge refunds from sales. |
| API and deployment | The [API guide](../api/README.md#phase-09-payment-api) and [ADR 0005](../architecture/adr/ADR-0005-payment-gateway-adapter.md) describe the implemented contract. The environment, debug mode and enable switches gate mock routes, services and worker execution. |
| Frontend | Checkout, order detail, POS and Admin → Payments use the same backend. The changes include Khmer and English, both themes, backend-derived expiry, offline recovery, retry, evidence forms and status history. |

## 4 Verification

Commands ran in Windows PowerShell from the project root. The MySQL runner and temporary outputs were kept under the ignored `.runtime/phase09` directory. The project CI workflow uses a dedicated MySQL service. To repeat on another machine, configure a dedicated test database as in the [development guide](../development.md) and run the same Django suite with `DB_ENGINE=mysql`.

| Command | Exit | Result |
| --- | --- | --- |
| `.\.venv\Scripts\python.exe backend\manage.py check` | 0 | No system check issues |
| `.\.venv\Scripts\python.exe backend\manage.py makemigrations --check --dry-run` | 0 | No pending model changes |
| `.\.venv\Scripts\python.exe backend\manage.py migrate --noinput` and `migrate --check` | 0 | Applied 0008 locally after testing a backup copy. Six existing orders, six intents, three verification jobs. |
| `.\.venv\Scripts\python.exe backend\manage.py test commerce operations --parallel 1 --noinput` | 0 | SQLite, 205 discovered, 194 passed, 11 MySQL-only skips |
| `& .\.runtime\phase09\mysql\test.ps1 commerce operations --parallel 1 --noinput` | 0 | MySQL 8.0.42, 205 passed, no skips. The isolated instance was shut down after verification. |
| `.\.venv\Scripts\python.exe docs\phase-status\checks\check_phase09.py` | 0 | Both deployment profiles rejected simulation with both flags enabled. The focused SQLite suite passed 36 checks, with two InnoDB skips. |
| `.\.venv\Scripts\python.exe docs\phase-status\checks\check_phase08.py` | 0 | 84 previous-phase checks passed |
| `.\.venv\Scripts\python.exe backend\manage.py spectacular --validate --fail-on-warn --file .runtime/phase09/schema.yml` | 0 | No warnings or errors |
| `ruff check backend/commerce backend/smcs backend/operations docs/phase-status/checks/check_phase08.py` | 0 | Clean |
| `.\.venv\Scripts\python.exe scripts/check_secrets.py` and `git diff --check` | 0 | No tracked secret patterns or whitespace errors |
| `npm.cmd --prefix frontend run tools:install` | 0 | Installed the pinned development tools with the existing project script |
| `npm.cmd --prefix frontend run typecheck` and `npm.cmd --prefix frontend run build` | 0 | TypeScript and Vite production build passed |
| `npm.cmd --prefix frontend run test -- --maxWorkers=2` | 0 | 51 tests passed across six files |
| `npm.cmd --prefix frontend run lint` | 0 | Seven existing React hook dependency warnings, zero errors |

The first MySQL run exposed two negative-value assertions in the inventory tests. MySQL rejects a negative unsigned field with error 1264 before evaluating the check constraint. The corrected test requires that exact error on MySQL and still checks unchanged balances and quarantine counts. The first schema run found a duplicate operation ID for the payment list and detail. The list now has a distinct operation ID. Both reruns passed.

### Browser checks

Temporary Chrome sessions used synthetic stores on isolated SQLite databases. Local evidence is in `.runtime/phase09/`.

- Online order → failed attempt → retry → timeout → verified success. The customer confirmation request returned 403. The order remained unfulfilled. On-hand stock stayed at 91 and reserved stock changed from 0 to 1.
- POS demo → cashier confirmation refused → owner simulation → cashier handover. Payment left stock reserved. Handover changed on-hand stock from 91 to 90 exactly once.
- Admin review → timeout → verified success → mismatched settlement → evidence acknowledgment. Checked payment pages in light and dark themes at widths from 320 to 1440 pixels in both languages.
- Refund form hidden on a paid active order. After cancellation a failed refund left the balance due. A new reference completed the refund. Both statuses were visible in Khmer at 360 pixels.

## 5 Acceptance

| Check | Result and evidence |
| --- | --- |
| Verified success only, no duplicate sale or stock deduction | Pass. Independent lookup, signature rejection, stale and duplicate events, repeat checkout and concurrent callback tests. |
| Final failure, pending, expiry and late success | Pass. Clock expiry alone retains uncertain stock. A charge after release creates a review without reopening the order. |
| Mismatched reference, merchant, currency or amount | Pass. Receipt checks reject each mismatch and retain the reservation. |
| Timeout, lost responses and worker recovery | Pass. Create timeout looks up the original reference. Concurrent workers lease once. Refund recovery reuses the original key. |
| Duplicate charge and partial, failed or repeated refund | Pass. An extra receipt has its own refund. Full and partial limits, evidence, decline, unknown outcome and replay are covered. |
| Cash, COD, pickup and reconciliation | Pass. Deferred methods start unpaid. Collections, remittances, daily variance, closing counts and separate currencies are covered. |
| Permission and production boundary | Pass. Object scoping and role checks are exercised. Staging and production lack the simulator routes and adapter. |
| Sandbox, live funds, public deployment, external CI and owner UAT | Not run. No external payment integration was attempted. |

## 6 Run and recover

Start the app using the [Windows instructions](../../README.md#run-locally-on-windows). Follow the [simulation and reconciliation guide](../payments.md) for staff scenarios, evidence, scheduled verification, exception handling and resuming a job. The worker is a one-shot management command. No recurring task was installed.

## 7 Migration and remaining risks

Back up the database before migration. A local copy passed `0007 → 0008 → 0007 → 0008` with matching original orders, payment rows, refunds, stock balances and movements and no broken foreign keys. Before new payment activity, rollback can use `python backend/manage.py migrate commerce 0007` with the previous application version. Reversing drops the new ledger tables. After new activity, retain the database, pause the worker and reconcile the new records before a forward repair or coordinated restore. Reversing the schema cannot reverse a payment.

Provider eligibility, official sandbox contracts, real signatures and settlement rules require a separate review. No payment provider, production credentials or bank API has been configured.

**Suggested commit** — `Implement verified demo payments, durable refunds and staff reconciliation`
