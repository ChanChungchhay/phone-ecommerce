# SMCS requirement traceability

**Phase:** 00 — Business analysis
**Status:** Planned mapping. No acceptance test listed here has been run as a phase-gate test yet.

Every BRD ID maps to phases (from the prompt pack), backlog stories, acceptance tests (defined in [requirements.md](requirements.md)), test levels and open decisions. Phase 16 extends this file into the QA traceability matrix with actual test file names and outcomes.

**Phase columns.** *Design*: analysis and design phases. *Build*: phases that implement the behavior. *Verify*: cross-cutting integration, QA and release phases. *V2*: expansion phases that change the behavior (each followed by Phase 23).

**Test levels.** U unit · I integration (API + MySQL) · C concurrency (independent MySQL connections) · E end-to-end (browser) · S security · A accessibility · P performance · M manual/UAT.

**Development build claim.** What [docs/verification.md](../verification.md) says the existing development build covers. These are claims by an earlier build, not phase-gate evidence. "Claimed" does not mean "verified".

## 1 Requirement-to-phase-and-test matrix

| ID | Title | Rel. | Pri. | Design | Build | Verify | V2 | Stories | Acceptance tests | Levels | Decisions / flags | Dev build claim |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| BR-01 | Unified channels | V1 | Must | 00, 01 | 06, 11, 12 | 15, 16, 17 | 22 | US-11-01 | AT-BR01-1…3 | I, E, M | D-05; Q-13 | Claimed |
| BR-02 | Roles | V1 | Must | 00, 01 | 04, 11, 14 | 15, 16, 17 | — | US-04-02, US-04-03, US-04-04, US-13-03 | AT-BR02-1…4 | U, I, S | D-06, D-07; Q-12 | Claimed |
| BR-03 | Product scope | V1 | Must | 00, 01, 02 | 05 | 15, 16, 17 | 19 | US-05-01 | AT-BR03-1…2 | I, E | D-31, D-44 | Claimed |
| BR-04 | Currency and localization | V1 | Must | 00, 01, 02 | 04, 07, 14 | 15, 16, 17 | — | US-07-05, US-13-02, US-02-01 | AT-BR04-1…3 | U, I, E | D-10–D-13; Q-10 | Claimed |
| BR-05 | Customer data | V1 | Must | 00, 01, 02 | 04 | 15, 16, 17 | — | US-04-01, US-04-04, US-05-02 | AT-BR05-1…4 | I, S, E | D-09, D-20, D-39; Q-15 | Claimed |
| BR-06 | Catalog | V1 | Must | 00, 01 | 05 | 15, 16, 17 | — | US-05-01, US-05-02, US-05-03 | AT-BR06-1…4 | U, I | D-03, D-29 | Claimed |
| BR-07 | Device identity | V1 | Must | 00, 01 | 05, 06 | 15, 16, 17 | 20 | US-05-04, US-06-01 | AT-BR07-1…4 | U, I | D-31, D-39 | Claimed |
| BR-08 | Inventory | V1 | Must | 00, 01 | 06, 08, 12 | 15, 16, 17 | 22 | US-06-03, US-06-04, US-11-03 | AT-BR08-1…5 | U, I, C | D-05, D-25 | Claimed |
| BR-09 | Reservation and allocation | V1 | Must | 00, 01 | 06, 08, 12 | 15, 16, 17 | 22 | US-06-03, US-08-01, US-08-03, US-09-03 | AT-BR09-1…5 | I, C | D-21, D-22, D-24, D-33; Q-08 | Claimed |
| BR-10 | Stock movements | V1 | Must | 00, 01 | 06 | 15, 16, 17 | 22 | US-06-02, US-06-05, US-06-06, US-12-03 | AT-BR10-1…4 | U, I | D-06 | Claimed |
| BR-11 | Purchasing | V1 | Must | 00, 01 | 06, 14 | 15, 16, 17 | 22 | US-06-01, US-06-02, US-06-05 | AT-BR11-1…5 | I, C | D-06, D-18 | Claimed |
| BR-12 | Storefront | V1 | Must | 00, 01, 02 | 05, 07 | 15, 16, 17 | — | US-07-01, US-07-02, US-07-04, US-07-06, US-02-03 | AT-BR12-1…4 | I, E, A, P | D-01, D-03, D-30, D-32; Q-05 | Claimed |
| BR-13 | Shopping tools | V1 (finder V2) | Must | 00, 01, 02 | 05, 07, 08 | 15, 16, 17 | 18 | US-07-03, US-08-01, US-08-02, US-05-03 | AT-BR13-1…4 | I, E | D-20, D-30; Q-04, Q-15 | Claimed |
| BR-14 | Checkout and fulfillment | V1 | Must | 00, 01, 02 | 08, 12 | 15, 16, 17 | — | US-08-04, US-11-01, US-11-03, US-11-04 | AT-BR14-1…3 | I, E, M | D-22–D-25; Q-03 | Claimed |
| BR-15 | Order lifecycle | V1 | Must | 00, 01, 02 | 08, 12, 13 | 15, 16, 17 | — | US-08-04, US-08-05, US-08-06, US-13-06 | AT-BR15-1…3 | U, I | D-15, D-16, D-26; Q-01, Q-06 | Claimed |
| BR-16 | Communications | V1 | Must / Should | 00, 01, 02 | 12 | 15, 16, 17 | 20 | US-11-05 | AT-BR16-1…4 | I, M | D-04, D-40 | Partly claimed (staff email/Telegram and policy copy pending) |
| BR-17 | POS | V1 | Must | 00, 01, 02 | 06, 11 | 15, 16, 17 | 22 | US-10-01, US-10-03, US-10-06, US-06-03 | AT-BR17-1…4 | I, C, E | D-05, D-07 | Claimed |
| BR-18 | Cash handling | V1 (split V2) | Must | 00, 01, 02 | 09, 11 | 15, 16, 17 | 21 | US-10-01, US-10-02, US-10-04 | AT-BR18-1…4 | U, I, M | D-08, D-13, D-14; Q-11 | Claimed |
| BR-19 | Receipt and pickup | V1 | Must | 00, 01, 02 | 09, 11, 12 | 15, 16, 17 | — | US-10-05, US-11-01 | AT-BR19-1…3 | I, E | D-16, D-22; Q-06 | Claimed |
| BR-20 | Cancel, return and refund | V1 | Must | 00, 01 | 09, 13 | 15, 16, 17 | — | US-08-06, US-11-04, US-12-01, US-12-02, US-12-03 | AT-BR20-1…5 | U, I, C | D-26–D-28; Q-03 | Claimed |
| BR-21 | Warranty | V1 (claims V2) | Must | 00, 01 | 13 | 15, 16, 17 | 19 | US-12-04 | AT-BR21-1…3 | I | D-29; Q-09 | Claimed |
| BR-22 | Payment methods | V1 (split/card/installment V2) | Must | 00, 01 | 08, 09, 10, 11 | 15, 16, 17 | 21 | US-09-05, US-09-06 | AT-BR22-1…2 | I, S | D-34, D-38 | Partly claimed (mock only) |
| BR-23 | Payment workflow | V1 | Must | 00, 01 | 08, 09, 10, 11 | 15, 16, 17 | 21 | US-09-01, US-09-02, US-09-06 | AT-BR23-1…5 | U, I, S | D-21, D-34, D-35; Q-08 | Partly claimed (mock only) |
| BR-24 | Payment state | V1 | Must | 00, 01 | 08, 09, 10, 11, 13 | 15, 16, 17 | 21 | US-09-02, US-09-03, US-09-04 | AT-BR24-1…4 | U, I | D-33; Q-02 | Partly claimed (mock only) |
| BR-25 | Settlement and reconciliation | V1 | Must | 00, 01 | 09, 10, 11, 12, 14 | 15, 16, 17 | 21 | US-11-02, US-13-04 | AT-BR25-1…4 | I, M | D-24, D-36 | Partly claimed (provider settlement pending) |
| BR-26 | Refund and safeguards | V1 | Must | 00, 01 | 09, 10, 11, 13 | 15, 16, 17 | 21 | US-09-05, US-12-02 | AT-BR26-1…4 | U, I, S | D-28, D-37 | Partly claimed (mock only) |
| BR-27 | Admin operations | V1 | Must | 00, 01, 02 | 05, 14 | 15, 16, 17 | 20 | US-13-05, US-13-06, US-02-03 | AT-BR27-1…3 | I, E, S | D-04, D-06 | Claimed |
| BR-28 | Reports | V1 | Must | 00, 01 | 14 | 15, 16, 17 | 22 | US-13-01, US-13-02, US-13-03 | AT-BR28-1…5 | U, I, M | D-11, D-17–D-19; Q-07, Q-13 | Claimed |
| BR-29 | V2 AI and repair | V2 | Could | 00, 01 | — | 23 | 18, 19 | US-15-01, US-15-02 | AT-BR29-1…4 | U, I, S | D-44 | Not claimed |
| BR-30 | V2 loyalty and services | V2 | Could | 00, 01 | — | 23 | 20, 21 | US-15-02 | AT-BR30-1…2 | U, I, S | D-44 | Not claimed |
| NFR-01 | Design | V1 | Must | 00, 02 | 07, 11 | 15, 16 | 18 | US-02-01, US-02-03 | AT-NFR01-1…2 | E, M | D-01, D-03 | Partly claimed |
| NFR-02 | Motion and accessibility | V1 | Must | 00, 02 | 07, 11 | 15, 16 | 18 | US-02-02, US-14-01 | AT-NFR02-1…3 | A, E, M | D-03 | Partly claimed (formal review pending) |
| NFR-03 | Performance | V1 | Should | 00, 02 | 07 | 15, 16, 17 | 18 | US-14-02 | AT-NFR03-1…2 | P, I | D-41; Q-14 | Not claimed (Lighthouse pending) |
| NFR-04 | Architecture | V1 | Must | 00, 01, 03 | 06 | 15, 16, 17 | 22 | US-01-02, US-03-01, US-03-02 | AT-NFR04-1…3 | M, U | D-46, D-47 | Partly claimed (stack differs, see phase-00 findings) |
| NFR-05 | Security | V1 | Must | 00, 01, 03 | 04, 06, 09, 10 | 16, 17 | 18, 19, 21 | US-03-03, US-14-03, US-14-04 | AT-NFR05-1…3 | S, M | D-39, D-42 | Partly claimed |
| NFR-06 | Operations | V1 | Must | 00, 01, 03 | 10, 11 | 16, 17 | 22 | US-10-06, US-14-04, US-14-05 | AT-NFR06-1…3 | I, M | D-02, D-42, D-45 | Partly claimed (deployment rehearsal pending) |

