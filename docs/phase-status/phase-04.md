# Phase 04 gate report: authentication, RBAC and account security

**Date:** 2026-12-14
**Branch:** `phase/04-auth-rbac` (from the Phase 03 commit `0dcf293`). Committed on 2026-12-14 as "Phase 04: cookie sessions, staff administration and account security"; not merged into `main` yet.
**Status:** Local checks pass (§4). The gate items are met (§5): role and object-level negative tests pass, the owner can create staff with restricted access, no sign-in secret reaches page scripts or browser storage, and every permission is checked on the server. Real ESLint and Vitest runs and CI are **NOT RUN** locally (owner chose CI only; no remote yet). The new tests have not run on MySQL; they ran on SQLite.

## 1 Objective and requirement IDs

Phase 04 secures sign-in and authorization for the storefront, POS and admin. The existing build already had the custom user model, roles, per-person permission switches, address ownership and generic recovery (gap review, §3). Phase 04 replaces browser-stored tokens with cookie sessions, adds the owner's staff administration, sign-in audit records, session limits and the separate staff sign-in, and adds negative tests.

Requirements: **BR-02** Roles and permissions (AT-BR02-1 to -3), **BR-04** Language (AT-BR04-1), **BR-05** Customer accounts (AT-BR05-1 to -3), **NFR-05** Security (AT-NFR05-1). Design: [ADR-0003](../architecture/adr/ADR-0003-session-authentication.md).

## 2 Owner decisions

Asked in the development chat on 2026-12-14, before any change:

| Question | Owner's answer | Effect |
| --- | --- | --- |
| How should signing in work? | **"Secure cookies"** | HttpOnly session cookie with CSRF checks, per ADR-0003. One sign-in per device instead of one per person. |
| Store passwords with Argon2 (download of 4 PyPI packages, under 1 MB)? | **"Keep PBKDF2"** | No download. Django's PBKDF2 hasher stays. Recorded as a change to ADR-0003 point 6. |
| How should staff permissions be managed? | **"Keep per-person"** | Role defaults stay in code; the owner allows or denies single permissions per person. Recorded as a change to ADR-0003 point 5. |

ADR-0003 is marked **Accepted with two changes** on that basis. **D-09** (email recovery, phone as contact only) is built as proposed but is still **Proposed** in the decision register: the owner has not approved it yet.

## 3 Changes

### Gap review of the existing build

| Already present (kept) | Missing (added in Phase 04) |
| --- | --- |
| Custom `commerce.User`, five roles, normalized unique email, language, phone | Cookie sessions (the token sat in `sessionStorage`) |
| `ROLE_CAPABILITIES` and per-person `permissions` overrides; owners pass everything, customers nothing | Staff creation and disabling; customer promotion screen |
| Address, order and warranty querysets filtered to the owner | Sign-in, sign-out, failure, reset and password audit records |
| Generic recovery answer; reset link in the URL fragment, 30 minutes, single use | Staff idle and absolute session limits; separate staff sign-in |
| `identity` throttle (30/hour per address) | Per-account sign-in lock; CSRF on all unsafe requests |
| Redirect allowlist for `?next=` | Signed-in password change; session-expiry handling in the app |

### Backend

