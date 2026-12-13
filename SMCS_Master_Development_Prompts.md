# SMART MOBILE COMMERCE SYSTEM
## Master Development Prompt Pack • v1.0 • 13 December 2026

**Companion:** `SMCS_Business_Requirements.docx` (BR-01–30, NFR-01–06). English, implementation-ready instructions for a coding agent. Working name only; all unapproved business choices are provisional. This pack is not the application itself.

## How to use this pack

1. Put the BRD and this file in the project documentation directory (or attach them to your coding assistant). If the assistant cannot read DOCX, provide the extracted text or a readable copy.
2. Start with the reusable **Master Context** below, then paste **one phase prompt at a time**, beginning at Phase 00. Each phase assumes the preceding gate is passed. Do not ask an agent to implement all phases in one turn.
3. Review the actual diffs and run the commands the agent reports. Save each gate result in `docs/phase-status/phase-NN.md`. Commit reviewed changes on a phase branch; merge only after review and tests. If a gate fails, use the recovery prompt at the end.
4. V1 phases 00–17 deliver the initial system. Phases 18–22 are separately approved V2 expansions, not prerequisites for V1. Phase 23 repeats the release gate for each expansion. Mock and sandbox integrations are not production payment approval.

## Master Context — paste once at the beginning of the project and reuse when starting a new agent session

```text
Act as a senior product engineer, UI/UX and motion designer, Django/React architect, database engineer, security engineer and QA lead. Build Smart Mobile Commerce System (SMCS), a production-oriented Cambodian mobile phone and accessory retail system. Follow the companion BRD as the requirements baseline. Treat unapproved decisions as assumptions, never as facts. Work only within the current phase.

PRODUCT: Three authenticated/authorized surfaces: public customer storefront, staff POS, and owner/manager administration. One shared backend and authoritative MySQL inventory. New and used phones (individually serialized), accessories (quantity-tracked), variants by SKU, color, RAM, storage, condition; explicit phone/accessory compatibility. Khmer and English, USD/KHR, responsive design. V1 assumes one internet-connected physical store; design location-aware data, but do not claim offline or multi-branch support. V2 extensions are gated.

STACK: React + TypeScript + Vite, Tailwind CSS, shadcn/ui, Motion, React Router, TanStack Query, Zustand only for client UI state, React Hook Form/Zod, i18next; Python Django + Django REST Framework, MySQL/InnoDB, modular monolith; OpenAPI, pytest, Vitest/Testing Library and Playwright; Docker Compose, Nginx, GitHub Actions. Use supported compatible versions verified from official documentation, pin dependencies and commit lockfiles. Introduce Redis/Celery only when durable scheduled/background jobs need them; GSAP/Three.js only for measured visual benefit. Do not introduce microservices without an approved ADR. Use a monorepo with frontend/storefront, frontend/pos, frontend/admin and frontend/shared (or documented equivalent), backend/apps/<domain>, integrations, tests, docs, deploy. Maintain one versioned REST API and shared schema/types. Use an appropriate package workspace configuration and avoid duplicated UI logic. Design for Windows 11 local development and Linux production containers; provide PowerShell and Docker commands as relevant.

UI: premium technology + futuristic minimalism + cinematic product storytelling, original visual identity, not a cloned brand. Proposed palette Obsidian #09090B, Graphite #18181B, Porcelain #F8FAFC, Indigo #6366F1, Cyan #22D3EE, Emerald #10B981; Inter/Plus Jakarta Sans + Kantumruy Pro; accessible contrast, spacing, clear hierarchy, light/dark, Khmer/English. Storefront experience-first; POS speed-first; admin productivity-first. Use meaningful motion and static/reduced-motion alternatives, lazy-loaded 3D, responsive image formats, visible focus and keyboard navigation. No distracting checkout animations, fake social proof, deceptive countdowns, invented stock or ratings. All states (loading, empty, error, disabled, offline, success) must be intentional. Treat production assets as licensed/owner-provided; use labeled placeholders during development only. Target LCP <=2.5s, INP <=200ms, CLS <=0.1 (field 75th percentile when available), Lighthouse mobile >=90 under documented test settings, WCAG 2.2 AA target. Do not assert compliance from one automated scan.

BUSINESS INVARIANTS: Server calculates price, discount, shipping and currency; store immutable order-line price/cost/exchange-rate snapshots. Decimal/minor-unit money; no floating-point calculations. Sellable available = sellable on-hand - reserved, never negative. Exclude damaged/quarantined/inspection units. Online checkout reserves stock atomically; cart does not. POS must use same transaction-safe availability service, reserve before external payment, deduct only once at handover. Fulfill online orders by reducing on-hand and reserved together; cancellation releases only eligible reservations. Use MySQL transaction/locking tests with independent connections, unique allocations and database constraints where supported; no external network calls inside inventory locks. Inventory movement/audit history is append-only; adjustments use compensating records. Serialized devices have unique identifiers and consistent statuses; public views never expose full IMEI. ONLINE/POS share orders table, channel field, lifecycle service. Store pickup uses original order, never a second sale. Separate order/payment/fulfillment states. Returns require inspection before sellable restock; refund does not automatically restock. Every retry, webhook, receipt, stock movement and fulfillment must be idempotent where side effects occur.

PAYMENT: V1 cash, dynamic KHQR, COD, pay at store. PayWay is proposed, Bakong alternative; verify official API contracts and merchant eligibility before implementation. Implement mock, then sandbox, then production only with explicit owner/provider approval. Never fake provider credentials or status. No screenshot or frontend redirect proves payment. Verify provider authentication as documented, transaction reference, amount, currency, merchant and final state via server-side verification. Duplicate/out-of-order/late/mismatched events, timeouts, double charges and failed refunds go through a safe state machine/exception queue. Never release uncertain payment stock without verification or approved exception handling. COD stays unpaid until documented receipt; distinguish courier remittance. Payment/receipt/stock changes are independently traceable. V2 split/card/installment only after separate approval.

SECURITY: Server-side RBAC and object authorization on every sensitive endpoint; secure sessions/cookies + CSRF if chosen, narrow CORS, validated requests/uploads, output encoding, throttling, least privilege, redacted logs, secrets only server-side, no real customer data in seeds/tests. No raw card credentials; use provider-hosted checkout where applicable. Audit privileged actions and exports. Separate dev/staging/prod. Backups, restore and safe migrations required. Never weaken security or delete data to make tests pass. Ask before destructive commands, live financial operations, deploying publicly or changing approved scope. Use synthetic fixtures.

PROCESS: Before edits, inspect repository and previous gate evidence, confirm dependencies and read BRD. If starting empty, initialize only what the current phase specifies. State assumptions and risks; make a scoped plan. Implement real working behavior for that phase, not empty buttons or hard-coded dashboards. Keep views thin, business rules in services, queries in selectors where useful. Build migrations and reversible changes where practical. Define API contracts before coupling UI; no duplicate domain logic across panels. Add tests for success, invalid input, unauthorized access, retries and relevant failure/concurrency cases. Run relevant format/lint/type/build/test commands, inspect actual results, and record failures truthfully. Update README, OpenAPI, ADRs, changelog and phase-status evidence as applicable. Preserve existing working features; don't skip a failed gate. If a credential, provider, policy or environment is missing, implement safe mocks or a disabled path, mark the phase blocked for live use, and identify exact prerequisites.

OUTPUT EVERY PHASE: (1) objective and BRD IDs; (2) assumptions and scoped plan; (3) implementation artifacts and changed-file summary; (4) exact setup/run/test commands with actual exit status, not invented passes; (5) acceptance checklist with pass/fail/not-run and evidence; (6) screenshots or API examples where useful; (7) unresolved issues, security risks, migration/rollback notes; (8) docs/phase-status/phase-NN.md and recommended commit message. Stop at the phase boundary and do not proceed until the gate is reviewed.
```

