# Phase 02 gate report: brand, UX research, wireframes and motion system

**Date:** 2026-12-13 to 2026-12-14
**Status:** Engineering checks for the design gate pass (§4, §5). Brand, name, logo and palette: **pending owner approval (D-01)**. Owner review of this phase: **NOT RUN** (pending). Khmer copy: draft, **native review NOT RUN**. Manual screen-reader and device accessibility passes: scheduled for later phases.

## 1 Objective and requirement IDs

Produce original design specifications and static screen prototypes for every V1 route, with no business logic: brand concept and tokens for both themes, Khmer and English typography, journeys and information architecture, a page inventory linked to the API contract, high-fidelity prototypes with synthetic data at 320–1440 px, the motion system and the accessibility plan.

Requirements in scope: BR-03 Product scope, BR-04 Currency and localization, BR-05 Customer data, BR-12 Storefront, BR-13 Shopping tools, BR-14 Checkout and fulfillment, BR-15 Order lifecycle, BR-16 Communications, BR-17 POS, BR-18 Cash handling, BR-19 Receipt and pickup, BR-27 Admin operations, NFR-01 Design, NFR-02 Motion and accessibility, NFR-03 Performance.

## 2 Assumptions and scope

- **No user research was possible.** Personas and journeys in [journeys.md](../design/journeys.md) are stated assumptions from the BRD and the Phase 00 analysis, to be validated with store staff and customers (risk R1 in §7).
- **Brand is a concept.** The name stays "SMCS" as a placeholder; the "Signal slab" mark is original work, labelled CONCEPT · NOT APPROVED, and the BRD palette is used with accessibility adjustments (indigo-600 for text and buttons in light theme, indigo-400 in dark theme; BRD indigo-500 is 4.47:1 on white).
- **Khmer strings are draft translations** written for layout testing. Every Khmer string needs native review before Phase 03 copy freeze.
- **Prototypes are isolated static HTML/CSS/JS**, not React. They call no API and store only display preferences. Phase 03 rebuilds them with the same tokens. Prices, brands, people and orders are synthetic and labelled as simulated on every page.
- **Not in scope:** application code, backend or frontend changes, real product photography (blocked on D-03), final copy, the 3D viewer (specified, off by default).
- Phase 01 contract defects found while mapping screens were fixed in `openapi.yaml` (see §7) because screens cannot link primary actions to an invalid contract. This is the only change outside `docs/design/`.

Plan as executed: (1) brand, tokens, typography, contrast; (2) journeys, risks, information architecture; (3) page inventory with operations, states, exits and component hierarchy, plus contract fixes; (4) motion and accessibility specifications and asset register; (5) static prototypes; (6) automated checks, screenshots and accessibility audit; (7) this report.

## 3 Artifacts

| Path | What it is |
| --- | --- |
| [docs/design/design-system.md](../design/design-system.md) | Brand concept and logo rules, color, typography (Khmer rules), layout and breakpoints, spacing, radii, shadows, icons, 40 components (C01–C40), interaction specs, state patterns, tokens in code |
| [docs/design/tokens/tokens.json](../design/tokens/tokens.json) | Source of truth for tokens: primitives, light and dark semantics, type scale with English and Khmer sizes and line heights, space, radius, size, shadow, motion, breakpoints, z-index, contrast pairs |
| [docs/design/tokens/build_tokens.py](../design/tokens/build_tokens.py) | Generates `prototypes/assets/tokens.css` and `tokens/contrast.md`; `--check` fails on stale output or a failing contrast pair |
| [docs/design/tokens/contrast.md](../design/tokens/contrast.md) | Generated WCAG contrast report: 27 pairs, all pass |
| [docs/design/brand/](../design/brand/) | `mark.svg`, `logo-concept.svg` (concept, not approved) |
| [docs/design/journeys.md](../design/journeys.md) | Assumed personas, 14 journeys (customer, staff, admin), 16 UX risks, information architecture for storefront, POS and admin |
| [docs/design/screen-map.md](../design/screen-map.md) | Page inventory: 82 screens (SF 28, ST 3, POS 12, AD 39) with route, access permission, navigation, loaded and triggered `operationId`s, states, exits, prototype link; navigation model; requirement coverage; contract changes and gaps; component hierarchy per screen |
| [docs/design/motion-spec.md](../design/motion-spec.md) | Motion principles and tokens, hero reveal, parallax, image transitions, fly-to-cart, skeletons, success feedback, 3D policy with static fallback, POS and admin minimal-motion policy, reduced motion, performance budget |
| [docs/design/accessibility.md](../design/accessibility.md) | WCAG 2.2 AA requirements, component patterns, Khmer and screen-reader notes, forced colors, test plan, acceptance mapping, §8 prototype review results |
| [docs/design/asset-register.md](../design/asset-register.md) | Asset rules and statuses, register A-01–A-16, licensing checklist, art direction, image formats and budgets, alt-text rules |
| [docs/design/prototypes/](../design/prototypes/README.md) | 10 static pages: home, shop, product, cart and checkout, KHQR payment and order status, POS sell, admin dashboard and orders, states gallery, screen inventory viewer, index; shared `assets/` |
| [docs/design/tools/capture.py](../design/tools/capture.py), [a11y_audit.py](../design/tools/a11y_audit.py) | Screenshot capture and accessibility audit (Playwright, axe-core) |
| [docs/design/tools/a11y-report.md](../design/tools/a11y-report.md) | Generated audit report |
| [docs/design/screenshots/](../design/screenshots/README.md) | Generated screenshots with index |
| [docs/phase-status/checks/check_phase02.py](checks/check_phase02.py) | Phase 02 consistency checks D01–D18 |