- [sessions.py](../../backend/commerce/sessions.py) (new): `AppSessionAuthentication` is now the only API authenticator. It enforces CSRF, the staff absolute lifetime (12 h, audited as `SESSION_EXPIRED`) and the staff idle timer (30 min, renewed on each request), and answers signed-out requests with `401` and `WWW-Authenticate: Session`. Customers get 14-day sessions. `start_session` / `end_session` wrap Django's `login` / `logout`, so the session key changes at sign-in.
- [account_views.py](../../backend/commerce/account_views.py):
  - New `GET auth/csrf/` and `GET auth/session/` (start-up: `{"user": …}` or `{"user": null}`, sets the CSRF cookie).
  - Sign-in, registration, recovery and reset now check CSRF, although no one is signed in yet.
  - Sign-in returns only `{"user": …}`. It locks an account after 5 failures for 15 minutes; the lock is keyed by a hash of the name, and unknown names count the same way. `staff: true` refuses customer accounts with `403`.
  - Reset: a rejected link is now audited outside the transaction, so the record survives the rollback. A completed reset ends every session of the account, because sessions carry a password hash.
  - New `POST auth/password/` (current and new password): this device stays signed in, other devices are signed out.
  - Staff administration: `GET/POST admin/staff/` (POST creates a manager, cashier or stock keeper with a validated first password and optional overrides), `GET/PATCH admin/staff/{id}/` (role, overrides, `is_active`). `?role=CUSTOMER` lists customer accounts for promotion. Owner accounts, superusers and Django staff are outside this API. The owner role cannot be assigned, and `manage_roles` cannot be delegated. A change is audited only when something actually changed.
- [security_audit.py](../../backend/commerce/security_audit.py) and [apps.py](../../backend/commerce/apps.py) (new): Django's sign-in signals write `SIGN_IN`, `SIGN_OUT` and `SIGN_IN_FAILED`. Records name the account by ID only. Attempted names, passwords and addresses are not stored.
- [settings.py](../../backend/smcs/settings.py):
  - Session cookie `smcs_session` (contract name), HttpOnly, SameSite=Lax; Secure stays as before when debug is off.
  - The five session and lock settings, with defaults.
  - `rest_framework.authtoken` removed.
  - Schema enum names `RoleEnum` and `StaffRole`.
- [access.py](../../backend/commerce/access.py): the old `ExpiringTokenAuthentication` is removed. [logs.py](../../backend/smcs/logs.py) also redacts `smcs_session` values.
- [test_security.py](../../backend/commerce/test_security.py) (Phase 16 file): two sign-in tests now prove the same guarantees with cookies. One checks that a reset signs out another device; the other that the sign-in response holds no token and is not cacheable.

### Frontend

- [api.ts](../../frontend/src/api.ts):
  - No token. Requests use the cookie.
  - Unsafe methods send `X-CSRFToken` from the cookie, fetching one if needed, and retry once on a CSRF failure.
  - A `401` outside `auth/` raises the `smcs:signed-out` event.
- [store.tsx](../../frontend/src/store.tsx): start-up calls `auth/session/` and removes any old `smcs.token`. On `smcs:signed-out`, it clears the user and shows "Your session has ended. Please sign in again."
- [auth.tsx](../../frontend/src/auth.tsx) and [auth.css](../../frontend/src/auth.css) (new), all bilingual:
  - The customer sign-in, registration and recovery screen, with a "check your email" state.
  - The staff sign-in at `/staff/sign-in`.
  - The reset page (moved from `customer.tsx`; it now handles incomplete links).
  - A password field with a show/hide switch and the server's rules.
  - The change-password form.
- [access.ts](../../frontend/src/access.ts):
  - `nextPath()` is the single `?next=` allowlist. Customers may go to `/checkout`, `/orders/N`, `/pos` or `/admin`; staff only to `/pos` or `/admin`.
  - `staffHome()` picks the staff start page: the POS for sellers, otherwise the admin.
- [admin.tsx](../../frontend/src/admin.tsx) → Staff:
  - Add a staff member (role, first password, optional permission changes).
  - Allow or disable sign-in.
  - Change role and permissions.
  - A Staff / Customer accounts switch, plus name and last sign-in columns.
  - The CSV export uses the cookie.
- [pos.tsx](../../frontend/src/pos.tsx): the staff gate links to staff sign-in with `?next=`.
- [vite.config.ts](../../frontend/vite.config.ts): the dev proxy keeps the browser's `Host` header, as Nginx does. Without this, Django's CSRF origin check refused every sign-in through Vite. Browser testing found this; no unit test could have.

### Documentation

