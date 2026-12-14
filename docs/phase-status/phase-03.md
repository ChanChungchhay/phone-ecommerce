# Phase 03 gate report: repository, development environment and CI foundation

**Date:** 2026-12-14
**Branch:** `phase/03-foundation` (from baseline commit `523beff` on `main`). Committed as `0dcf293` on 2026-12-14; not merged into `main` yet.
**Status:** Local checks pass (§4). Migrations also ran on the local MySQL 8.0 server (§4a). Two items are configured but **NOT RUN** locally because the owner chose CI only and Docker is not installed: frontend lint and unit tests under the real tools, and the Compose stack. CI has not run yet because the repository has no remote (§5, §7).

## 1 Objective and requirement IDs

Phase 03 gives the project a maintainable repository and a runnable development environment. Under owner decision D-46 (§2), the existing working build is kept, and Phase 03 completes the foundation around it instead of creating a new skeleton. No commerce features were added.

Requirements: **NFR-04** Architecture (AT-NFR04-3: CI runs lint, type check, tests and build), **NFR-05** Security (AT-NFR05-2: secret and dependency scans in CI), **NFR-06** Operations (health and readiness endpoints, request IDs, structured logs).

## 2 Owner decisions

Recorded in the [decision register](../business/decision-register.md) as Approved on 2026-12-14:

| Decision | Question put to the owner | Owner's written answer |
| --- | --- | --- |
| D-46 existing build | "Start Phase 03 as a check of what already exists?" The question followed an explanation that the build would not be rebuilt, and that the single app and its libraries would be documented as the chosen setup. | "Yes, start Phase 03" |
| D-47 version control | Commit the 323 current files as the unchanged starting point on `main`, then work on `phase/03-foundation`? | "Yes, commit baseline" |
| Dev tool downloads | Download ESLint, Prettier, Vitest (npm) and Ruff (PyPI), about 80 MB? | "No, CI only" |

[ADR-0010](../architecture/adr/ADR-0010-evolve-existing-build.md) records D-46 and marks [ADR-0009](../architecture/adr/ADR-0009-frontend-workspace.md) (three separate frontend apps) as superseded in part.

Assumptions:

- No technical lead is designated, so D-46 and D-47 carry the owner's approval only.
- The downloads answer covers new package files. Using tools already on this machine (TypeScript, Ruff 0.12.7 in the system Python) and reading version metadata from the npm and PyPI registries were treated as allowed.
- During the phase, no MySQL account was available to Claude. Afterwards the owner created one and ran the migrations themselves (§4a).

## 3 Changes

| Area | Files | What changed |
| --- | --- | --- |
| Git | `.gitignore`, `.gitattributes` (new) | Repository created; baseline commit on `main`. The stray `backend/venv/` and `.claude/settings.local.json` are ignored. Text is stored as LF, and shell scripts, Dockerfiles and Nginx templates stay LF on Windows. |
| Safe debug default | `backend/smcs/settings.py`, `backend/manage.py`, `deploy/backend.Dockerfile` | Debug now defaults to off. `manage.py` turns it on for local commands, and the Docker image sets `DJANGO_DEBUG=0`. Staging already set it off. |
| Request IDs and errors | `backend/smcs/observability.py` (new), `backend/smcs/urls.py` | `X-Request-ID` on every response (a plain upstream ID is kept). Unhandled API errors return an RFC 9457 problem document with `code` and `request_id`. |
| Logging | `backend/smcs/logs.py` (new) | JSON lines when debug is off, readable lines locally. Every line carries the request ID. Secrets, tokens, pickup codes and email addresses are redacted, including in tracebacks. Only 5xx responses are logged by `django.request`. |
| Health | `backend/smcs/health.py` (new) | `/health/` unchanged (process and database). New `/health/ready/` also requires applied migrations and returns 503 otherwise. |
| MySQL | `backend/smcs/settings.py` | Connections and the test database use `utf8mb4`; strict mode kept. UTC storage and business time zone documented. |
| Backend tests | `backend/smcs/tests.py` (new), `backend/commerce/test_security.py` | 13 new tests. One Phase 16 test assumed debug was on by default, so it now sets `DJANGO_DEBUG=1` explicitly (same intent). |
| Lint | `ruff.toml` (new), `backend/requirements-dev.txt` (new), `backend/commerce/commerce_views.py`, `docs/phase-status/checks/check_phase00.py`, `check_phase01.py` | Ruff rules E, W and F (line length left to the formatter). Fixed the 5 findings: 1 unused import and 4 style issues in the Phase 00/01 check scripts. |
| Frontend tooling | `frontend/eslint.config.js`, `.prettierrc.json`, `.prettierignore`, `vitest.config.ts` (new); `package.json`, `tsconfig.json` | Scripts `typecheck`, `lint`, `test`, `format`, `format:check` and `tools:install`, which installs exact pins without changing the lockfile. Test files are excluded from the app type check. |
| Frontend tests and errors | `frontend/src/access.test.ts`, `api.test.ts` (new); `frontend/src/api.ts` | 11 unit tests for permissions, admin sections, status tones and error text. For a problem response, the UI now shows its message and request ID instead of every field. |
| CI | `.github/workflows/ci.yml` | New `secrets` job. Frontend job adds type check, lint, unit tests and `npm audit`. Backend job adds Ruff, pip-audit and the deploy config tests. Timeouts and cancel-on-new-push added. |
| Compose | `compose.yaml` | Health checks for the backend (`/health/ready/`) and web services. Web waits for a healthy backend. |
| Secret scan | `scripts/check_secrets.py` (new) | Fails on tracked `.env` files, keys, databases and high-confidence token formats. |
| Docs | `docs/development.md` (new), `README.md`, ADR-0010 (new), ADR-0009, `docs/architecture/README.md`, `technology.md`, `existing-build-gap-analysis.md`, decision register | Windows setup, low-resource option, ports, configuration by environment, logs and errors, checks and pins, test data, API schema, Git workflow and troubleshooting. Decisions and pins recorded. |
| Phase check | `docs/phase-status/checks/check_phase03.py` (new) | Read-only consistency check for this report's claims. |