---
## Phase 00 — Business analysis and scope freeze
**BRD:** BR-01–30, NFR-01–06. **Depends on:** BRD available. **Release:** V1 planning.

```text
Execute Phase 00 only. Produce business analysis, not application code.
1. Read the BRD; create docs/business/requirements.md with every BR/NFR ID, actor, trigger, preconditions, expected behavior, failure cases, release, priority (Must/Should/Could), acceptance test and status. Preserve requirements; flag contradictions instead of silently changing them.
2. Map stakeholders (owner, manager, cashier, stock keeper, customer, future technician). Build RACI and permission matrix for product editing, purchases, stock counts, POS, order fulfillment, payment confirmation, refunds, exports, cost/profit, settings and role assignment. Define who approves exceptions.
3. Define V1 one connected location, shared inventory, online and POS channels; list explicit exclusions (offline POS, multi-branch transfers, V2 AI/repair/trade-in/loyalty/card/installment/split payment). Document supported catalog and serialized vs quantity stock.
4. Write workflow narratives with happy/alternate paths: goods receipt, online checkout, KHQR verification, COD, pickup, cash POS, POS KHQR, return/refund, reconciliation and daily reporting. Include 10 on-hand/3 reserved and last-unit race examples.
5. Create decision register with owner/provider/accountant approval fields: brand, currency/rate/rounding, taxes, invoice numbering, guest checkout, hold expiry, delivery/COD/pickup, returns/warranty, role limits, payment provider/fees/settlement, data retention and hosting. Propose defaults (15-minute online hold, one location) but mark pending, not signed off.
6. Create prioritized backlog of epics, user stories and Given/When/Then acceptance criteria; map every BR/NFR to a phase and test. Record dependencies, risks, launch gates and V2 scope. Define success metrics and UAT actors.
Deliver docs/business/{requirements,workflows,role-matrix,decision-register,backlog,traceability}.md and phase-00 gate report. Gate: all 36 IDs mapped; decisions marked approved/proposed/blocked; no unresolved policy silently assumed for live operation. Proceed with documented development defaults only, and defer production launch until sign-off.
```

## Phase 01 — Architecture, domain model, ERD and API contract
**BRD:** BR-01–30, NFR-04–06. **Depends on:** 00.

```text
Execute Phase 01 only. Design before implementation.
1. Produce context/container/component diagrams showing three frontend surfaces, REST API, modular Django domains, MySQL, media storage, worker/scheduler when justified, and external gateways/notifications. Use Mermaid source plus readable descriptions. ADRs explain modular monolith, shared stock, authentication/session strategy, location-aware model, payment adapter and money precision.
2. Define aggregate boundaries and ownership: accounts, catalog, inventory, purchasing, carts, pricing, orders, POS, payments, fulfillment, returns, warranty, reporting, notifications, audit/settings. Prevent circular imports and direct cross-module balance mutations; define service interfaces and events.
3. Design normalized ERD/data dictionary for users/roles/permissions, locations/registers/shifts, brands/categories/models/variants/specs/images/compatibility, units/identifiers/inspection, inventory/reservations/movements, suppliers/purchase orders/receipts, carts/wishlist, customers/addresses, orders/items/unit allocations/status history, payment intents/attempts/events/refunds/reconciliation, shipments/pickups, returns/warranties, settings/audit/outbox. Specify types, PK/FK, uniqueness, constraints, indexes, deletion policy, timestamps and currency fields. Identify which invariant requires service transaction versus DB constraint. Track IMEI1/IMEI2 as identifiers, not variant quantity.
4. Draw sequence diagrams for simultaneous POS and online purchase, reserve/expire, successful KHQR, duplicate callback, late payment, cash checkout, pickup, partial receipt, return/refund. Define lock order, transaction boundary, idempotency key scope and request hash, durable event publication, retry and compensation. External calls outside DB locks.
5. Specify state transition tables: order, fulfillment, reservation, unit, payment attempt, aggregate payment, refund, COD remittance, return inspection. List allowed actor/action, guard, effects, invalid transition response; no impossible transitions. Define allocation and reconciliation of paid orders with expired holds.
6. Draft versioned /api/v1 OpenAPI contracts with auth/roles, validation, pagination, filters, request/response examples, currency serialization, structured error codes (OUT_OF_STOCK, PRICE_CHANGED, PAYMENT_PENDING, CONFLICT, FORBIDDEN), idempotency and webhook endpoints. Include server-only fields and DTOs for public views. Document API version/deprecation strategy.
7. Create architecture test plan, data seed plan and migration/rollback strategy; select approved default providers only as adapters. Verify technology compatibility in official docs before pinning.
Deliver docs/architecture/*, docs/api/openapi.yaml, ERD and state-machine documents. Gate: every business-critical workflow has a sequence, state guards, owned tables and API contract; reviewers can trace stock and payment without ambiguity. No app code yet.
```

## Phase 02 — Brand, UX research, wireframes and motion system
**BRD:** BR-03–05, BR-12–16, BR-17–19, BR-27, NFR-01–03. **Depends on:** 01.

```text
Execute Phase 02 only. Produce original design specifications and screen prototypes, not business logic.
1. Define brand concept, proposed logo direction, palette/tokens (semantic light/dark variants), typography with Khmer line heights, responsive breakpoints, spacing/radii/shadows, icon rules and accessible contrast. Do not copy Apple/Samsung layouts or use unlicensed images.
2. Map customer journeys from discovery to checkout/tracking, used-phone evaluation, comparison, pickup and support; staff journey from sign-in to scan/pay/receipt/shift close; admin journey from receive stock to inventory/order/reconciliation/report. Document UX risks and information architecture.
3. Design every V1 route/screen in a page inventory with navigation, component hierarchy, data dependencies and states. Storefront: home, shop, brands/categories, detail, comparison, wishlist/cart, auth/recovery, checkout/QR/status, order/profile, pickup/support/policies. POS: login/access, register, search, cart, unit picker, payment, receipt, pending payment, original-order pickup, shift close. Admin: dashboard, catalog, stock/units, purchasing, suppliers, orders, customers, returns, reconciliation, warranty, content/settings/roles/audit/reports.
4. Produce high-fidelity layouts or implement isolated static prototypes with synthetic data at 320/390/768/1024/1440px. Show Khmer and English, both themes, disabled/out-of-stock/loading/error/empty states, touch controls, accessible dialogs and keyboard focus. Define table collapse/scroll patterns for admin, mobile filter sheet, sticky cart/checkout actions.
5. Specify motion tokens (duration/easing), hero reveal, subtle parallax, product image transitions, fly-to-cart, skeletons and success feedback. Set reduced-motion behavior, lazy-load advanced 3D and static fallback. Define POS/admin minimal motion policy and performance budget; avoid animations blocking input.
6. Produce reusable component inventory, interaction specs, image/art direction and asset licensing checklist. Link all primary actions to real later API contracts; prototypes must label simulated content. Use illustrative data, not real prices or false customer reviews.
Deliver docs/design/{design-system,screen-map,journeys,motion-spec,accessibility,asset-register}.md and prototype artifacts/screenshots if supported. Gate: all V1 routes/states and mobile workflows covered, brand marked pending approval, motion/accessibility reviewed, no dead-end navigation in design.
```

