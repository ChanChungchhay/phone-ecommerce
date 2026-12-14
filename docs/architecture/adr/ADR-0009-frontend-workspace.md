# ADR-0009 — Frontend workspace: three apps, shared packages, generated API client

**Status:** Superseded in part by [ADR-0010](ADR-0010-evolve-existing-build.md) (owner decision D-46, 14 December 2026): the single Vite app is kept. Points 3–5 remain the direction for new work.
**Date:** 13 December 2026
**Requirements:** NFR-01, NFR-02, NFR-04, BR-01

## Context

The storefront is experience-first, the POS speed-first and the administration productivity-first (NFR-01). NFR-04 asks for a shared UI package, separate route and permission boundaries for the three panels, and no duplicated domain logic.

## Decision

1. One npm workspace under `frontend/`:

   | Path | Contents |
   | --- | --- |
   | `apps/storefront` | Customer app served at `/` |
   | `apps/pos` | Staff POS served at `/pos/` |
   | `apps/admin` | Operations console served at `/admin/` |
   | `packages/ui` | Design tokens, Tailwind preset, shadcn/ui-based components, motion primitives with reduced-motion handling |
   | `packages/api-client` | Types and a typed client generated from `docs/api/openapi.yaml`; CSRF and Idempotency-Key handling; error-code mapping |
   | `packages/i18n` | i18next setup, shared Khmer/English message catalogs, number/currency/date formatting |
   | `packages/config` | Shared TypeScript, ESLint, Prettier and Vitest configuration |

2. Each app is a separate Vite build with its own router and auth guard. Bundles never include another panel's routes.
3. Server state uses TanStack Query; client-only UI state uses Zustand; forms use React Hook Form with Zod schemas derived from the API types.
4. Frontends never compute payable totals, stock availability or permissions. They display server results and map server error codes.
5. Contract drift is caught in CI by regenerating the client and failing on a diff.

## Consequences

- Three smaller bundles and clear permission boundaries; the storefront can carry motion and imagery without slowing the POS.
- Shared packages need versioning discipline inside the workspace; one lockfile keeps them aligned.
- The existing single Vite app has to be split; see [existing-build-gap-analysis.md](../existing-build-gap-analysis.md).

## Alternatives considered

- **One app with three route trees:** simpler build, but staff code and permissions ship to customers and bundle budgets suffer.