- [ADR-0003](../architecture/adr/ADR-0003-session-authentication.md): accepted, with a "Phase 04 outcome" table.
- [docs/api/README.md](../api/README.md): a note on what is built and what is not yet in the contract's error format.
- [development.md](../development.md): the settings table, the sign-in paragraph and three troubleshooting rows.
- [.env.example](../../.env.example): the five new settings.
- [phase-03.md](phase-03.md): the stale "not committed" line now names commit `0dcf293`.
- [check_phase04.py](checks/check_phase04.py) (new).

No migration was added (`makemigrations --check`: no changes). Sessions use Django's existing `django_session` table.

## 4 Commands and exit status

All on the development machine, 2026-12-14, SQLite unless stated.

| Command | Exit | Result |
| --- | --- | --- |
| `manage.py test commerce.test_auth commerce.test_security` (first run) | 1 | 2 failures: the CSRF test compared the masked and unmasked token; the rejected-reset audit record was rolled back with the failed reset. Code fixed (audit written after the transaction). |
| `manage.py test` (after the cookie switch) | 1 | 2 failures in the Phase 16 token tests, as expected; rewritten for cookies |
| `manage.py spectacular --validate --fail-on-warn` (first runs) | 1 | Warnings: no schema extension for the new authenticator; enum name clash on `role`. Fixed with `AppSessionScheme` and enum overrides |
| `manage.py test` (final) | 0 | 95 tests OK, 3 skipped (MySQL-only locking tests) |
| `manage.py test commerce.test_auth` | 0 | 29 tests OK |
| `ruff check ..` (Ruff 0.12.7 already installed) | 0 | All checks passed |
| `manage.py spectacular --validate --fail-on-warn` (final) | 0 | 0 errors, 0 warnings; 9 `auth/` paths, `cookieAuth` scheme |
| `manage.py makemigrations --check --dry-run` / `manage.py check` | 0 / 0 | No changes / no issues |
| `python -m unittest discover -s ../deploy` | 0 | OK |
| `tsc --noEmit` (app) / `tsc` over test files with the Phase 03 stub | 0 / 0 | Pass |
| Frontend unit tests on the local stand-in for Vitest | 0 | 16 passed (5 new: `nextPath` ×2, `staffHome`, `cookieValue`, `isCsrfFailure`) |
| `vite build` (`--max-old-space-size=512`, scratch output) | 0 | Built in 4.07 s; no `Authorization`, token or `smcs.token` code in the bundle |
| `npm audit --omit=dev --audit-level=high` | 0 | 0 vulnerabilities |
| `scripts/check_secrets.py` | 0 | 0 problems in 341 tracked files |
| `check_phase00.py docs/business` / `01` / `02` / `03` | 0 | PASS / 23 passed, 1 skipped / 18 passed / 79 passed. **Correction (Phase 05):** `01` was run before the API guide's Phase 04 note was written. That note named `GET /api/v1/auth/session/`, which the design contract lacked, so check C17 failed on the committed state. Phase 05 adds the path to `openapi.yaml` |
| `check_phase04.py` | 0 | 86 passed (after this report was written) |

### 4a Browser and proxy checks

A throwaway API on port 8014 (scratch SQLite, `seed_demo`) and Vite on 5180 were started for this and stopped afterwards. Your servers on 8000 and 5173 were not touched.

| Check | Result |
| --- | --- |
| Sign-in through the Vite proxy without the CSRF header / with a foreign `Origin` | 403 / 403 |
| Sign-in with the header | 200; `smcs_session` HttpOnly, SameSite=Lax, Max-Age 1800 for staff; body is `{"user": …}` only |
| Wrong password on the customer screen | "Invalid username or password." shown; show/hide switch sets `aria-pressed` and the input type |
| Customer signed in | `document.cookie` has no session cookie; `sessionStorage` empty; `localStorage` holds preferences only |
| Customer account on `/staff/sign-in` | Refused with the staff-only message; no session created |
| Cashier via `/staff/sign-in?next=/pos` | Lands on the POS |
| Session ended behind the app's back, then "Open shift" | Notice "Your session has ended…", the staff gate offers staff sign-in back to `/pos` |
| Owner → Admin → Staff → Add staff member | Weak password refused with the server's reasons; then account created with inventory denied |
| The new cashier on a second client (curl) | Signed in; inventory and staff admin 403 |
| Owner disables the new cashier | The second client's session answers 401 at once |
| Recovery for an unknown email | Same "check your email" answer as a known one |
| Registration in Khmer at 375 px | Renders; no sideways overflow |
| Change password on Profile | Notice shown; this device stays signed in |
| Audit records from the run | `SIGN_IN`, `SIGN_IN_FAILED`, `SIGN_OUT`, `STAFF_CREATED`, `STAFF_PERMISSIONS_UPDATED`, `STAFF_DEACTIVATED`, each by account ID |

