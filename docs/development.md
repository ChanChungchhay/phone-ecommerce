# Development environment and workflow

**Phase:** 03 — Repository, development environment and CI foundation
**Applies to:** Windows 11 with PowerShell and VS Code. The same commands work in a POSIX shell with `/` paths.

This guide gets a fresh checkout running, explains the configuration for each environment, and describes the checks that CI runs. The [README](../README.md) has the short version.

## 1 Prerequisites

| Tool | Version | Needed for |
| --- | --- | --- |
| Git | 2.4x or later | Version control |
| Python | 3.12 (CI and Docker use 3.12) | Django API |
| Node.js | 22 LTS (CI and Docker); 24 or later also works | React app |
| VS Code | Current | Editing. Useful extensions: Python, ESLint, Prettier |
| Docker Desktop | Optional | The Compose stack with MySQL, Gunicorn and Nginx |
| MySQL | 8.4 (8.0 works) | Optional locally; CI always tests on MySQL 8.4 |

## 2 First run on Windows (SQLite, no Docker)

From the repository root in PowerShell:

```powershell
git clone <repository-url> phone-ecomerce
Set-Location phone-ecomerce
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip==26.3.1
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
.\.venv\Scripts\python.exe backend\manage.py migrate
.\.venv\Scripts\python.exe backend\manage.py seed_demo
.\.venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8000
```

In a second terminal:

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open <http://127.0.0.1:5173/> (storefront), `/pos` and `/admin`. Check the API at <http://127.0.0.1:8000/health/> and <http://127.0.0.1:8000/health/ready/>.

`seed_demo` creates synthetic products and the demo staff and customer accounts listed in the README. Never load real customer data into a development database.

### Low-resource option

The development machine for this project runs close to its memory limit. To keep it light:

- Use SQLite (the default) instead of MySQL or Docker for everyday work.
- Run only the services you need. For API work, run Django alone and use the tests. For screen work, run Vite against a running API.
- Build the frontend with a memory cap when the machine is short of memory: `$env:NODE_OPTIONS = '--max-old-space-size=512'; npm.cmd run build`.
- Close browser tabs and preview panes before a production build or a long browser test run.

## 3 Ports

| Port | Service |
| --- | --- |
| 5173 | Vite development server (proxies `/api` and `/media` to Django) |
| 8000 | Django `runserver` |
| 8080 | Compose Nginx (storefront and API), bound to 127.0.0.1 |
| 3306 | MySQL |

Change the API target of the Vite proxy with `$env:SMCS_API_ORIGIN = 'http://127.0.0.1:8001'` before `npm.cmd run dev`.

## 4 Configuration by environment

All settings come from environment variables; there are no secrets in the repository.