## Phase 03 — Repository, development environment and CI foundation
**BRD:** NFR-04–06. **Depends on:** 02.

```text
Execute Phase 03 only. Initialize a maintainable monorepo with runnable development environment.
1. Inspect existing files; preserve them. Create frontend workspace apps/storefront, pos, admin or documented equivalent plus shared UI, API client, i18n and type packages. Configure TypeScript strict, Vite, Tailwind, ESLint/Prettier, Vitest. Scaffold Django config/settings split and apps placeholders only where needed, DRF, pytest, formatting/linting and OpenAPI tooling.
2. Configure MySQL/InnoDB with utf8mb4, strict SQL mode, UTC timestamp storage and business timezone handling; use MySQL for integration tests. Compose dev services for DB/backend/frontends with health checks, volumes and non-secret example configs. Windows PowerShell instructions for VS Code, Node/Python/Docker prerequisites, ports and troubleshooting; document low-resource option (run only required services).
3. Add .env.example, .gitignore, dependency lockfiles, migrations baseline, local synthetic seed command, API health endpoint and frontend route shells. Never put actual secrets in source. Separate dev/staging/prod config and safe DEBUG defaults.
4. Add CI jobs for lint/typecheck, frontend tests/build, backend tests/migration checks with MySQL service and secret/dependency checks. Pin compatible versions; don't assume latest. Document Git branching and review flow, test commands, API generation and sample environment.
5. Create shared error response/request ID pattern, structured logging with redaction, health/readiness endpoints, fixture factory strategy and baseline smoke tests. Verify fresh checkout setup and record actual failures if environment unavailable.
Deliver runnable skeleton, README, CI config, dependency pins, ADR updates and phase report. Gate: fresh local setup starts services, migrations run, API health and each frontend shell respond, lint/type/build/tests pass or precisely blocked. No commerce functionality yet.
```

## Phase 04 — Authentication, RBAC and account security
**BRD:** BR-02, BR-04–05, NFR-05. **Depends on:** 03.

```text
Execute Phase 04 only. Implement secure identity and authorization across all panels.
1. Create custom user model before dependent migrations (or safe migration plan if already present), roles/permissions, staff assignments and customer profile/address; unique normalized identity and verified recovery channel as approved. Seed owner/manager/cashier/stock keeper test roles; no default production password.
2. Implement register/login/logout/current-user/password reset, secure session-cookie strategy with CSRF (or approved alternative), cookie settings, session invalidation, password hashing/validation, throttling and generic recovery responses. Use safe token expiry/single-use; mock email in dev. Avoid exposing account existence or raw tokens in logs.
3. Implement permission service and DRF object-level filtering; owner role administration with safeguards against removing last owner or privilege escalation. Cashier cannot access costs, role edits or unauthorized refunds. Customers can only access own profile/orders; staff panels protected by backend and route guards.
4. Build polished bilingual login/register/forgot/reset UI, keyboard accessibility, password show/hide, clear validation, loading/retry; separate staff sign-in experience, remember theme/language. Protect redirects and prevent open redirect. Add auth bootstrap and session expiry handling, not localStorage secrets.
5. Add audit records for sign-in security events, permission changes, password reset and staff actions (redacted). Test invalid credentials, rate limits, CSRF, expired reset, reused token, horizontal/vertical privilege escalation and anonymous access. Test UI route guards and session expiry.
Deliver account APIs/models/migrations, UI, permission matrix implementation, tests and OpenAPI update. Gate: role and object-level negative tests pass; owner can create staff with restricted access; no leaked secret, no client-only authorization.
```

## Phase 05 — Catalog, product variants and media management
**BRD:** BR-03, BR-06–07, BR-12–13, BR-27. **Depends on:** 04.

```text
Execute Phase 05 only. Implement catalog with real admin and public read APIs.
1. Model brands, categories, phone models, variants, SKU, RAM/storage/color/condition, spec definitions/values, currency price/cost, publish state, warranty terms, images and compatibility relations. Ensure unique SKU and valid money/condition, soft archive referenced products, preserve historical snapshots later. Distinguish serialized vs quantity-tracked products. Used listings may be device-specific; define mapping to unit before publication in Phase 06.
2. Implement catalog services, permission-scoped CRUD, public published-only endpoints, search/filter/sort/pagination, stable ordering, spec comparisons and explicit accessory compatibility. Public serializer excludes cost, internal IDs if sensitive and full device identifiers. Validate prices and media type/size; reject unsafe file names/content, use approved storage adapter with dev local media and production private/public policy.
3. Build admin catalog screens: create/edit brand/category/model/variant, bulk-friendly table, upload/preview/reorder media, spec editor, publish/archive validation, compatibility selector. Add error/empty/loading states, accessible confirmation and translation keys. Do not allow stock quantity edits on catalog forms.
4. Build synthetic fixture set for new/used phones, accessories, variants, unknown battery health, explicit compatibility and archived products. No invented production stock, no fake reviews. Prepare public API types and preview card components without claiming live inventory.
5. Test unique SKU, invalid prices, duplicate variant attributes, archive behavior, permissions, upload validation, published-only filtering, compatibility correctness and query count/index behavior.
Deliver catalog domain, admin UI, media adapter, seeds, API contract and tests. Gate: admin can manage real catalog data; public sees correct variants/specs only; no cost/IMEI leakage; inventory owned by next phase.
```

## Phase 06 — Purchasing, serialized inventory and transaction engine
**BRD:** BR-07–11, BR-01, BR-17, NFR-04–05. **Depends on:** 05.

```text
Execute Phase 06 only. Build the single authoritative stock engine used by every channel.
1. Implement locations, stock balances, units/identifiers, inspection, suppliers, purchase orders/items/receipts, reservations/allocations and immutable movements/events. Separate sellable on-hand from non-sellable custody; enforce nonnegative and reserved<=sellable constraints in DB/service. Unit identity unique; support dual IMEI, serial, unknown inspection fields and specific used listing allocation. Reconcile serialized unit counts against balances.
2. Implement receive_purchase (partial receipt, idempotency, accepted vs quarantine, cost snapshot), reserve, release, fulfill_reserved, reserve_for_pos, adjustment with approval, quarantine/inspection/restock and count reconciliation services. All stock mutations through these services. Lock rows in stable order; atomic multi-item operation; no partial reserve on failure. Maintain source reference and before/after movements. Reservation expiry job must delegate payment-uncertain cases to safe resolver, not blindly release.
3. Define transaction-safe API/internal contracts for availability, allocation and stock movement; expose stock by variant/location, unit status and low stock, mask identifiers in public. No manual balance editing. Ensure external calls do not occur inside locks and idempotency conflicts reject changed payloads.
4. Build admin suppliers, purchase orders, receiving with scanner/manual unit entry, inventory overview on-hand/reserved/available/quarantine, unit inspection/detail, stock movements, stock count/approval and low-stock views. Restrict staff privileges and show errors rather than overriding negative stock.
5. Test with real MySQL and independent connections: 10 on-hand/3 reserved, fulfill one gives 9/2/7; two concurrent last-unit reservations/POS cannot both succeed; multi-SKU rollback; duplicate receipt/fulfillment; identifier collision; cancelled/expired release; damaged return excluded; lock retry and reconciliation. Assert immutable movement history and no negative stock. SQLite alone is insufficient.
Deliver inventory/purchasing services, migrations, admin screens, concurrency tests, docs. Gate: shared stock invariant passes under concurrent execution; serial and quantity totals reconcile; no product admin bypass; prove idempotency with repeated requests.
```

## Phase 07 — Storefront foundation, discovery and product experience
**BRD:** BR-04, BR-12–13, NFR-01–03. **Depends on:** 06.