## 5 Acceptance checklist

| Item (Phase 04 prompt / acceptance test) | Status | Evidence |
| --- | --- | --- |
| Custom user, roles, normalized identity, test roles seeded, no default production password | PASS (existing) | `commerce.User`; `seed_demo` refuses to run with debug off (`test_demo_credentials_cannot_be_seeded_in_staging_mode`) |
| Register / sign in / sign out / current user / reset / change password (AT-BR05-1) | PASS | `SessionCookieTests`, `test_password_change_keeps_this_device_and_ends_the_others`, recovery tests; browser §4a |
| Cookie sessions with CSRF, session invalidation | PASS | `CsrfTests`, `test_sign_in_replaces_a_planted_session_key`, reset and deactivation tests |
| Password hashing and validation | PASS with change | Django validators on registration, reset, change and staff creation; PBKDF2 by owner decision (§2) |
| Throttling | PASS | `LoginThrottleTests`; DRF `identity` scope |
| Generic recovery, no raw tokens in logs (AT-BR05-2) | PASS | `test_unknown_accounts_answer_like_known_ones`, recovery audit test; redaction tests |
| Expired and reused reset links | PASS | `test_expired_and_reused_reset_links_are_rejected` |
| Permission service and object-level filtering (AT-BR02-2) | PASS | `test_customers_reach_only_their_own_records` (address, order); warranty list filtered by customer (existing code) |
| Escalation and last-owner removal rejected (AT-BR02-3) | PASS | Owner role not assignable, owners outside the API, `manage_roles` not delegable, `test_profile_updates_cannot_raise_privileges` |
| Each role's denied endpoints return 403 (AT-BR02-1) | PARTIAL | Cashier, customer, manager and anonymous cases tested; no full endpoint × role matrix test yet |
| Cashier cannot see costs, edit roles or refund | PASS | `CashierLimitTests` |
| Cost and IMEI absent from public product and order endpoints (AT-BR05-3) | PARTIAL | Cost checked for catalog, inventory and order; full IMEI masking not checked in Phase 04 |
| Polished bilingual UI, show/hide, validation, loading, separate staff sign-in | PASS | §3 Frontend; browser §4a |
| Theme and language remembered (AT-BR04-1) | PASS (existing) | Preferences in `localStorage`; signed-in language from the profile applied at sign-in |
| Open-redirect protection | PASS | `nextPath` unit tests |
| Auth bootstrap and session-expiry handling, no `localStorage` secrets | PASS | `auth/session/`, `smcs:signed-out`; bundle and storage checks §4, §4a |
| Audit of sign-in events, permission changes, resets, staff actions | PASS | `SignInAuditTests`, staff tests, §4a |
| UI route guards and session expiry tested | PARTIAL | Checked in the browser (§4a); the repo has no automated UI test runner |
| OpenAPI update | PASS | Generated schema validates with the new paths; the Phase 01 design file is not overwritten |
| **Gate:** owner can create staff with restricted access | PASS | `test_owner_creates_a_restricted_cashier`; browser §4a |
| **Gate:** no leaked secret, no client-only authorization | PASS | HttpOnly cookie, no token in bundle or storage; every staff endpoint checks `allowed()` on the server, and the UI guards only hide links |