| Environment | How it is configured | Debug | Database | Logs |
| --- | --- | --- | --- | --- |
| Local development | `manage.py` sets `DJANGO_DEBUG=1` when it is not set. Other values use safe local defaults. | On | SQLite, or MySQL with `DB_ENGINE=mysql` | Readable lines |
| Local Compose | `.env` copied from [.env.example](../.env.example) | On | MySQL 8.4 container | Readable lines |
| CI | Variables in [ci.yml](../.github/workflows/ci.yml) | On (tests run with Django's test settings) | MySQL 8.4 service | Readable lines |
| Staging | [.env.staging.example](../.env.staging.example) and [compose.staging.yaml](../compose.staging.yaml); see [staging.md](staging.md) | Off | MySQL 8.4 | JSON lines |
| Production | Same image and checks as staging, values from the host's secret store (Phase 17 release gate) | Off | MySQL 8.4 | JSON lines |

Debug defaults to **off** for anything served through WSGI, including the Docker image (`DJANGO_DEBUG=0`). With debug off, Django refuses to start without a generated `DJANGO_SECRET_KEY` and an HTTPS `STOREFRONT_ORIGIN`.

Other foundation settings:

| Variable | Default | Meaning |
| --- | --- | --- |
| `SMCS_LOG_LEVEL` | `INFO` | Root log level |
| `SMCS_LOG_JSON` | on when debug is off | One JSON object per log line |
| `DB_ENGINE` | `sqlite` | `mysql` switches to MySQL with `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` |
| `SMCS_STAFF_IDLE_MINUTES` | `30` | A staff session ends after this long without a request |
| `SMCS_STAFF_SESSION_HOURS` | `12` | A staff session ends this long after sign-in, even when busy |
| `SMCS_CUSTOMER_SESSION_DAYS` | `14` | Customer session lifetime |
| `SMCS_LOGIN_FAILURE_LIMIT` / `SMCS_LOGIN_FAILURE_MINUTES` | `5` / `15` | Failed sign-ins on one account before it is locked, and for how long |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | empty | Only needed when the site is reached through a proxy that changes the `Host` header |

Signing in uses an `HttpOnly` session cookie (`smcs_session`) and a CSRF header ([ADR-0003](architecture/adr/ADR-0003-session-authentication.md#phase-04-outcome)). Customers sign in at `/account`, staff at `/staff/sign-in`. The Vite dev server and Nginx both pass the browser's `Host` header to Django, so the CSRF origin check works without extra settings.

MySQL connections use `utf8mb4` (Khmer text), strict SQL mode, and the test database is created as `utf8mb4`. Timestamps are stored in UTC; reports and business dates use `Asia/Phnom_Penh`.

## 5 Request IDs, logs and errors

- Every response has an `X-Request-ID` header. Nginx or another proxy may pass its own ID (8 to 64 letters, digits or hyphens); anything else is replaced with a new one.
- Every log line carries the request ID. Passwords, tokens, secret keys, pickup codes, `Authorization` values and email addresses are replaced with `[REDACTED]` or `[EMAIL]` before any handler writes the line ([logs.py](../backend/smcs/logs.py)).
- An unhandled error under `/api/` returns an RFC 9457 problem document (`application/problem+json`) with `code: "SERVER_ERROR"` and the request ID. No stack trace or SQL reaches the client. Pages outside `/api/` keep Django's plain error page.
- Existing endpoints still return Django REST framework's validation shape for 4xx errors. New endpoints should use `smcs.observability.problem()` with a stable `code` from [docs/api/README.md](api/README.md#errors). Moving the existing endpoints is tracked in the Phase 03 report.
- `/health/` answers when the process and database respond (used by Nginx and Compose). `/health/ready/` also checks that every migration is applied and returns 503 otherwise.

## 6 Checks

Run these from the repository root before asking for review. CI runs the same checks on every push and pull request.

```powershell
.\.venv\Scripts\python.exe backend\manage.py check
.\.venv\Scripts\python.exe backend\manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe backend\manage.py test
.\.venv\Scripts\python.exe -m unittest discover -s deploy -p "test_*.py"
.\.venv\Scripts\python.exe scripts\check_secrets.py
npm.cmd --prefix frontend run typecheck
npm.cmd --prefix frontend run build
```

Lint, format and unit-test tools are dev-only and pinned:

| Tool | Pin | Where | Command |
| --- | --- | --- | --- |
| Ruff | 0.17.7 | [backend/requirements-dev.txt](../backend/requirements-dev.txt), rules in [ruff.toml](../ruff.toml) | `ruff check .` |
| pip-audit | 2.10.1 | same | `pip-audit -r backend\requirements.txt` |
| ESLint 10, typescript-eslint, React Hooks rules | see `tools:install` in [package.json](../frontend/package.json) | [eslint.config.js](../frontend/eslint.config.js) | `npm.cmd run lint` |
| Prettier | 3.10.2 | [.prettierrc.json](../frontend/.prettierrc.json) | `npm.cmd run format:check` |
| Vitest | 4.1.12 | [vitest.config.ts](../frontend/vitest.config.ts) | `npm.cmd test` |
| npm audit | bundled with npm | — | `npm.cmd audit --omit=dev --audit-level=high` |

The frontend tools are not in `package-lock.json` yet. Install them with `npm.cmd --prefix frontend run tools:install`, which does not change `package.json` or the lockfile. Once the owner approves downloading them on this machine, move them into `devDependencies` so the lockfile pins their dependencies too.

Rule adoption is gradual, so the existing code passes on day one:

- **Ruff** enforces pycodestyle and Pyflakes errors except line length. Next steps: add `B` (4 findings today) and `I` (import order), then adopt `ruff format` in one formatting-only commit.
- **ESLint** treats correctness rules and the rules of hooks as errors, and `any`, unused variables, unused expressions and missing effect dependencies as warnings. Turn a warning into an error once its count is zero.
- **Prettier** is configured, but CI does not run `format:check` yet. Run `npm.cmd run format` once in its own commit, then add the check to CI.

### Tests and test data

- Backend tests use Django's test runner (`manage.py test`), which the project already uses. `pytest` was considered in Phase 01. It is not adopted, because the current suite and CI run without it.
- Build test data in each test with the models and services (`setUpTestData`), or with `seed_demo` for manual runs. Use synthetic names and `example.test` email addresses. Don't use fixtures dumped from a real database.
- Tests that need MySQL locking are skipped on SQLite and run in CI on MySQL 8.4. Run them locally with `DB_ENGINE=mysql` against a dedicated database that the account can drop and recreate.
- Frontend unit tests (`src/**/*.test.ts`) cover pure logic such as permissions, status tones and error text. Browser flows are checked with the Playwright scripts described in [verification.md](verification.md).

### API schema

`python backend\manage.py spectacular --validate --fail-on-warn --file <path>` generates the OpenAPI schema of the running code; CI fails on warnings. [docs/api/openapi.yaml](api/openapi.yaml) is the Phase 01 target contract, not the generated file, so don't overwrite it. The frontend types in `src/api.ts` are still written by hand. Generating them from the schema is open work in the Phase 03 report.

## 7 Git workflow

- `main` holds reviewed work only. The first commit is the unchanged baseline of the existing build (decision D-47).
- Each phase works on its own branch named `phase/NN-short-name`, for example `phase/03-foundation`. Fixes use `fix/short-name`.
- Commit small, reviewable steps. Never commit `.env` files, databases, media uploads, keys or anything under `.runtime/`. `scripts/check_secrets.py` and `.gitignore` enforce this.
- Before merging: CI is green, the phase report in `docs/phase-status/phase-NN.md` lists the evidence, and a reviewer has read the diff. Merge with a merge commit so each phase stays visible in history.
- `.gitattributes` stores text with LF line endings. Shell scripts, Dockerfiles and Nginx templates stay LF on Windows checkouts, so the Linux containers can run them.

## 8 Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `ImproperlyConfigured: A generated deployment-specific DJANGO_SECRET_KEY is required when debug is disabled` | You started the app through WSGI or Docker without debug. For local work, use `manage.py`, or set `$env:DJANGO_DEBUG = '1'`. For a shared environment, generate a key. |
| `vite build` stops with "fatal error: out of memory" | Close browser tabs, then build with `NODE_OPTIONS=--max-old-space-size=512` (see §2). |
| `mysqlclient` fails to install on Windows | Use SQLite locally, or install the MySQL Connector/C and a matching wheel. CI and Docker install it on Linux. |
| The storefront shows "The request could not be completed" | Check that Django runs on port 8000 and that `/health/ready/` returns 200. The API error shown in the UI includes the request ID; search the Django log for it. |
| `/health/ready/` returns 503 with `"migrations": false` | Run `manage.py migrate`. |
| Sign-in fails with "CSRF Failed: Origin checking failed" | The browser's address and the `Host` Django sees differ. Open the site through the Vite or Nginx address you started, or add that address to `DJANGO_CSRF_TRUSTED_ORIGINS`. |
| Everyone was signed out after updating to Phase 04 | Expected once: sign-in moved from browser-stored tokens to cookies. Sign in again. |
| Sign-in answers 429 | Five failed attempts lock the account for 15 minutes (or the address made 30 sign-in requests in an hour). Wait, or clear the cache by restarting the dev server. |
| Port 5173 or 8000 is already in use | Another dev server is running. Use another port (`npm.cmd run dev -- --port 5174`, `runserver 127.0.0.1:8001` with `SMCS_API_ORIGIN`). |
| Shell scripts fail in a container with `$'\r': command not found` | The file was saved with CRLF. Run `git add --renormalize .` and commit; `.gitattributes` keeps it LF afterwards. |