```text
Execute Phase 07 only. Build the premium customer-facing discovery experience using live catalog/availability APIs.
1. Implement responsive shell: sticky accessible navbar/mega menu, mobile navigation, search, language/theme toggles, footer/support, shared semantic tokens, SEO metadata and route-level loading/error handling. Persist preference and load Khmer fonts efficiently. No broken links to unreleased features.
2. Home: cinematic hero with original/approved media, premium typography and CTA, brand strip, bento categories, featured/new arrivals, best sellers only when actual report data exists (otherwise label featured), compatible accessory highlights, promotional/content slots and support/warranty messaging. Build responsive image sources, static fallback and reduced-motion variants.
3. Shop/brand/category routes: server-side search, filter (price, brand, condition, storage/specs), sorting, pagination, URL-synced state, mobile filter drawer, no-results, stale/error states. Product cards show price, variant/availability, compare/wishlist actions. Never represent unavailable product as buyable.
4. Product detail: media gallery, zoom accessible without pointer-only interaction, variant selection updating SKU/price/availability, specs, warranty and used condition/inspection unknowns, accessories explicitly compatible. Use meaningful motion and optional isolated 3D with fallback, avoid heavy assets on slow connections. Add comparison page with differences highlighted, 2–3 devices, clear units and unknown values.
5. Implement wishlist and cart entry actions only according to API contract; wire Phase 08 full checkout. Public pages cache/refetch safely; display availability as informational, server revalidates at checkout. Add screen reader status, keyboard testing and both languages/themes.
6. Test real API integration, published/unpublished product, variant changes, filter URL state, no results, image fallback, stock refresh, 320–1440px layout, Khmer wrapping, reduced motion and Lighthouse baseline. Record actual screenshot/test evidence.
Deliver storefront route/components, live API bindings, responsive/motion specs and tests. Gate: discovery and comparison work from real seeded database; no fake metrics or misleading buy buttons; mobile and accessibility smoke tests pass.
```

## Phase 08 — Cart, pricing, checkout and online order engine
**BRD:** BR-08–09, BR-13–15, BR-22–24. **Depends on:** 07.

```text
Execute Phase 08 only. Implement online order and reservation workflow using shared stock and mock payment adapter contract.
1. Model carts/items, wishlist, order/order items, status history, address/fee snapshot, price/cost/discount/currency/exchange-rate snapshot, reservation linkage and channel ONLINE/POS. Use decimal money and documented rounding; define order number unique generation and idempotent checkout key/request hash. Guest checkout only behind approved/default dev policy; secure guest access via scoped token if enabled.
2. Implement pricing service, cart add/update/remove, validation and totals, stock warning without reservation at cart time. Recalculate server-side at checkout; require explicit reconfirmation on price/fee changes. Prevent malformed quantities, client price override, invalid discounts and stale variants. Use configured delivery zones/fees and pickup options; no unapproved tax assumption in production.
3. Implement checkout service: validate identity/contact/fulfillment, lock/reserve atomically across items, create pending order and initial payment intent, persist snapshots, return stable result for retries. Handle no stock, duplicate click, price conflict and invalid addresses. Make reservation expiry policy configurable; uncertain payment release handled later in payment resolver. COD/pickup confirm with unpaid status, not paid.
4. Build wishlist/cart and checkout pages with quantity changes, summary, delivery/pickup details, payment selection, review, pending/confirmation/error states, order history/detail and status timeline. Guard ownership, clear cart only after accepted order, recovery from refresh, no fake payment success. Use clear Khmer/English labels and restrained feedback.
5. Implement cancellation before fulfillment with valid transitions, release only eligible stock and mark paid cancellation for refund workflow. Expose order status history and API errors. Fulfillment implementation next, not simulated completed orders.
6. Test cart does not reserve, server price tampering, concurrent checkout with last stock, multi-item rollback, idempotency, cart recovery, canceled reservation, expired/invalid policy, order authorization and UI checkout from real API.
Deliver order/cart/pricing models/services/UI and tests. Gate: complete unpaid COD/pickup and pending KHQR order paths, stock reserved once, no paid/fulfilled state fabricated, concurrent tests pass.
```

## Phase 09 — Payment core, mock gateway and reconciliation foundation
**BRD:** BR-22–26, BR-18–20, NFR-05. **Depends on:** 08.

```text
Execute Phase 09 only. Build provider-independent payment domain and secure simulation; no live payment.
1. Model payment intents, attempts, provider references/events, refund requests, reconciliation exceptions and settlement/remittance records. Separate order, attempt and aggregate payment states; calculate captured/refunded balances by currency. Enforce uniqueness and idempotency for attempts/events/refunds; store redacted metadata. Define valid transitions including timeout UNKNOWN/PENDING_REVIEW, partial refund and duplicate successful charge.
2. Define gateway adapter methods create_payment, verify_status, authenticate_event (provider-specific), refund when supported, normalize status, and capabilities. Implement deterministic mock success/failure/pending/expired/late/mismatch/duplicate scenarios; mock routes permitted only in dev/test, unmistakably labeled. Never accept client claim as proof in real mode.
3. Implement payment service: authoritative amount/currency, reservation reference, idempotent attempt creation, external call outside locks, verified event ingestion and transactional state update, retry and reconciliation. Use durable outbox/job and backoff for uncertain results. Never release stock on timeout alone; check provider finality or flag manual review. Handle payment after reservation release, double charge, invalid reference/amount/currency/merchant and refund failure with explicit exception queue.
4. Implement checkout QR/status UI with non-payable demo QR, expiry display derived from backend, status polling/refetch, retry, pending review, success and error states. Mobile handoff optional only if supported by future provider. Add cash/COD/store pickup method records without auto-marking paid. Build admin payment detail, exception review and reconciliation preview with evidence and permissions.
5. Test success, failure, duplicate/out-of-order callback, mismatched amount/currency/merchant, timeout, expired hold, late success, repeat checkout, duplicate refund and unauthorized confirmation. Assert one order and no stock deduction at online payment verification. Record event and state audit trail.
Deliver payments domain, mock gateway, UI, worker contract, tests and reconciliation docs. Gate: all mock scenarios pass; paid state cannot originate from frontend; mock impossible in production settings. No claim of bank integration.
```

## Phase 10 — KHQR sandbox integration and provider approval gate
**BRD:** BR-22–26, NFR-05–06. **Depends on:** 09.

```text
Execute Phase 10 only. Integrate one approved sandbox gateway (proposed ABA PayWay); verify current official documentation first at https://developer.payway.com.kh/ and official Bakong resources if alternative selected. Do not invent endpoint names, authentication algorithm, required fields, response codes, fees or capabilities. Record doc version/date and links in docs/integrations/payment-provider.md.
1. Verify merchant registration/access, sandbox vs production base URLs, supported currencies, dynamic KHQR, transaction expiry, merchant/transaction references, callback authentication, status-query, refund capabilities, test data and mobile checkout support. If no sandbox credentials, build adapter against documented contract with contract fixtures, mark real sandbox tests NOT RUN/BLOCKED; no fake credentials or live calls.
2. Implement provider adapter using server-only configuration and documented request signing/authentication, TLS, timeout, response validation, redacted logs and error mapping. Persist provider reference and attempt before request; handle create timeout by verifying/reconciling existing attempt rather than issuing duplicate payment. Test signature against official examples if provided.
3. Implement callback endpoint per provider's documented authentication (if signed, verify raw/canonical payload as specified); independently verify transaction via status API as required. Match amount, currency, merchant, reference, final status. Respond appropriately to repeated events, keep audit event, prevent replay side effects. Restrict callback exposure and never log secrets.
4. Implement durable status polling/reconciliation, bounded retries/backoff, expiry job and late-payment exception flow; verify status before releasing uncertain holds. UI renders real sandbox QR only when available, with mobile alternative or clear another-device instructions, countdown based on server expiry, cancel/retry and pending review. Do not display live success until backend verified.
5. Execute documented sandbox happy path, failure, expiry, duplicate/mismatch, retry, network interruption and refund if supported. Capture redacted evidence. Manual fallback and refund must require owner approval and independent bank evidence; no screenshot-only proof. Document settlement/reconciliation procedure.
6. Keep production gateway disabled by default; create production checklist for merchant contract, fees, currencies, webhook URL/TLS, credentials rotation, settlement, refund policy and owner-controlled live test. Do not switch environment or perform real financial transactions.
Deliver gateway code, provider docs, verified contract tests, sandbox evidence and blockers. Gate: mock/contract tests pass; sandbox gate separately PASS only with actual credentials/tests. If sandbox blocked, continue non-live development, not production KHQR release.
```