## 6 API examples

```http
GET /api/v1/auth/session/                    → 200 {"user": null}             Set-Cookie: csrftoken=…
POST /api/v1/auth/login/  X-CSRFToken: …     {"username": "cashier", "password": "…", "staff": true}
                                             → 200 {"user": {…, "role": "CASHIER", "permissions": {…}}}
                                               Set-Cookie: smcs_session=…; HttpOnly; Max-Age=1800; SameSite=Lax
POST /api/v1/auth/login/  (no X-CSRFToken)   → 403 {"detail": "CSRF Failed: CSRF token missing."}
POST /api/v1/admin/staff/ X-CSRFToken: …     {"username": "sokha.pos", "role": "CASHIER", "password": "…", "permissions": {"read_inventory": false}}
                                             → 201 {"id": 6, "username": "sokha.pos", "role": "CASHIER", "is_active": true, …}
PATCH /api/v1/admin/staff/6/                 {"is_active": false}  → 200; that person's sessions answer 401
```

## 7 Unresolved issues, risks and notes

### Open items for the owner

1. **Restart your dev servers and sign in again.** Your Django on 8000 needs a restart to load the new code; Vite restarts itself when its config changes. Everyone is signed out once, because sign-in moved from tokens to cookies.
2. **Approve or change D-09** (email + password, email recovery, phone as contact only). It is built as proposed but still Proposed.
3. Review and merge `phase/03-foundation` and `phase/04-auth-rbac` into `main` (neither is merged yet; there is no remote for CI).

### Known gaps carried forward

- 4xx errors still use DRF's `{"detail": …}` body, not the contract's problem codes (`CSRF_FAILED`, `UNAUTHENTICATED`, `RATE_LIMITED`); carried from the Phase 03 report.
- No full role × endpoint 403 matrix test (AT-BR02-1), and no IMEI masking check (AT-BR05-3).
- No automated browser tests; UI guards and expiry were checked by hand.
- Real ESLint and Vitest and CI have not run (owner chose CI only; no remote). The new tests have not run on MySQL.
- A database that ran older migrations keeps an unused `authtoken_token` table (your MySQL `smcs` database included). Its rows no longer sign anyone in. It can be dropped later with a reviewed migration.

### Risks

- **Throttle and lock counts live in Django's default in-process cache.** With several server processes (production), each process counts separately, so the limits are looser than configured. A shared cache is needed before production (Phase 17 release gate).
- **Account lock as nuisance:** anyone who knows a username can lock it for 15 minutes by failing 5 times. This is the usual trade-off; the limit and duration are settings.
- Staff sessions end after 30 minutes without requests. A POS left idle during a quiet period asks the cashier to sign in again; the bag in that browser is kept.

### Security notes

- Passwords, attempted usernames, session keys and reset tokens are never written to audit records. Logs redact `smcs_session`, `csrftoken`, `password` and token values.
- The staff sign-in screen is a convenience. The server refuses customer accounts there (`staff: true`), and every staff endpoint checks the permission itself.
- Customers promoted to a staff role get staff session limits from their next request.

### Migration and rollback

No schema migration. To roll back, revert the branch. Clients will need to sign in again: old tokens no longer work, because the token app is gone and nothing issues them.

## 8 Recommended commit message

```text
Phase 04: cookie sessions, staff administration and account security

- Replace browser-stored DRF tokens with HttpOnly session cookies and CSRF
  (ADR-0003, accepted with owner changes: keep PBKDF2, keep per-person permissions)
- Staff sessions: 30 min idle, 12 h absolute; customers 14 days
- Per-account sign-in lock; staff-only sign-in; signed-in password change
- Owner can create, restrict, disable and promote staff accounts
- Audit sign-in, sign-out, failures, resets, password and staff changes
- Bilingual sign-in, registration, recovery, reset and staff sign-in screens
- Dev proxy keeps the Host header so the CSRF origin check works
- 29 new backend tests, 5 new frontend unit tests, check_phase04.py
```
