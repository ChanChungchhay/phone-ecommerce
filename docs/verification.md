# SMCS development verification

The current development release uses synthetic inventory and accounts. The business requirements remain draft for owner review.

| Scope | Development evidence |
| --- | --- |
| BR-01–05 | The three surfaces share `/api/v1/`. Customer access is object-scoped. Staff permissions are checked server-side. Accounts support password recovery with SMTP configuration. Browsing can show a labeled demo KHR estimate, while orders store their actual transactional currency. |
| BR-06–11 | Catalog, variants, compatibility and protected device identifiers use the same warehouse records as checkout. Staff can upload catalog and per-device photos. Quantity and serialized count adjustments are supported. Serialized counts require an independent reviewer and preserve devices allocated to orders. Recovered devices enter quarantine pending inspection. |
| BR-12–16 | Storefront browsing, search, comparison, wishlist, cart, pickup and delivery checkout are wired to catalog or order data. The customer timeline shows recorded order and payment events. In-app notices, opt-in email and staff Telegram delivery use deduplicated records. The outbound channels default to disabled. Approved policy copy remains pending. |
| BR-17–21 | POS supports cash shifts, authorized discounts, serialized allocation and printable receipts. Pickup settlement uses the existing order reference. Return inspection and refunds are recorded separately. Warranty dates and terms are linked to verified sales. |
| BR-22–26 | Mock KHQR verification covers mismatches, uncertain attempts, expiry, retries and duplicate events. COD collection and courier remittance are separate records. Sandbox gateway contract, settlement and production merchant activation require provider access and owner approval. |
| BR-27–28 | The operations console and API expose catalog, stock, receiving, orders, payments, staff controls and reporting. Sales reports use Asia/Phnom_Penh periods, actual transaction currencies, captured sale costs and separate receipt/refund metrics. CSV exports are audited. |
| BR-29–30 | V2 features await separate scope approval. |
| NFR-01–06 | The React interfaces include Khmer and English text, dark and light themes, keyboard focus and reduced-motion styling. POS and admin code load on their own routes. The API normalizes uploaded still photos and strips metadata. Mobile lighthouse lab runs, scoped automated accessibility checks, a read-only operations snapshot and staging packaging are recorded. Manual accessibility, field performance, and the host rehearsal remain release gates. |

## Executed checks

- Django system checks and migration drift checks passed.
- OpenAPI validation completed with zero warnings.
- The latest backend suite passed 46 tests on MySQL 8.0.42. Coverage includes a 12-request mixed-cart race, a count approval racing checkout, normalized image uploads, private order history, guarded credential recovery and notification delivery with mocked transports.
- Live API smoke checks covered customer pickup, POS cash, command replay, receipt availability, owner sales reports and customer notifications.
- Independent catalog and warehouse smoke checks covered public redaction, partial receipt replay, quarantine and unique account email on SQLite and MySQL.
- A MySQL backup of synthetic data restored into a separate test database with eight matching table counts.
- The final TypeScript check and Vite production build passed, using lower memory settings for the Windows host.
- Headless Chrome verified catalog search, language and theme controls, customer sign-in, checkout, the order timeline, a cashier shift, a cash sale, a printable receipt, pickup collection under the original online order and the owner's report for both channels. The mobile storefront fit a 320 px viewport.
- Chrome also verified catalog photo upload, per-device photo and inspection entry during receipt, saved-address editing, the staff notification review screen, and approval of a serialized stock count by a different staff member.
- `npm audit --omit=dev` reported zero advisories for the installed production dependency tree at verification time.

See the [Phase 16 verification](phase-status/phase-16.md) for dependency, accessibility and performance results and the [Phase 17 gate](phase-status/phase-17.md) for staging evidence.

## Pending release inputs

- Approve brand, device imagery, fees and zones, hold periods, cash handling, role overrides, returns, warranty and privacy policies.
- Confirm accounting currency and exchange behavior, tax rules and legal invoice content with the owner and accountant.
- Obtain provider sandbox access, validate merchant credentials and verify callback authentication, settlement and refunds in staging.
- Approve notification recipients and verify email ownership and delivery in staging before enabling external notifications. Back up the photo storage volume with its database references.
- Run the Compose deployment checks on a Docker host. Verify production monitoring, restore procedure, patching and rollback on the selected host. Complete accessibility review, the agreed performance profile and staff UAT before launch.