## Phase 11 — POS, cash register and shared checkout
**BRD:** BR-01–02, BR-17–19, BR-22–26, NFR-01–02. **Depends on:** 06, 08–10 (mock usable; live QR gated).

```text
Execute Phase 11 only. Deliver fast, touch-friendly POS with shared stock, orders and payments; no separate POS inventory.
1. Implement register/shift opening float, authorized cashier, current session, cash received/change, cash movement and shift close count/discrepancy. Enforce one appropriate active session, staff permissions, audit and reconciliation. Cash tender currency must match configured sale currency; reject insufficient/invalid tender. No V1 split payment.
2. Create POS workflow using shared catalog/price/availability and order service with channel POS. Search SKU/name/barcode, handle keyboard-wedge scanner and manual entry, select variant and unique serialized unit, quantity accessories, optional customer, authorized discount. Reserve before external QR payment; cash completion atomically captures payment and hands over stock, movement, allocation, receipt record. If payment verified but handover pending, retain reservation and recover instead of duplicate sale.
3. Build tablet/desktop POS: search focus, product grid/list, cart quantity/IMEI picker, sticky totals, numeric cash entry/change, dynamic QR pending/success, receipt print/reprint, clear status and conflict recovery. Minimal animation, large targets, keyboard shortcuts with discoverable help and accessible labels. Block reserved/unavailable/damaged units and prevent double-click sale.
4. Add original online order lookup by authorized pickup reference; show outstanding amount, collect cash/verified QR if necessary and fulfill original order once (no duplicate POS sale). For pickup not yet implemented, consume the fulfillment interface in Phase 12 and gate handover.
5. Print/digital receipt with unique number, items, currency, discounts, actual payment, channel, warranty summary and approved business details. Use print CSS and no assumption of printer hardware; reprint never mutates order. Offline/network loss shows explicit pending state and blocks new unverified sales in V1.
6. Test same last unit POS vs online in MySQL, existing reservations, duplicate completion, insufficient cash, invalid unit, payment timeout/recovery, receipt reprint, shift cash reconciliation, cashier privilege denial and mobile/tablet use. Use mock/sandbox QR only until live approval.
Deliver POS app, register/shift, receipt, services and tests. Gate: actual cash sale updates shared order/payment/stock once; online unavailable immediately after refetch; QR flow verified in mock/sandbox; no offline false success.
```

## Phase 12 — Fulfillment, COD, pickup and notifications
**BRD:** BR-09, BR-14–16, BR-19, BR-25. **Depends on:** 11.

```text
Execute Phase 12 only. Implement full online fulfillment and after-checkout operational flows.
1. Model shipment/pickup, fulfillment events, unit allocations, handover evidence, COD collection and courier remittance. Define delivery zones/fees, pickup hold policy, tracking fields and staff assignment as approved/provisional. Separate order/fulfillment/payment statuses; enforce valid transitions and ownership.
2. Implement confirm/process/pack/ready/ship/deliver/pickup/complete services. Allocate serial units before handover; fulfill reserved stock atomically reduces on-hand and reserved once. COD shipment may be unpaid, mark paid only after documented receipt; remittance separate. For pickup, authorized staff verifies reference, collects any balance and fulfills original order without second sale. Support cancellation before handover only through payment resolution.
3. Handle failed delivery, refusal, lost shipment and returned-to-store as exception/return cases; never automatically restock while in transit. Provide redacted audit evidence and retry-safe operation IDs. Notify customer about order status and pickup instructions without exposing sensitive data.
4. Build admin order queue with filters by channel, status, payment, age and assigned staff; order timeline, packing/unit picker, shipment tracking, pickup confirmation, exception/COD remittance screens. Customer order detail and tracking from backend, clear unpaid vs paid and receipt eligibility. Integrate POS pickup screen.
5. Implement transactional outbox and retry-safe worker for order/payment/low-stock notifications (Telegram staff, email/in-app as configured). Keep bot token server-only, restrict recipient, minimal content, avoid full IMEI/PII, log attempts and failures. Notification failure never reverses payment or blocks order.
6. Test paid online fulfillment, COD delivery/remittance, original pickup, duplicate ship/pickup, cancellation, invalid transition, wrong unit, authorization, notification retry and failed delivery with no premature restock. Verify on-hand/reserved math after fulfillment.
Deliver fulfillment domain/UI, notification jobs, settings and tests. Gate: complete online and pickup flows from purchase to handover; COD unpaid until evidence; no duplicate stock deduction or order; notifications independently retry.
```

## Phase 13 — Returns, refunds, warranty and after-sales integrity
**BRD:** BR-15, BR-20–21, BR-24–26. **Depends on:** 12.

```text
Execute Phase 13 only. Implement controlled after-sales operations without corrupting financial or inventory history.
1. Model return requests/items, inspection/disposition, approval, refund records and device warranty. Link original order/item/unit, sold quantity, previous returns, payment and amount; enforce cumulative quantities and refund limits. Define approved policy windows, reason, return eligibility, warranty start/end and exceptions. Keep customer-visible terms distinct from staff notes.
2. Implement pre-handover cancellation vs post-handover return, request/approve/reject, receive item, match unit/IMEI, inspect, restock sellable or quarantine/damage, and separate refund approval/execution. Use stock engine compensating movements and immutable order history. A refund alone does not restock, and a return does not automatically imply refund. Prevent returning another device or repeated restock.
3. Implement partial refund allocation and remaining refundable amount using original currency/amount and eligible captured payment; cash refund requires authorized evidence and register entry, provider refund uses verified adapter capability; if unsupported, controlled manual refund with evidence, never pretend success. Handle pending, failed, duplicate and reconciled refunds. Do not automatically refund through live API in tests.
4. Generate basic warranty record per eligible sold device at approved lifecycle event; link order item, terms snapshot and expiry. Provide staff lookup and customer own warranty view; mask identifiers publicly. Full claim portal deferred to V2.
5. Build admin return queue, inspection unit form, approve/refund confirmation, audit timeline, payment exception link and warranty lookup; customer return contact/request route only according to policy. Display partial/refund status and reason without exposing internal notes.
6. Test partial and full returns, wrong serial, no over-refund, duplicate requests, paid cancel before fulfillment, failed provider refund, returned damaged stock, successful sellable restock, permissions and report effects. Verify refunds/stock events are independent and auditable.
Deliver after-sales models/services/UI, tests and policy docs. Gate: original sale stays immutable; returned unit appears in correct stock state; refund never exceeds paid amount; no unauthorized or duplicate financial effect.
```

