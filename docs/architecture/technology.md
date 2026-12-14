# SMCS technology choices and version policy

**Phase:** 01 — Architecture
**Status:** Proposed (§2–4); actual Phase 03 pins in §1a. Versions are **pinned in Phase 03** after checking each project's official release and support pages. In this phase no candidate version was downloaded or tested beyond what the existing build already runs (verification of new candidates: NOT RUN).

## 1 Observed in this repository (actual evidence)

Recorded on 2026-12-13 with the project virtual environment (`.venv`) and the local shell:

| Component | Version observed | Source |
| --- | --- | --- |
| Python | 3.12.10 | `.venv/Scripts/python.exe --version` |
| Django | 5.2.20 | `django.get_version()` |
| Django REST framework | 3.17.2 | `rest_framework.VERSION` |
| drf-spectacular | 0.29.0 | `drf_spectacular.__version__` |
| mysqlclient | 2.2.8 | `MySQLdb.version_info` |
| PyYAML | 6.0.4 | `yaml.__version__` |
| Node.js | 25.4.0 | `node --version` |
| MySQL (CI) | 8.4 service image | `.github/workflows` (Phase 00 finding F-04) |

The existing backend runs on this stack (Phase 00 run: `manage.py check`, `migrate`, `seed_demo`, all exit 0, on SQLite). It has not been run against MySQL locally in Phase 00 or 01.

## 1a Pinned in Phase 03 (14 December 2026)

Under [ADR-0010](adr/ADR-0010-evolve-existing-build.md), the pins of the running build were kept and the dev tools added. The runtime pins are in `backend/requirements.txt` and `frontend/package-lock.json`; the dev tools are in `backend/requirements-dev.txt` and the `tools:install` script of `frontend/package.json`.

| Component | Pinned version | Verified how |
| --- | --- | --- |
| Python | 3.12 (local 3.12.10; CI and Docker `python:3.12`) | Local suite: 66 tests pass on SQLite |
| Django · DRF · drf-spectacular | 5.2.20 · 3.18.3 · 0.29.0 | Installed in `.venv` and used by the suite |
| mysqlclient · Pillow | 2.2.8 · 13.0.0 | Installed; MySQL path runs in CI only (no local MySQL account) |
| Node.js | 22 in CI and Docker; local 25.4.0 | Local typecheck and build pass |
| React · React DOM · React Router | 19.3.1 · 19.3.1 · 7.18.7 | From `package-lock.json`; build passes |
| Vite · @vitejs/plugin-react · TypeScript | 7.3.8 · 5.2.0 · 5.9.3 | Build passes |
| Ruff · pip-audit | 0.17.7 · 2.10.1 | Pinned for CI. Locally Ruff 0.12.7, already installed, passes `ruff check .` |
| ESLint · @eslint/js · typescript-eslint · eslint-plugin-react-hooks · globals | 10.17.0 · 10.0.1 · 8.75.0 · 7.1.1 · 17.15.0 | Versions and engines read from the npm registry; not run locally (owner chose CI only) |
| Prettier · Vitest | 3.10.2 · 4.1.12 | Vitest 4.1 chosen because 5.x does not support Node 25. Tests checked locally with a stand-in runner |
| MySQL | 8.4 (CI service and Compose) | CI only |

Not yet met from §4: hashes in the Python requirement files, and lockfile entries for the frontend dev tools. Both need downloads that the owner deferred.

## 2 Target stack and pinning rules (NFR-04)

| Layer | Component | Pinning rule for Phase 03 | Official documentation |
| --- | --- | --- | --- |
| Runtime | Python | A 3.12 or newer release with at least 2 years of security support remaining | https://www.python.org/downloads/ |
| Backend | Django | Current LTS line (5.2 LTS is already in use); latest patch | https://docs.djangoproject.com/en/5.2/ |
| Backend | Django REST framework | Latest release supporting the chosen Django | https://www.django-rest-framework.org/ |
| Backend | drf-spectacular | Latest release supporting the chosen DRF; emits OpenAPI 3.1 or 3.0.3 (confirm) | https://drf-spectacular.readthedocs.io/ |
| Backend | mysqlclient | Latest release with wheels for the chosen Python on Windows and Linux | https://github.com/PyMySQL/mysqlclient |
| Backend | argon2-cffi (Argon2id password hasher) | Latest | https://docs.djangoproject.com/en/5.2/topics/auth/passwords/ |
| Database | MySQL Community | 8.4 LTS line, latest patch, InnoDB, `utf8mb4` | https://dev.mysql.com/doc/refman/8.4/en/ |
| Frontend runtime | Node.js | An even-numbered **LTS** release (the local 25.x is a Current release, not LTS) | https://nodejs.org/en/about/previous-releases |
| Frontend | React + TypeScript + Vite | Latest stable majors that work together; strict TypeScript | https://react.dev/ · https://www.typescriptlang.org/docs/ · https://vite.dev/ |
| Frontend | Tailwind CSS, shadcn/ui, Motion | Latest stable; shadcn components vendored into `packages/ui` | https://tailwindcss.com/docs · https://ui.shadcn.com/docs · https://motion.dev/docs |
| Frontend | TanStack Query, Zustand | Latest stable | https://tanstack.com/query/latest · https://zustand.docs.pmnd.rs/ |
| Frontend | React Hook Form, Zod | Latest stable | https://react-hook-form.com/ · https://zod.dev/ |
| Frontend | i18next + react-i18next | Latest stable; Khmer font loading tested | https://www.i18next.com/ · https://react.i18next.com/ |
| Frontend | OpenAPI client generator | Candidate chosen in Phase 03 (must support OpenAPI 3.1) | — |
| Tests | pytest, pytest-django | Latest stable | https://docs.pytest.org/ · https://pytest-django.readthedocs.io/ |
| Tests | Vitest, Playwright | Latest stable | https://vitest.dev/ · https://playwright.dev/ |
| Tests | import-linter | Latest stable | https://import-linter.readthedocs.io/ |
| Delivery | Docker, Nginx, GitHub Actions | Current stable images pinned by digest | https://docs.docker.com/ · https://nginx.org/en/docs/ · https://docs.github.com/en/actions |

## 3 Not used in V1

| Option | Why not now | Revisit when |
| --- | --- | --- |
| Redis, Celery, RabbitMQ | One store, low volume; the MySQL outbox and one worker meet the need (ADR-0007) | Notification or job volume exceeds what one worker handles, or real-time push is required |
| Microservices | One team, one deployment; transactions span stock, orders and payments (ADR-0001) | Independent scaling or team boundaries require it |
| JWT / token auth for browsers | Same-origin cookies with CSRF are simpler and avoid token storage in the browser (ADR-0003) | A native mobile app or third-party API clients |
| Elasticsearch / external search | MySQL full-text plus facets is enough for a single store's catalog | Search quality for Khmer is unacceptable after Phase 05 evaluation |

## 4 Version policy

- Pins live in `backend/requirements*.txt` (exact versions with hashes) and `frontend/package-lock.json`.
- A scheduled dependency check runs weekly in CI; security updates are applied within 7 days for critical issues.
- Upgrading a major version needs a short ADR and a green full test run on MySQL 8.4.
