# ADR-0003 — Same-origin session authentication with CSRF protection

**Status:** Accepted with two changes — owner, 14 December 2026 (Phase 04; no technical lead designated). See [Phase 04 outcome](#phase-04-outcome).
**Date:** 13 December 2026
**Requirements:** BR-02, BR-05, NFR-05; decision D-09

## Context

All three surfaces are browser applications. Tokens kept in `localStorage` are exposed to any injected script. The BRD requires secure sessions, CSRF protection for cookie sessions, safe CORS and server-side authorization.

## Decision

1. **Same origin.** Nginx serves the storefront at `/`, POS at `/pos/`, administration at `/admin/` and proxies `/api/` to Django, all on one host. CORS stays disabled in production. Local development uses the Vite proxy to keep the same origin.
2. **Django sessions** stored in the database. Session cookie `HttpOnly`, `Secure` (outside local development), `SameSite=Lax`. Session key rotated on sign-in and privilege change; sessions deleted on sign-out and on password change.
3. **CSRF**: Django's CSRF middleware. Clients fetch `GET /api/v1/auth/csrf` to receive the CSRF cookie and send its value in the `X-CSRFToken` header on unsafe methods. Payment-provider webhooks are the only CSRF-exempt endpoints and authenticate per provider (ADR-0005).
4. **One user table, two kinds of account.** Customers and staff share `accounts_user`; staff accounts are flagged and carry roles. Staff sessions have a shorter absolute lifetime (proposed 12 h) and idle timeout (proposed 30 min, configurable) than customer sessions (proposed 14 days). Staff sign-in is a separate screen in the POS and admin apps but uses the same API.
5. **Authorization** is a permission service: `has_permission(user, key, *, obj=None, limit_context=None)`. Permission keys come from a code registry ([role-matrix.md](../../business/role-matrix.md) §3). Roles map to keys in the database so the owner can change them. Object-level rules (own orders, own addresses) are applied in selectors so unauthorized objects are never loaded. Route guards in the frontends are a convenience, not a control.
6. **Passwords** use Django's password validators and a memory-hard hasher (Argon2id, subject to the package check in Phase 03; PBKDF2 remains as the fallback hasher for upgrade). Recovery uses Django's single-use, time-limited token generator; responses do not reveal whether an account exists.
7. **Throttling** with DRF scoped throttles on sign-in, registration, recovery, checkout and webhook endpoints, keyed by client address and by submitted identifier.

## Consequences

- No secrets in browser storage; XSS cannot read the session cookie.
- Every unsafe request needs the CSRF header; the shared API client handles it.
- Same-origin hosting is a deployment requirement; a split-domain setup would need a new ADR covering CORS and cookie scope.

## Alternatives considered

- **JWT access/refresh tokens in the browser:** rejected for storage exposure and revocation complexity.
- **Separate staff and customer user tables:** rejected; a single table with roles is simpler and supports staff who also shop.

## Phase 04 outcome

The owner chose this design over keeping browser-stored tokens on 14 December 2026 (answers recorded in [phase-04.md](../../phase-status/phase-04.md#2-owner-decisions)). What was built, and where it differs from the text above:

| Point | Built in Phase 04 |
| --- | --- |
| 1 Same origin | As decided. The Vite dev proxy now keeps the browser's `Host` header (`changeOrigin: false`), as `deploy/nginx.conf` does, so Django's CSRF origin check works in development. |
| 2 Sessions | Django database sessions, cookie `smcs_session`, `HttpOnly`, `SameSite=Lax`, `Secure` when debug is off. The key is replaced at sign-in. Sign-out deletes the session. A password reset ends every session of the account, because Django sessions carry a hash of the password. Disabling an account ends its sessions on their next request. Permissions are read from the database on every request, so a role change takes effect at once without rotating the person's session. |
| 3 CSRF | `GET /api/v1/auth/csrf/` and `GET /api/v1/auth/session/` (start-up: who is signed in, `user: null` if no one) both set the cookie. Sign-in, registration, recovery and reset check CSRF too, although no one is signed in yet. The shared API client sends `X-CSRFToken` on every unsafe request and retries once with a fresh token. |
| 4 Account kinds | Staff sign-in is the separate screen `/staff/sign-in`. It sends `staff: true`, and the server refuses customer accounts there. Staff sessions: 30 min idle (`SMCS_STAFF_IDLE_MINUTES`), 12 h absolute (`SMCS_STAFF_SESSION_HOURS`). Customers: 14 days (`SMCS_CUSTOMER_SESSION_DAYS`). |
| 5 Authorization | **Changed by the owner:** roles keep their defaults in code (`commerce/access.py`), and the owner turns single permissions on or off per person. Roles are not editable in the database. Object rules (own orders, own addresses) stay in the querysets. |
| 6 Passwords | **Changed by the owner:** Django's PBKDF2 hasher stays. The owner declined the Argon2 package download. Validators, single-use 30-minute reset links and generic recovery answers are as decided. |
| 7 Throttling | The DRF `identity` scope (30/hour per client address) covers sign-in, registration, recovery and reset. Sign-in also locks one account after 5 failed attempts for 15 minutes (`SMCS_LOGIN_FAILURE_LIMIT`, `SMCS_LOGIN_FAILURE_MINUTES`), keyed by a hash of the account name. Unknown names are counted the same way, so the answer does not reveal which accounts exist. |

The DRF token table (`rest_framework.authtoken`) is no longer installed. A database that ran earlier migrations keeps an unused `authtoken_token` table; its rows no longer sign anyone in.