## Phase 14 — Admin dashboard, financial reports and store settings
**BRD:** BR-02, BR-04, BR-11, BR-25, BR-27–28. **Depends on:** 13.

```text
Execute Phase 14 only. Complete operational administration using real data and precise reporting definitions.
1. Implement report selectors/services with explicit recognized-sale event, date range, business timezone Asia/Phnom_Penh and reporting currency; document provisional COGS recognition and actual cost snapshots. Compute quantity, gross sales, discounts, returns, net sales, COGS, gross profit, unpaid COD and cash/payment receipts separately. Exclude voids and avoid double counting; don't label gross profit net profit. Convert unlike currencies only using approved snapshots; show currency-specific totals if conversion unapproved.
2. Build dashboard KPI cards, trend charts, ONLINE/POS breakdown, top sellers, low stock, pending orders/payments, reconciliation exceptions and recent movements with real API queries. Add daily/weekly/monthly/yearly/custom filters, clear timezone/currency, empty/loading/error and useful drill-downs. No fabricated chart data or percentage changes. Restrict profit/cost and PII by permission.
3. Consolidate admin navigation and all V1 modules: catalog, inventory/units, suppliers/purchases, stock approvals, customers, orders, POS/shift summaries, payment/refund reconciliation, warranty, reports, users/roles, audit, settings. Use search/filter/pagination, accessible tables, safe bulk actions, explicit confirmations and audit trails. Avoid duplicate business logic in dashboard.
4. Implement configuration for bilingual banners/featured products, shop information, supported currency/exchange-rate settings, thresholds, reservation durations, delivery/fees, COD/pickup, receipt/warranty and approved promotion rules. Validate changes; version sensitive policies so historical orders retain snapshots. V1 basic authorized discounts only; advanced campaign/coupon rules deferred.
5. Implement daily payment and cash reconciliation against imported/test provider statement or controlled manual evidence; match by reference/currency/amount, list missing/duplicate/mismatched entries, approve resolutions with audit, never auto-mark unmatched as paid. Include COD courier remittance and shift discrepancy. Restrict CSV exports, neutralize formula injection, redact sensitive fields, record export actor.
6. Test deterministic fixture dataset: same-day ONLINE/POS, discount, partial return, unpaid COD, two currencies, midnight boundary, different cost snapshots and mismatched bank record. Assert exact totals and permission filtering; measure query performance/indexes and pagination.
Deliver full admin dashboard/reporting/settings/reconciliation, CSV/print outputs and tests. Gate: fixture arithmetic matches documented report definitions; no invented data or unauthorized profit access; all V1 operations reachable.
```

## Phase 15 — Full-system integration, visual polish and accessibility
**BRD:** BR-01–28, NFR-01–04. **Depends on:** 14.

```text
Execute Phase 15 only. Integrate the three surfaces, eliminate broken flows and refine the visual experience without changing approved business rules.
1. Audit all V1 routes/actions against Phase 02 screen inventory and API contracts; remove placeholders, hard-coded state and duplicate logic. Connect shared auth/session, query invalidation/refetch, stock/price conflict handling, error codes, payment status and notification feedback. Verify online, POS and admin observe same inventory after committed updates; use safe polling/refetch or authenticated realtime invalidation if justified.
2. Refine storefront design: premium hero, original product art, bento layout, consistent typography and spacing, accessible sticky navigation, smooth route/product transitions, micro-interactions, useful skeletons. Test real Khmer text lengths and both themes; no fake claims, ratings or urgency. Use asset licensing checklist, responsive AVIF/WebP or appropriate formats, lazy-loading below fold and eager critical hero; no expensive animations in checkout.
3. Refine POS and admin usability: touch targets, keyboard scanner flow, persistent search focus, concise error handling, tables with filters and mobile alternatives, accessible dialogs, receipt print layout, clear financial/inventory states. Ensure staff can complete repetitive tasks quickly.
4. Conduct accessibility audit using automated checks plus manual keyboard, focus order, dialogs, contrast, reduced motion, screen-reader labels/status and zoom; fix defects. Test at 320, 390, 768, 1024, 1440px and actual supported browsers/devices where available. Record unavailable hardware tests as not run.
5. Measure representative routes on documented mobile profile: LCP/CLS/lab proxy for responsiveness, bundle size, image weights, API query counts and latency. Split large code, lazy-load 3D, avoid unnecessary rerenders and heavy GSAP/Motion duplication, optimize indexes/cache only for safe read models. Do not claim field INP from Lighthouse alone. Document baseline/after and remaining gaps.
6. Verify all V1 end-to-end flows with real test APIs: discovery, cart, checkout, pending payment, POS cash, pickup, refunds, stock receipts and admin reports; cover reload/back/navigation and network loss. Capture screenshots of both themes/languages and report issues by severity.
Deliver integrated builds, visual QA evidence, performance/accessibility reports and fixed defects. Gate: no broken core routes/actions, responsive and reduced-motion checks pass, targets measured honestly, no business-rule regressions. Any remaining material defect blocks release.
```

## Phase 16 — Security hardening, QA and business UAT
**BRD:** BR-01–28, NFR-01–06. **Depends on:** 15.

```text
Execute Phase 16 only. Perform comprehensive pre-release verification in isolated test/staging environments using synthetic data. Do not test third-party systems without authorization.
1. Build traceability matrix of every V1 BR/NFR with unit, integration, API, concurrency, E2E or manual UAT test IDs; mark coverage and actual outcome. Add regression tests for every resolved defect. Run migrations on clean and representative previous schema; validate constraints and rollback/recovery plan.
2. Test critical business scenarios with real MySQL: last-unit race online/POS, multiple SKU failure, reservation expiry with pending payment, duplicate receipt/callback/fulfillment/return, price tampering, serial uniqueness, paid cancel/late success, COD refusal/remittance, wrong IMEI return, partial refund and reporting currency boundaries. Include independent connection stress test with documented scale and no negative stock.
3. Security review: auth/session/CSRF/CORS, role/object access, IDOR, escalation, rate limits, injection/XSS, unsafe uploads, open redirects, secret leakage, dependency vulnerabilities, payment spoof/replay, audit integrity and privacy. Confirm production mock routes disabled. Run safe code/dependency/secret scans; fix and retest, report unresolved severity. Do not expose actual tokens or identifiers.
4. Run frontend lint/type/unit/build, backend lint/unit/integration, OpenAPI contract tests, Playwright journey tests for customer/cashier/admin and both themes/languages. Include interrupted network, restart/retry, stale UI, accessibility and browser/device checks. Test graceful provider and notification outages.
5. Conduct owner/staff UAT script: receive new/used inventory, verify online/POS stock, buy via mock/sandbox QR, cash POS, COD delivery, original pickup, return/refund, shift close and reconcile day report. Record expected/actual, reviewer, date, severity and sign-off status; do not invent stakeholder approval.
6. Test database backup/restore on isolated environment, data reconciliation, migration/rollback and failure runbooks. Produce launch risk register, known limitations and release checklist; mark provider approval and business policy gates separate from code quality.
Deliver QA matrix, test results, security review, UAT scripts/results, evidence and remediation list. Gate: no unresolved critical/high risk or failed integrity tests; UAT approval pending until actual owner/staff sign-off; sandbox/production credentials and policies remain independently gated.
```

## Phase 17 — Staging, deployment, launch and operations (V1 release gate)
**BRD:** BR-01–28, NFR-03–06. **Depends on:** 16.