Changed outside `docs/design/`:

| Path | Change |
| --- | --- |
| `docs/api/openapi.yaml` | Fixed strict-schema composition (10 schemas split into `*Fields` plus strict wrappers), added 9 read operations and 4 page schemas, completed the `priceChanged` example. 181 → 190 operations. Backup of the Phase 01 version: `.runtime/p02/openapi.before-phase02.yaml` (gitignored) |
| `docs/phase-status/checks/check_phase01.py` | Added C22 (no `allOf` over a closed schema) and C23 (every example validates) |
| `docs/phase-status/phase-01.md` | Added a note that Phase 02 changed the contract and checker counts |
| `.claude/launch.json` | Added the `design-prototypes` static server entry (127.0.0.1:8766) |

Phase 02 did not edit files under `backend/`, `frontend/` or `.github/`. Files there did change during the phase from other work; see §7 "Changes outside this phase".

## 4 Commands and exit status

Final runs on 2026-12-14, all from the repository root (`.runtime/tools-venv` is the gitignored tools environment; temp files on D:):

| # | Command | Exit | Result |
| --- | --- | --- | --- |
| 1 | `python -I docs/design/tokens/build_tokens.py --check` | 0 | Tokens current; 27/27 contrast pairs pass |
| 2 | `.runtime/tools-venv/Scripts/python -I docs/design/tools/a11y_audit.py` | 0 | 9/9 checks pass; axe 0 violations in 188 scans. Report: [a11y-report.md](../design/tools/a11y-report.md) |
| 3 | `.runtime/tools-venv/Scripts/python -I docs/design/tools/capture.py` | 0 | 148 screenshots (7.9 MB) and index |
| 4 | `.runtime/tools-venv/Scripts/python -I docs/phase-status/checks/check_phase02.py` | 0 | 18 passed, 0 failed: 82 screens, all 190 operations used and present, every screen reachable with no dead ends, 476 strings in both languages, accessibility results recorded, 148 screenshots indexed |
| 5 | `.runtime/tools-venv/Scripts/python -I docs/phase-status/checks/check_phase01.py` | 0 | 24 passed, 0 failed |
| 6 | `python -I docs/phase-status/checks/check_phase00.py docs/business` | 0 | All checks pass |

Earlier failed runs, kept for the record:

| Command | Exit | Cause and fix |
| --- | --- | --- |
| `capture.py` (4 runs) | 1 | Headless Edge would not start; Chrome failed with `ERR_INSUFFICIENT_RESOURCES` and `Unable to capture screenshot`. The machine was at its memory limit with the page file on a full C: drive. Fixed by freeing C: (owner), recycling the browser every 20 page loads and growing the viewport for full-page shots |
| `a11y_audit.py` (3 runs) | 1 | One hang and one driver crash (memory, as above); one script error in the reduced-motion check. Fixed; the audit now also keeps partial results if a later check fails |
| `a11y_audit.py` (4th run) | 1 | 4 checks failed. 2 were real page problems and 2 were test errors; see [accessibility.md §8.2–8.3](../design/accessibility.md#8-phase-02-prototype-review). Fixed and rerun as row 2 above |

## 5 Acceptance checklist

| Gate item | Status | Evidence |
| --- | --- | --- |
| All V1 routes and states covered | PASS | screen-map.md, 82 screens; check_phase02 D03–D11 |
| Mobile workflows covered | PASS | Filter sheet, sticky cart/checkout/add bars, bottom navigation, table-to-cards, POS at tablet width; screenshots at 320 and 390 px |
| Brand marked pending approval | PASS (approval itself pending, D-01) | D02 |
| Motion reviewed | PASS | motion-spec.md; D16; reduced-motion check in the audit |
| Accessibility reviewed (automated and scripted) | PASS | [accessibility.md §8](../design/accessibility.md#8-phase-02-prototype-review); 9 issues found and fixed |
| Accessibility reviewed (screen reader, zoom, real devices) | NOT RUN | Scheduled for Phases 07–15 (accessibility.md §6) |
| No dead-end navigation | PASS | D05–D07, D13 |
| Screenshots at 320–1440, both languages and themes | PASS | 148 images; D18 |
| Owner review of the phase | NOT RUN | Pending |
| Native Khmer review | NOT RUN | Pending before Phase 03 copy freeze |

## 6 Screenshots

Index: [docs/design/screenshots/README.md](../design/screenshots/README.md). 148 images:

- Viewport matrix: 8 screens (home, shop, product, cart, checkout, KHQR payment, POS sell, admin) × English light and Khmer dark × 320, 390, 768, 1024 and 1440 px.
- Full-page shots of the same 8 screens at 390 and 1440 px (English, light).
- 52 state, dialog and interaction shots: loading, empty, error, offline, out of stock, price changed, submitting; payment verifying, paid, expired, failed and under review; filter sheet; POS reserved unit, cash, short cash, discount and receipt; admin order drawer, cancel, export, navigation, table at 768 px and cards at 390 px; states gallery and confirm dialog; focus ring, skip link, reduced motion; prototype controls; screen inventory viewer; prototype index.

All content is simulated; every prototype page carries the "simulated content" banner.

## 7 Unresolved issues, risks and notes

### Open items for the owner

| ID | Item | Needed by |
| --- | --- | --- |
| D-01 | Approve or replace the brand: name, "Signal slab" mark, palette adjustments (indigo-600/400), type pairing (Plus Jakarta Sans, Inter, Kantumruy Pro) | Before Phase 03 builds the shell |
| D-03 | Licensed product photography or owner-shot images; until then labelled placeholders only ([asset-register.md](../design/asset-register.md) A-08, A-09; placeholders are A-07) | Phase 07 |
| — | Native Khmer review of all prototype strings and of the Khmer type scale | Phase 03 copy freeze |
| — | Phase 01 review: "Request changes" was selected at the Phase 01 gate without details. Phase 02 proceeded on request; which Phase 01 changes are wanted is still unknown | Now |
| D-46, D-47 | Repository and hosting decisions from Phase 00/01 (no Git repository yet, so this report cannot list a diff) | Phase 03 |

### Changes outside this phase

A file-time scan (files newer than the Phase 01 contract backup taken when Phase 02 started, 2026-12-13 04:14) found 49 files changed under application folders between 2026-12-13 15:04 and 2026-12-14 00:01:

| Folder | Files |
| --- | --- |
| `backend/commerce` | 11 |
| `backend/operations` (includes migration `0003_notification_claimed_state.py`) | 8 |
| `backend/media` | 3 |
| `backend/smcs/settings.py`, `backend/requirements.txt`, `backend/db.sqlite3` | 3 |
| `frontend/src` | 16 |
| `frontend/dist` | 5 |
| `.github/workflows/ci.yml` | 1 |
| `.github/modernize/.runtime/agent-hooks` (editor tool runtime files) | 2 |

They match the Phase 16 security and QA work and the Phase 17 staging work recorded in [phase-16.md](phase-16.md) and [phase-17.md](phase-17.md) (written 2026-12-13 23:04–23:05, together with `docs/verification.md`, `docs/staging.md`, `docs/uat.md`, `deploy/`, `compose.staging.yaml` and `README.md`). That work was done outside this session. Phase 02 did not make these changes and left them untouched; they are not part of this gate. They do not overlap Phase 02: neither touches `docs/design/` or `docs/api/openapi.yaml` (last changed by Phase 02 on 2026-12-13 04:15). Phase 16 fixed the same kind of accessible-name mismatch (bag counter, logo, language switch) in the built frontend that this phase found in the prototype bottom navigation. Commit them separately from Phase 02. Full list: `.runtime/p02/changed.txt` (gitignored).

### Design gaps found while mapping screens

| ID | Gap | Decide in |
| --- | --- | --- |
| GAP-01 | No operation issues the POS discount approval token (`discount_approver.approval_token`). POS-11 shows the flow with a visible "open gap" note | Phase 04 (auth) and Phase 11 (POS) |
| GAP-02 | No `getMyReturn`; return screens use order and return list data | Phase 13 |
| GAP-03 | Staff invitation reuses `confirmPasswordReset`; invitation tokens must be a distinct token type | Phase 04 |

### Risks

| ID | Risk | Mitigation |
| --- | --- | --- |
| R1 | Journeys and personas are assumptions; no user research was done | Validate with 3–5 store staff and customers before Phase 07 ([journeys.md §1](../design/journeys.md#1-personas-assumptions)) |
| R2 | Draft Khmer may read unnaturally or overflow once corrected | Layout already tested with longer Khmer strings at 320 px; native review before copy freeze |
| R3 | Google Fonts are loaded from Google's CDN in prototypes | The product self-hosts the OFL fonts (asset register A-01–A-03); no third-party font requests in production |
| R4 | Prototype JS is not production code and may be copied by mistake | Prototypes live under `docs/design/` and are labelled; Phase 03 builds components from tokens and specs |
| R5 | The contract changed after the Phase 01 gate (190 operations) | Changes are listed in [screen-map.md §8](../design/screen-map.md#8-contract-changes-and-open-gaps-found-while-mapping-screens); `check_phase01.py` C22/C23 guard the defect class; owner should review with Phase 01 |
| R6 | Automated accessibility checks cover only part of WCAG | Manual keyboard and screen-reader passes per [accessibility.md §6](../design/accessibility.md#6-test-plan) in Phases 07–15 |
| R7 | The development machine has 7.3 GB RAM and runs close to its memory commit limit; browser tooling crashed until C: was freed (20 GB free on 2026-12-14) | Phase 02 tooling writes temp files to `D:\Project\phone-ecomerce\.runtime` and recycles the browser every 20 pages. Keep free space on C: for the page file; close unused databases before long browser runs |

### Security notes

No secrets, credentials or real customer data were added. Prototype people, phone numbers and orders are synthetic (`example.invalid` emails). The KHQR panel shows a deliberately random, non-scannable pattern labelled SIMULATED, and the development-only payment simulator is marked as never shown in production; no screen treats a frontend redirect as proof of payment. The export dialog and customer detail screen show the audit notices required by BR-27.

### Migration and rollback

No database or runtime changes. To roll back the contract changes, restore `.runtime/p02/openapi.before-phase02.yaml` over `docs/api/openapi.yaml` and revert C22/C23 in `check_phase01.py` (the restored contract fails C22 and C23 by design). Everything else is new documentation under `docs/design/` and can be removed without side effects. The `design-prototypes` entry in `.claude/launch.json` only serves `docs/design` on 127.0.0.1.

## 8 Recommended commit message

There is no Git repository yet (D-46). When one exists:

```text
docs(design): Phase 02 brand concept, screen map, motion and accessibility specs, static prototypes

- Design tokens (light/dark, Khmer type scale) with generator and WCAG contrast report
- Journeys, UX risks and information architecture for storefront, POS and admin
- Page inventory of 82 V1 screens linked to operationIds, permissions, states,
  exits and component hierarchy
- Motion system, accessibility requirements and asset register
- Static prototypes with synthetic data in English and draft Khmer, both themes,
  screenshots at 320-1440 px, axe and keyboard audit
- Contract fixes found while mapping screens: strict schemas no longer composed
  with allOf, 9 read operations added, examples validated (check_phase01 C22, C23)
- check_phase02.py design consistency checks

Brand pending owner approval (D-01); Khmer copy pending native review.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
```
