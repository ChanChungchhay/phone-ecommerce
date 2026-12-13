# ADR-0004 — Location-aware data model with one active location in V1

**Status:** Proposed — pending owner confirmation of D-05
**Date:** 13 December 2026
**Requirements:** BR-01, BR-08, NFR-06; decisions D-05, D-45

## Context

V1 serves one internet-connected store. The BRD asks for a data model that can grow to more locations without claiming multi-branch or offline support now.

## Decision

1. `locations_location` exists from the first migration with one seeded row, `MAIN`.
2. Location references are mandatory on: `inventory_balance`, `inventory_unit`, `inventory_reservation`, `inventory_movement`, `inventory_count_session`, `purchasing_purchase_order`, `pos_register`, `fulfillment_fulfillment` (fulfilling location) and `accounts_user_role` (optional scope, NULL = all locations).
3. V1 enforces exactly one active location in the service layer (`locations.services.get_default_location()`); the API does not accept a location parameter on customer endpoints, and no screen offers location choice.
4. There are no transfer tables, no in-transit-between-locations bucket and no per-location pricing in V1.
5. Each location records its timezone; V1 uses `Asia/Phnom_Penh` for business dates.

## Consequences

- Adding branches later means adding transfer documents and location-scoped permissions, not reshaping core tables.
- Unique constraints that are global today (identifiers, receipt numbers) stay global; per-location numbering would be a later change.
- Offline POS is not enabled by this model; it needs its own allocation protocol (Phase 22).

## Alternatives considered

- **No location column until needed:** rejected; retrofitting it into balances, units and movements later is a risky data migration.
