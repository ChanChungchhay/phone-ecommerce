# ADR-0003 — Same-origin session authentication with CSRF protection

**Status:** Proposed — pending technical lead review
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
