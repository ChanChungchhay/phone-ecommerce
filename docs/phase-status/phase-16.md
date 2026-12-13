# Phase 16 security, QA and acceptance gate

**Status** Local engineering checks passed. Staff acceptance and manual accessibility review are pending.

## Security and integrity changes

- Disable mock KHQR and its API routes in production configuration. Hide the demo method in the storefront and POS when the public capability is disabled.
- Require a deployment-specific secret and an HTTPS storefront origin when debug is off. Trust forwarded client addresses only when the staging reverse proxy overwrites them.
- Store reset credentials in the URL fragment and expire reset links after 30 minutes by default. Serialize login and reset updates on the same user row. Token responses use `Cache-Control: no-store`.
- Require separate permissions for cancelling orders and issuing refunds. Profile and staff updates write only the requested fields to avoid overwriting concurrent changes.
- Update Django REST Framework to `3.18.3` and build tooling to pip `26.3.1`. The follow-up audit reported zero known advisories in the audited Python environment and staging runtime constraints. The production npm dependency audit reported zero advisories. [Django REST Framework release notes](https://www.django-rest-framework.org/community/release-notes/)

## Executed checks

| Area | Result |
| --- | --- |
| Backend integrity | All 46 tests passed on MySQL 8.0.42. Twelve independent connections competed for five serialized phones in mixed two-SKU carts. Five orders succeeded, seven conflicted, and the balances and cash entries matched the accepted orders. |
| Schema and operations | Migration drift check and strict OpenAPI validation passed. `smcs_ops_status --strict` reported zero mismatches on the synthetic database. A backup restored to a separate database with eight matching table counts. |
| Frontend | `npm run build` passed. Chrome verified checkout, cash POS, pickup, receipt generation, and both channels in the owner's report. |
| Keyboard and reflow | Skip-link activation, route focus, and Escape returning focus to the mobile menu control passed. The open Khmer navigation and catalog fit a 320 px viewport. |
| Automated accessibility | Axe 4.14.1 reported zero violations across seven sampled screens or states. The home page still has one automated contrast result requiring manual review. Screen-reader, touch-device, and full WCAG review remain pending. |
| Secret patterns | A source scan for private key markers and common access-token prefixes returned no matches. Runtime fixture state, dependency directories, and build outputs were outside the scan. |

The accessibility sample covered the home page, catalog, mobile Khmer catalog with open navigation, sign-in, checkout, POS and admin inventory. It found and corrected accessible-name mismatches in logo links, the language switch and the bag counter. See the [executed coverage and release inputs](../verification.md) and the [staff acceptance rehearsal](../uat.md).

## Mobile performance sample

Lighthouse 13.8.0 used mobile emulation on the Windows loopback preview with a compiled frontend and synthetic SQLite data. The final preview reproduced the staging configuration's static gzip and home-page hero preload. The original no-compression home sample scored 93 with 3.0 s LCP.

| Route | Performance score | Lab LCP | CLS | Total blocking time |
| --- | ---: | ---: | ---: | ---: |
| Home | 98 | 1.60 s | 0.080 | 30 ms |
| Shop | 100 | 1.68 s | 0.000 | 25 ms |

Real-device and field INP measurements remain pending. Repeat the measurements through the deployed HTTPS stack before production acceptance. [Lighthouse emulation documentation](https://github.com/GoogleChrome/lighthouse/blob/main/docs/emulation.md)