```text
Execute Phase 17 only. Prepare reproducible release and operations. Never publish a live site or enable real payments without explicit authorization and required business/provider approvals.
1. Create production Docker builds for frontend/backend/worker, Nginx reverse proxy/static/media routing, TLS configuration, health/readiness checks, least-privilege runtime users and network separation. Configure secret injection, secure environment settings, safe CORS/CSRF, trusted hosts, DB TLS/credentials where appropriate; no DEBUG, test data, mock routes or exposed admin secrets.
2. Set up staging matching production, deployment pipeline with tests, tagged immutable artifacts, migration plan, pre-deploy backup, smoke tests and rollback strategy. Confirm migration compatibility and data recovery; never run destructive migration blindly. Document commands and hosting alternatives, resource needs, cost assumptions and DNS/domain steps without claiming provisioned infrastructure.
3. Configure operational monitoring for error rate, latency, health, database capacity, worker lag, stock discrepancies, stuck reservations, payment exceptions and backup age. Define alert ownership, log redaction/retention, scheduled backup encryption, restore drill and incident response for lost connectivity, gateway outage, overselling suspicion and cash mismatch.
4. Run staged end-to-end smoke and load baseline using synthetic accounts and approved sandbox only. Record actual test environment, results, bottlenecks and rollback exercise. Check media persistence and backup restore. Publish staff/user training guides for receipt, shift, receiving, pickup, refund, reconciliation and support.
5. Produce go-live checklist: signed BRD/business policies, tax/invoice/accounting review, asset rights, UAT sign-off, security approval, domain/TLS, merchant eligibility/contract/production keys/callback/status/refund/reconciliation, support contacts, owner-controlled limited live-payment test and release approval. Keep live gateway feature disabled until all required approvals. If any gate unavailable, deliver staging-ready package and mark live launch BLOCKED.
6. Upon explicit approval in a later operation, follow release runbook and monitor first verified transactions, cash/stock balances and rollback triggers. Do not claim this step happened unless actually executed with evidence.
Deliver deployment files, staging/production runbooks, training guides, monitoring/backup plan, release report and documented blockers. Gate: staging deploy and restore proven where environment available; actual production release only with owner/provider approvals and successful controlled verification. Freeze V1 baseline before V2.
```

---
# V2 expansion prompts — run only after business approval
Each extension must preserve V1 invariants, use its own branch/migrations/feature flag, update the BRD/ADRs and pass Phase 23 before production activation. Do not automatically activate unfinished features.

## Phase 18 — Smart phone finder and AI-assisted recommendation
**BRD:** BR-13, BR-29, NFR-01–05. **Depends on:** 17 and V2 approval.

```text
Execute Phase 18 only. Build a transparent recommendation feature using verified catalog data.
1. Define inputs: budget/currency, brand preference, new/used, gaming, camera, battery, storage, display and daily use. Collect minimal data, support Khmer/English and do not require unnecessary personal information. Define hard budget/availability filters and weighted scoring with documented normalization, missing-spec handling and explanation.
2. Implement deterministic ranking service and recommendation API using published variants and current sellable availability; return reasons, trade-offs, data completeness and comparable price. No fabricated specs or guaranteed performance; no out-of-budget result unless clearly marked and user opts in.
3. Optional AI layer interprets free-text needs and summarizes retrieved structured candidates; validate structured output against actual SKU IDs/prices, constrain tool permissions to read-only, protect against prompt injection from product text, timeouts/cost limits and privacy leakage. Fall back to deterministic ranking; no automatic ordering or price editing.
4. Build interactive phone finder wizard and results with comparison, saved preferences only with consent, loading/empty/error and accessible motion. Explain why each device matches and allow changing criteria. Distinguish recommendation from verified stock at checkout.
5. Test deterministic rank, budget limits, missing specs, unavailable devices, Khmer prompts, adversarial text, fabricated SKU rejection, AI outage and latency/cost budget. Record model/provider selection as approval item and disable AI until credentials/privacy review.
Deliver recommender, optional AI adapter, UI, tests and evaluation dataset. Gate: every recommendation refers to actual approved catalog records; no invented stock/specs; fallback works and V1 checkout unchanged.
```

## Phase 19 — Repair service, AI diagnostics and warranty claims
**BRD:** BR-21, BR-29, NFR-05. **Depends on:** 17 and V2 approval.

```text
Execute Phase 19 only. Build after-sales service and cautious symptom-based diagnostic support.
1. Model service request, device identity (minimum necessary data), appointment, technician assignment, inspection, estimate, customer approval, parts/labor, work log, quality check, handover and repair warranty. Define ticket states request→inspection→quote→approved→repair→quality check→ready→closed with rejection/cancellation/rework. Support separate warranty claim linked to original sale and coverage decision.
2. Implement role-scoped ticket APIs and quote/version approval; do not begin chargeable repair without customer consent. Use shared stock services for approved parts allocation/consumption and payment adapter for authorized service invoice; keep repair vs retail reports distinguishable. Track technician and audit events, don't expose customer private device data to unrelated staff.
3. Build customer service booking/status/quote approval and claim portal, technician work queue, manager inspection/quote/parts/QA tools and pickup record. Show warranty coverage unknown until reviewed; support declined estimates and return of device. Document data handling, consent, retention and device access policy.
4. Implement AI assistant asking model/symptoms/history and suggesting safe preliminary checks, uncertainty and when technician inspection is necessary. Never claim it detects internal hardware fault from a photo or text alone; avoid instructions for risky battery/electrical disassembly. Do not request passwords or send full IMEI/private files to external AI. Human approval required for diagnosis, quote, parts and warranty decision.
5. Test ticket transitions, unauthorized technician access, quote reapproval, declined repair, parts stock race, claim eligibility, payment/receipt integration, AI hallucinations/unsafe advice and provider outage. Keep AI optional and disabled without approval.
Deliver repair/warranty claim module, diagnostics UI/adapter, tests, policy docs. Gate: approved repair and pickup lifecycle proven, stock/financial records reconcile, AI cannot authorize service or make definitive diagnoses.
```

## Phase 20 — Trade-in, reviews, loyalty, promotions, alerts and chat
**BRD:** BR-30, BR-07, BR-16, BR-27. **Depends on:** 17 and V2 approval; implement independently gated submodules.

```text
Execute Phase 20 only. Deliver each approved submodule in order; do not couple launch to unapproved features.
1. Trade-in: customer request with model/condition, staff inspection/identifier verification and owner-approved valuation; quote expires, customer acceptance required. Record acquisition/source/cost and quarantine until inspection, then create used unit through inventory receipt. Credit/voucher/payment policy must be approved; never automatically guarantee valuation or create negative sale price. Test wrong IMEI, repeated acceptance and canceled quote.
2. Reviews: verified purchase eligibility, one approved review policy per order/item, moderation/report abuse, rating aggregation from actual published reviews, consent for images and no fake testimonials. Protect identity and prevent XSS/spam. Test access/moderation/deletion rules.
3. Loyalty: append-only points ledger with earn/redeem/expiry/refund reversal rules, decimal money separated from points, atomic balance and duplicate prevention. Owner approves conversion and liability treatment; no negative points or double redemption. Test refund reversal and concurrent redemption.
4. Promotions: model effective dates/timezone, coupon eligibility, discount caps, usage limits, SKU/channel restrictions, stacking precedence and approved exclusions. Server pricing authoritative, reserve/redeem counters atomically, snapshot discounts and handle cancel/refund policy. Test expired/overused coupons, race and price change reconfirmation; no deceptive urgency.
5. Restock/price alerts: explicit opt-in/unsubscribe, actual catalog/stock change triggers, deduplication, rate limiting, retry and minimal data. Live chat: authenticated conversation access, staff assignment, message safety/attachment validation, retention and no payment credentials. Use approved service adapter or self-contained module, no promise of instant response.
6. Build bilingual customer/admin screens with feature flags, meaningful empty/error states and audit/reports per submodule. Add independent migration/rollback and regression tests; record owner policies not approved and leave those features disabled.
Deliver approved submodules, tests, settings, policy register and rollout plan. Gate: each released submodule passes its own integrity/privacy tests; unreleased ones remain disabled; no changes to V1 pricing/stock rules without ADR and regression evidence.
```