No outside changes appeared during this phase: every modified file is listed above, and no new phase report appeared in `docs/phase-status/`.

## 4 Commands and exit status

All commands ran on 2026-12-14 on the development machine (Windows 11, Python 3.12.10, Node 25.4.0).

| Command | Exit | Result |
| --- | --- | --- |
| `git init -b main`; baseline commit; `git switch -c phase/03-foundation` | 0 | Commit `523beff`, 323 files |
| `python -I scripts/check_secrets.py` | 0 | 0 problems in 341 tracked files (final run). A planted fake GitHub token in a scratch file was reported, then removed. |
| `manage.py check` | 0 | No issues |
| `manage.py test smcs` (first run) | 1 | 2 failures: redaction missed the token after `Authorization: Token`, and `DJANGO_SECRET_KEY=` values. Pattern fixed. |
| `manage.py test` (first full run) | 1 | 66 tests, 1 error: the Phase 16 settings test assumed debug on by default. Fixed. |
| `manage.py test` (final) | 0 | 66 tests OK, 3 skipped (MySQL-only locking tests) |
| `python -m unittest discover -s ../deploy -p "test_*.py"` | 0 | 7 tests OK |
| `ruff check .` (Ruff 0.12.7, already installed; CI pins 0.17.7) | 0 | All checks passed, after fixing 5 findings |
| `tsc --noEmit` (app) | 0 | Pass |
| `tsc` over `src/*.test.ts` with a temporary Vitest type stub | 0 | Pass |
| Unit tests through a local stand-in for Vitest (`.runtime/phase03/run-unit-tests.cjs`) | 0 | 11 passed, 0 failed |
| `npm audit --omit=dev --audit-level=high`; `npm audit` | 0 | 0 vulnerabilities |
| Fresh copy (`git archive` of the branch's tree into `.runtime/phase03/fresh`): `manage.py check`, `makemigrations --check --dry-run`, `migrate`, `seed_demo` | 0 | New SQLite database migrated and seeded |
| Fresh copy: `runserver 127.0.0.1:8013`, then `curl` | — | `/health/` 200, `/health/ready/` 200 `{"status": "ready", ...}`, catalog API 200, each with `X-Request-ID`. An upstream ID `probe-phase03-0001` was kept. |
| Fresh copy: `spectacular --validate --fail-on-warn`; `smcs_ops_status --strict` | 0 | Schema valid; ops status clean |
| Fresh copy: `npm ci --offline` with the default cache, then with `.runtime/npm-cache` | 1 | `ENOTCACHED`: neither cache holds every locked package, and downloading was not approved. Packages were linked from the main checkout instead. |
| Fresh copy: `tsc --noEmit` | 0 | Pass |
| Fresh copy: `vite build` (two attempts) | 1 | Out of memory, with 477 MB and then 543 MB of free commit memory |
| `diff -rq` fresh `frontend/` vs working tree (excluding `node_modules`, `dist`, line endings) | 0 | Identical inputs |
| `vite build` in the working tree (`--max-old-space-size=384`) | 0 | Built in 4.82 s (index JS 374.44 kB, CSS 63.52 kB) |
| `vite preview --port 4180`, then `curl` `/`, `/shop`, `/pos`, `/admin`, `/account`, and the POS and admin chunks | — | All 200 |
| `check_phase00.py`, `check_phase01.py`, `check_phase02.py` | 0 | Still pass after the decision-register and script edits |
| `check_phase03.py` | 0 | 79 passed, 0 failed |

### 4a MySQL run by the owner (2026-12-14, after the checks above)

The owner created the `smcs` database (utf8mb4) and a local-only `smcs` account in MySQL Workbench on the MySQL 8.0 service (`MySQL80`, port 3306). They then ran these in their own PowerShell window with the `DB_*` variables from [development.md](../development.md):

| Command | Result (owner's terminal output) |
| --- | --- |
| `manage.py migrate` | All 28 migrations applied (`contenttypes`, `auth`, `commerce` 0001–0003, `admin`, `authtoken`, `operations` 0001–0003, `sessions`), each `OK` |
| `manage.py seed_demo` | `Sample accounts and catalog are ready.` |
| `manage.py runserver 127.0.0.1:8000` | System check: no issues. Log lines use the new format with the request-ID field. |

Claude then requested `/health/ready/` (`{"status": "ready", "checks": {"database": true, "migrations": true}}`) and `/api/v1/catalog/products/` (200). The 3 MySQL-only locking tests have not been run locally; they run in CI.

## 5 Acceptance checklist

| Gate item | Status | Evidence |
| --- | --- | --- |
| Inspect existing files and preserve them | PASS | Baseline commit of the unchanged build. Edits to existing files are listed in §3. |
| Workspace for storefront, POS, admin and shared code, or a documented equivalent | PASS (documented equivalent) | ADR-0010: one Vite app with lazy POS and admin chunks. Shared code lives in `api.ts`, `access.ts` and `ui.tsx`. |
| TypeScript strict, Vite | PASS | `tsconfig.json` strict; type check and build pass |
| Tailwind | NOT ADOPTED | ADR-0010 point 4: adopted only when a phase needs it |
| ESLint, Prettier, Vitest configured | PASS (config); NOT RUN locally | Configs and pinned versions in place. The unit tests passed under a local stand-in. The real tools run in CI (owner: CI only). |
| Django settings: dev, staging and production separated; safe debug defaults | PASS | One settings module driven by environment variables (development.md §4). Debug off by default for served code; `SettingsDefaultTests`. |
| DRF, Python lint and formatting, OpenAPI tooling | PASS (lint); formatting deferred | Ruff E/W/F passes. `ruff format` and Prettier adoption are planned as formatting-only commits. `spectacular --validate` passes. |
| pytest | NOT ADOPTED (documented) | Django's test runner kept (development.md §6) |
| MySQL utf8mb4, strict mode, UTC storage, business time zone | PASS (config) | Settings and tests; runs on MySQL in CI only |
| Migrations run on MySQL | PASS | §4a: all migrations applied by the owner on local MySQL 8.0; readiness confirmed. CI also runs them on MySQL 8.4. |
| Compose services with health checks, volumes and example config | PASS (config); NOT RUN | Health checks added. Docker is not installed on this machine. |
| Windows PowerShell setup, prerequisites, ports, troubleshooting, low-resource option | PASS | [development.md](../development.md) |
| `.env.example`, `.gitignore`, lockfiles, migrations baseline, seed command | PASS | Existing files kept, `.gitignore` extended. `package-lock.json` unchanged. Fresh copy migrated and seeded. |
| Dev tool versions in lockfiles | PARTIAL | Exact direct pins only. Lockfile entries and Python hashes need downloads the owner deferred. |
| API health endpoint and frontend route shells | PASS | Fresh copy: `/health/`, `/health/ready/` and catalog 200. Built app shells and chunks 200. |
| No secrets in source | PASS | Secret scan, plus a manual pattern scan of all 323 baseline files |
| CI: lint, type check, frontend tests and build, backend tests and migration checks on MySQL, secret and dependency checks | PASS (config); NOT RUN | `ci.yml` covers each item. There is no Git remote, so it has never run. The first push will be its first run. |
| Git branching and review flow documented | PASS | development.md §7 |
| Error response and request ID pattern | PASS | `ServerErrorTests`, `RequestIdTests`, fresh-copy `curl`. 4xx responses still use DRF's shape (§7). |
| Structured logging with redaction | PASS | `RedactionTests` |
| Health and readiness endpoints | PASS | `HealthTests`, fresh copy |
| Fixture and factory strategy; baseline smoke tests | PASS | development.md §6 "Tests and test data"; foundation tests and the Phase 16 smoke scripts |
| Fresh checkout setup verified | PARTIAL | Backend fully verified on a fresh copy, reusing the existing `.venv`. Frontend: `npm ci` was blocked offline, and the build hit low memory; the identical working tree built. |
| No commerce functionality added | PASS | Only foundation code. The one UI change is the error text for problem responses. |

## 6 API examples

```text
GET /health/ready/                                   → 200 {"status": "ready", "checks": {"database": true, "migrations": true}}
GET /health/ready/ (a migration pending)             → 503 {"status": "not_ready", "checks": {"database": true, "migrations": false}}
GET /health/  with X-Request-ID: probe-phase03-0001  → 200, X-Request-ID: probe-phase03-0001
GET /api/v1/... (unhandled error)                    → 500 application/problem+json
    {"type": "about:blank", "title": "Server error", "status": 500, "code": "SERVER_ERROR",
     "detail": "The server could not complete the request. Quote the request ID if you contact the store.",
     "request_id": "<same as the X-Request-ID header>"}
```

## 7 Unresolved issues, risks and notes

### Open items for the owner

1. **Commit Phase 03.** The changes are on `phase/03-foundation` and uncommitted.
2. **Add a Git remote** (GitHub) so CI runs for the first time. The new lint and test jobs were written without running the real tools, so the first run may report findings to fix. In particular, ESLint 10 and typescript-eslint rules have never run against this code.
3. **Approve the dev tool downloads** later, to run lint and tests locally and to pin them in `package-lock.json`.
4. **The 3 MySQL-only locking tests** can now run locally against the `smcs` account (`manage.py test` with the `DB_*` variables). They have not been run yet.

### Known gaps carried forward

- **4xx error shape:** existing endpoints keep DRF's error shape. Moving them to problem documents with stable codes changes the frontend's error handling, so it belongs to the phase that reworks each module.
- **Frontend API types:** they are hand-written, not generated from OpenAPI (AT-NFR04-2).
- **Formatting:** Ruff format and Prettier are not adopted yet (39 Python files would be reformatted).
- **Action pins:** GitHub Actions use major-version tags, not commit SHAs.
- **Staging header:** the staging Nginx doesn't pass its own request ID yet. Adding `proxy_set_header X-Request-ID $request_id;` would tie Nginx and Django logs together (Phase 17 files, not changed here).

### Risks

- **Debug default change:** anything that starts Django through WSGI without `DJANGO_DEBUG` now stops with a clear `ImproperlyConfigured` error instead of running in debug. The outside servers on ports 5173 and 8000 use `runserver` through `manage.py` and are not affected. They were left running and not restarted.
- **Memory:** the development machine runs out of memory for builds when less than about 600 MB is free (development.md §2).
- **CI never run:** CI passing is not proven until the first push.

### Security notes

- Logs now redact credentials, tokens and email addresses, and server errors no longer return HTML to API clients.
- An upstream request ID is accepted only if it is 8 to 64 letters, digits or hyphens, so it cannot inject log lines.

### Migration and rollback

- No database migration in this phase.
- To roll back, return to `main` (baseline `523beff`), or revert the Phase 03 commit once it exists.

## 8 Recommended commit message

```text
Phase 03: repository, environment and CI foundation

Keep and evolve the existing build (D-46, ADR-0010) and add the
foundation around it: request IDs, redacted structured logs, problem
JSON for API server errors, a readiness endpoint, debug off by default
for served code, utf8mb4 MySQL settings, Ruff/ESLint/Prettier/Vitest
configuration with pinned versions, unit tests, CI lint, test, secret
and dependency checks, Compose health checks, and the development guide.
```
