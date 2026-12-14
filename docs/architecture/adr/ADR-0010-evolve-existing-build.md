# ADR-0010 — Keep and evolve the existing build in place

**Status:** Accepted — owner decision D-46, 14 December 2026
**Date:** 14 December 2026
**Requirements:** NFR-04, all V1
**Amends:** [ADR-0009](ADR-0009-frontend-workspace.md) (frontend workspace) and the D-46 default proposed in [existing-build-gap-analysis.md](../existing-build-gap-analysis.md)

## Context

Phase 01 proposed re-scaffolding the target layout in Phase 03 (`backend/apps/*`, `frontend/apps/*` and `packages/*`) and porting proven rules from the existing build. Since then, the existing build has kept growing: Phase 16 (security and QA) and Phase 17 (staging) were completed on it, and it carries the Midnight Pro redesign of the storefront, POS and admin. It had 53 backend tests before Phase 03, CI on MySQL 8.4, a staging stack and a recovery runbook.

At the start of Phase 03, the owner chose to check and complete the existing setup instead of rebuilding it.

## Decision

1. Keep the current layout: one Django project (`backend/smcs` with the `commerce` and `operations` apps) and one Vite app in `frontend/src`. The POS and admin screens stay lazy-loaded chunks of that app.
2. Phase 03 adds the foundation around that code, not a new skeleton: Git with phase branches, pinned dev tools, lint and unit tests in CI, request IDs, structured redacted logs, problem-style server errors, a readiness endpoint, safe debug defaults and the development guide.
3. Move toward the Phase 01 module boundaries step by step. When a phase touches an area, new code goes into services and selectors with the module names from [modules.md](../modules.md). No big-bang rewrite.
4. Stack items from NFR-04 that the build doesn't use (Tailwind, shadcn/ui, TanStack Query, Zustand, React Hook Form, Zod, i18next, a generated API client) are adopted only where a phase needs them, each with its own note in the phase report.

## Consequences

- The working storefront, POS, admin and their tests stay intact, and Phases 16 and 17 remain valid.
- ADR-0009's separate builds for the three panels don't exist. Staff screens are lazy chunks of the customer bundle. Permissions are enforced by the API, so a customer who downloads the admin chunk gains no access, but the chunk is reachable. Splitting the builds stays open work.
- Frontend types are hand-written in `src/api.ts`, so AT-NFR04-2 ("generated OpenAPI matches the client types") is not yet met.
- The architecture review (AT-NFR04-1) is against this ADR instead of the Phase 01 target layout.

## Alternatives considered

- **Re-scaffold and port** (the Phase 01 proposal): cleaner structure, but it would rebuild screens and services that already work and have passed security and staging checks, and the new tree would have no tests until each phase is redone.