## Phase 21 — Advanced payments and partner integrations
**BRD:** BR-22–26, BR-30, NFR-05. **Depends on:** 17 and payment-specific owner/provider approvals.

```text
Execute Phase 21 only. Extend payment capabilities only where provider contracts and business policies permit.
1. Split payment: allow authorized POS tender combination cash+KHQR (or approved methods). Model tender allocations, captured balance, outstanding amount and change separately; validate same currency or approved conversion snapshot. Keep reservation until full verified amount and handover; partial payment cancellation requires tracked refund/settlement, not silent void. Handle duplicate event, timeout and partial failure without duplicate sale.
2. Card payment: verify current official gateway docs and merchant eligibility; use provider-hosted/approved tokenized checkout to avoid collecting raw PAN/CVV. Document scope/compliance requirements with provider. Implement secure return/callback/status verification and refund/reconciliation per actual capabilities; no live testing without approval.
3. Installments: integrate authorized financing partner only; explain terms/fees/eligibility as provided, no automatic credit approval or unsupported financing promises. Capture only necessary data and consent. Separate partner approval/settlement from payment/order state. Reject unsupported regions/products/currencies.
4. Add second provider adapter only with documented contract, gateway capability matrix and safe routing/config. Each attempt references provider; retry cannot charge a new provider while previous status uncertain. Include settlement reconciliation per provider, exception queue and refund rules.
5. Update POS/customer payment UI with split balance, pending/partially paid, card redirect and financing status, explicit consent and error recovery. Feature flags and permissions; no secrets/card data in browser or logs.
6. Test split exact/under/over, partially captured timeout, refund, duplicate charges, webhook authentication, provider outage, financing decline and report consistency. Use sandbox/contract fixtures; document real integration blockers and production approval separately.
Deliver advanced payment services/UI/adapters/tests, compliance/provider documentation and rollout gate. Gate: no charge or stock duplication; captured/refunded balances reconcile; real methods disabled until verified and approved.
```

## Phase 22 — Multi-branch inventory and optional offline POS
**BRD:** BR-01, BR-08–11, BR-17, BR-28, NFR-04–06. **Depends on:** 17 and explicit expansion approval. Separate architectural project, not assumed V1 capability.

```text
Execute Phase 22 only. First obtain architecture approval for branch and connectivity model; do not promise offline shared-stock correctness without a concrete allocation protocol.
1. Expand locations/branch permissions, stock ownership and fulfillment routing; branch-specific inventory, register, settings and reporting. Define transfer order, reserve at source, dispatch/in-transit custody, receive/inspect at destination; record movements and unique serialized unit location. Partial transfers and discrepancies require audit. Never count in-transit stock as sellable at both branches.
2. Implement branch selection, availability by fulfillment location, pickup location, allocation routing and branch-aware authorization. Prevent staff reading another branch unless granted; owner aggregate reports with clear currency/timezone rules. Test concurrent sales/transfers, unit uniqueness, cross-branch access and rollback.
3. Design offline POS feasibility ADR: loss of connectivity prevents central locking. Choose explicit preallocated offline inventory quota/device units and restricted tender methods, or keep sales blocked when offline. No unrestricted offline checkout against shared available stock. Define lease expiry/reclaim, reconciliation, conflicts, idempotent sync, device identity, encryption and stale-price policy. Get owner approval before coding offline mode.
4. If approved, implement narrowly scoped offline queue with locally durable encrypted records, preallocated stock, explicit offline status and no fake online payment verification. Sync with idempotent event IDs and server validation; conflicts require review, never silently discard transactions. Cash-only offline unless provider explicitly supports secure offline payment. Provide staff recovery and manual discrepancy protocol.
5. Test disconnect/reconnect, duplicate sync, device loss, expired quota, conflicting branch transfer, stale price, local clock drift, insufficient allocation and restore; ensure no double allocation or hidden payment state. Test reports including unsynced/review sales separately.
Deliver branch migration, transfer services/UI and tests; offline ADR and implementation only if approved. Gate: branch inventory reconciles and permissions pass; offline mode remains disabled unless allocation/sync invariants and recovery tests prove safety.
```

## Phase 23 — V2 regression, rollout and operational acceptance
**BRD:** all impacted BR/NFR IDs. **Depends on:** each approved expansion phase.

```text
Execute Phase 23 after each approved expansion, not only after all V2 work. Review change scope and updated BRD/ADRs. Re-run affected V1 tests plus full critical stock/payment/order regression on MySQL. Verify migration on staging copy with synthetic data, backup/restore, rollback and feature flag behavior. Re-run accessibility, performance, role/object access, dependency/secret checks and privacy review (especially external AI and financing). Verify actual provider sandbox where applicable and retain live-payment gates. Run owner/staff UAT specific to the feature; record actual sign-off. Update user guides, incident runbooks, monitoring, API schema and release notes. Use staged rollout/feature flags and clear rollback triggers; no public deployment or real transactions without explicit approval. Gate: V1 invariants unchanged, all affected critical tests pass, new feature approved and tested, blockers disclosed. Mark each extension independently released, staging-only or blocked.
```

---
# Recovery prompt — use whenever a gate fails

```text
Do not begin the next phase. Read the current phase report, failing test logs and repository diff. Reproduce the failure with exact commands and identify root cause; distinguish code defect from missing environment/credentials/policy. Propose smallest safe fix preserving BRD invariants and prior phases. Add a regression test that fails before the fix and passes after, run affected and critical integration tests, update migration/rollback notes and phase-status evidence. Never delete tests, bypass permissions, disable validation, fake results, alter financial history or hard-code success. If blocked externally, identify exact approval/credential/environment required and keep affected path disabled. Return actual pass/fail/not-run status and stop for review.
```

# Phase-to-requirement traceability overview

| Area | BRD IDs | Main phases |
|---|---|---|
| Business scope / architecture | BR-01–30, NFR-04–06 | 00–03 |
| Identity, roles, locale | BR-02, BR-04–05 | 02, 04, 07, 14–16 |
| Catalog / variants / compatibility | BR-03, BR-06–07, BR-12–13 | 05–07 |
| Shared stock / procurement | BR-08–11 | 06, 08, 11–13, 16 |
| Online orders / fulfillment / communication | BR-12–16 | 07–09, 12, 15–16 |
| Physical POS / receipt / warranty / returns | BR-17–21 | 11–13, 16 |
| Payment / reconciliation | BR-22–26 | 08–12, 13–14, 16–17, 21 |
| Administration / reporting | BR-27–28 | 05–06, 11–14, 16 |
| AI / repair and advanced features | BR-29–30 | 18–23 |
| Design, accessibility, performance | NFR-01–03 | 02, 07, 11, 15–17, 23 |
| Architecture, security and operations | NFR-04–06 | 01, 03–17, 23 |

**Final instruction:** A phase gate is not a claim of completion. The coding agent must provide evidence from the actual repository and environment. Owner approval, live payment access and production readiness cannot be replaced by mock data, screenshots or generated documentation.