Phase 00 maps every ID. Phase 23 re-verifies every ID affected by a V2 expansion.

## 2 Phase-to-requirement view

| Phase | Name | BRD IDs (from the prompt pack) |
| --- | --- | --- |
| 00 | Business analysis and scope freeze | BR-01–30, NFR-01–06 |
| 01 | Architecture, domain model, ERD and API contract | BR-01–30, NFR-04–06 |
| 02 | Brand, UX research, wireframes and motion | BR-03–05, BR-12–19, BR-27, NFR-01–03 |
| 03 | Repository, environment and CI | NFR-04–06 |
| 04 | Authentication, RBAC and account security | BR-02, BR-04, BR-05, NFR-05 |
| 05 | Catalog, variants and media | BR-03, BR-06, BR-07, BR-12, BR-13, BR-27 |
| 06 | Purchasing, serialized inventory and transaction engine | BR-01, BR-07–11, BR-17, NFR-04, NFR-05 |
| 07 | Storefront discovery | BR-04, BR-12, BR-13, NFR-01–03 |
| 08 | Cart, pricing, checkout and online orders | BR-08, BR-09, BR-13–15, BR-22–24 |
| 09 | Payment core, mock gateway, reconciliation foundation | BR-18–26, NFR-05 |
| 10 | KHQR sandbox and provider approval gate | BR-22–26, NFR-05, NFR-06 |
| 11 | POS, cash register and shared checkout | BR-01, BR-02, BR-17–19, BR-22–26, NFR-01, NFR-02 |
| 12 | Fulfillment, COD, pickup and notifications | BR-09, BR-14–16, BR-19, BR-25 |
| 13 | Returns, refunds and warranty | BR-15, BR-20, BR-21, BR-24–26 |
| 14 | Admin dashboard, reports and settings | BR-02, BR-04, BR-11, BR-25, BR-27, BR-28 |
| 15 | Integration, visual polish and accessibility | BR-01–28, NFR-01–04 |
| 16 | Security hardening, QA and UAT | BR-01–28, NFR-01–06 |
| 17 | Staging, deployment and launch (V1 gate) | BR-01–28, NFR-03–06 |
| 18 | Smart finder and AI recommendation (V2) | BR-13, BR-29, NFR-01–05 |
| 19 | Repair, AI diagnostics, warranty claims (V2) | BR-21, BR-29, NFR-05 |
| 20 | Trade-in, reviews, loyalty, promotions, alerts, chat (V2) | BR-07, BR-16, BR-27, BR-30 |
| 21 | Advanced payments (V2) | BR-22–26, BR-30, NFR-05 |
| 22 | Multi-branch and optional offline POS (V2) | BR-01, BR-08–11, BR-17, BR-28, NFR-04–06 |
| 23 | V2 regression and rollout | All impacted IDs |

## 3 Coverage summary

| Check | Result |
| --- | --- |
| BRD IDs in this matrix | 36 of 36 (BR-01–30, NFR-01–06) |
| IDs with at least one phase | 36 of 36 |
| IDs with at least one acceptance test | 36 of 36 (129 acceptance tests in total) |
| IDs with at least one backlog story | 36 of 36 |
| V1 IDs with a V1 build phase | 34 of 34 |
| V2-only IDs (BR-29, BR-30) | Mapped to Phases 18–21 and 23; no V1 build phase by design |

The Phase 00 gate report records how these counts were checked.
