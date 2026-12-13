# Phase 00 gate report — Business analysis and scope freeze

**Date:** 13 December 2026
**BRD IDs:** BR-01–30, NFR-01–06 (all 36)
**Gate result:** **PASS (documentation gate)**, with production launch deferred until business sign-off. No requirement or decision is approved. Live operation is blocked on the 7 Blocked decisions and on owner approval of the 40 Proposed ones.

## 1 Objective

Turn the draft BRD into testable requirements, workflows, a role/permission model, a decision register, a prioritized backlog and a traceability map, without writing application code. Freeze V1 scope on proposed development defaults and record everything that still needs owner, accountant or provider approval.

## 2 Assumptions and plan

**Assumptions**

- The BRD v1.0 dated 13 December 2026 (draft for approval) is the requirements baseline. The prompt pack is implementation guidance.
- V1 serves one internet-connected store (BRD operating assumption). Development defaults in the decision register are provisional.
- The existing development build in this folder is out of scope for Phase 00 changes. It was inspected only to record its state; no code, data or configuration was modified.

**Plan executed**

1. Extracted the BRD text and inspected the repository.
2. Wrote the requirements analysis with V1 scope, exclusions, catalog and stock tracking modes.
3. Wrote stakeholder map, RACI, permission matrix and exception approvals.
4. Wrote workflow narratives and worked stock examples.
5. Wrote the decision register.
6. Wrote the backlog (epics, stories, dependencies, risks, launch gates, metrics, UAT) and traceability.
7. Checked coverage and cross-references with a script and wrote this report.

## 3 Artifacts

All new. No existing file was changed.

| File | Content |
| --- | --- |
| [docs/business/requirements.md](../business/requirements.md) | V1 scope and exclusions; supported catalog; serialized vs quantity tracking and custody states; 36 requirement blocks (actor, trigger, preconditions, behavior, failure cases, release, priority, acceptance tests, decisions, status); 15 flagged contradictions/ambiguities (Q-01–Q-15) |
| [docs/business/workflows.md](../business/workflows.md) | Goods receipt, online checkout, KHQR verification, COD, store pickup, cash POS, POS KHQR, cancellation/return/refund, daily reconciliation, daily reporting, reservation expiry/late payment; worked examples for 10 on-hand/3 reserved, last-unit race and multi-item rollback |
| [docs/business/role-matrix.md](../business/role-matrix.md) | Stakeholder map; RACI for 27 activities; permission matrix with proposed permission keys for 5 roles; separation-of-duties rules; exception approvers; object-level rules |
| [docs/business/decision-register.md](../business/decision-register.md) | 47 decisions with default, approver, status, needed-by phase and empty approval fields |
| [docs/business/backlog.md](../business/backlog.md) | 15 epics, 69 user stories with Given/When/Then; dependencies; 15 risks; launch gates; success metrics; UAT actors and 12 scenarios; V2 scope |
| [docs/business/traceability.md](../business/traceability.md) | ID → phases, stories, acceptance tests, test levels, decisions, development-build claim; phase → ID view; coverage summary |
| [docs/phase-status/checks/check_phase00.py](checks/check_phase00.py) | Coverage and cross-reference check for the files above (documentation tooling, not application code) |
| docs/phase-status/phase-00.md | This report |

## 4 Commands and actual results

| Command | Purpose | Exit status | Result |
| --- | --- | --- | --- |
| `python -I <scratchpad>\docx2txt.py SMCS_Business_Requirements.docx` | Extract BRD text (temporary script, not kept) | 0 | 117 lines extracted; all 36 IDs present |
| `python -I docs\phase-status\checks\check_phase00.py docs\business` (first run) | Coverage and cross-reference check | 1 | 2 failures: stated acceptance-test total was 122 (actual 129); role-matrix check expected the label "Refunds" but the doc uses "Refunds and returns" |
| Fix: corrected total to 129 in traceability.md; check accepts "Refunds and returns" label | — | — | — |
| `python -I docs\phase-status\checks\check_phase00.py docs\business` (second run) | Same | 0 | 21 checks PASS: 36/36 requirement blocks with all fields; 129 unique acceptance tests; 36/36 traceability rows with matching test ranges and stories; 69 stories; 47 decisions (40 Proposed, 7 Blocked, 0 Approved) matching header counts; all D-nn and Q-nn references resolve; all required workflows and permission areas present |

To reproduce from the project root:

```powershell
python -I docs\phase-status\checks\check_phase00.py docs\business
```

No application build, lint or test commands were run: Phase 00 produces no code, and the existing build's tests were not re-run (see finding F-05).

## 5 Acceptance checklist

| # | Gate criterion | Result | Evidence |
| --- | --- | --- | --- |
| 1 | requirements.md covers every BR/NFR with actor, trigger, preconditions, behavior, failure cases, release, priority, acceptance test and status | PASS | Check script: 36 blocks, 9 fields each |
| 2 | Contradictions flagged instead of silently changed | PASS | requirements.md §3, Q-01–Q-15, each linked to a decision or Phase 01 |
| 3 | Stakeholders, RACI and permission matrix for the listed capability areas; exception approvers | PASS | role-matrix.md §1–§5 |
| 4 | V1 boundary, explicit exclusions, catalog and serialized vs quantity stock documented | PASS | requirements.md §1 |
| 5 | Workflow narratives for the 10 listed flows with happy/alternate paths; 10/3 and last-unit examples | PASS | workflows.md §1–§12 |
| 6 | Decision register with owner/provider/accountant approval fields; defaults proposed and marked pending | PASS | decision-register.md; 0 Approved |
| 7 | Backlog with epics, stories, Given/When/Then; dependencies, risks, launch gates, V2 scope, success metrics, UAT actors | PASS | backlog.md §1–§8 |
| 8 | All 36 IDs mapped to a phase and a test | PASS | traceability.md §1, §3; check script |
| 9 | Decisions marked approved/proposed/blocked | PASS | 40 Proposed, 7 Blocked, 0 Approved |
| 10 | No unresolved policy silently assumed for live operation | PASS | Every default is Proposed or Blocked; decision register states nothing may go live until approved |
| 11 | Owner sign-off of requirements and decisions | NOT RUN | Requires the owner. Not claimed. |

## 6 Screenshots and API examples

Not applicable to Phase 00.

## Existing repository findings

The folder already contained a development build before Phase 00 started. These findings come from reading files only. Nothing was run, changed or deleted.

| ID | Finding | Impact | Follow-up |
| --- | --- | --- | --- |
| F-01 | The folder is not a Git repository. | The prompt pack's phase-branch review flow cannot be followed; changes cannot be diffed or rolled back. | D-47: initialize Git and commit the current state as a baseline before Phase 01. |
| F-02 | A development build exists: Django project `smcs` with two apps, `commerce` (catalog, inventory, devices, orders, payments, returns, refunds, warranty, audit, purchasing, counts) and `operations` (cash shifts, notifications, courier remittance, reports); one Vite React app (`smcs-storefront`) serving storefront, `/pos` and `/admin`. About 6,700 lines across the main backend and frontend source files. | It predates the phase sequence; no phase-status evidence exists for it. | D-46: carry it into Phase 01 as a gap analysis; decide restructure vs re-scaffold in Phase 03. |
| F-03 | The stack diverges from NFR-04. Frontend dependencies are only `react`, `react-dom`, `react-router-dom` and `lucide-react`: no Tailwind, shadcn/ui, Motion, TanStack Query, Zustand, React Hook Form/Zod, i18next, ESLint/Prettier, Vitest or Playwright, and no shared workspace packages. Backend uses Django 5.2.20, DRF 3.17.2, drf-spectacular 0.29.0, mysqlclient, Pillow, with Django's test runner rather than pytest. Backend is not organized as `backend/apps/<domain>`. | Later phases assume this stack and layout. | Phase 01 ADRs and Phase 03 decide how to converge. |
| F-04 | CI (`.github/workflows/ci.yml`) builds the frontend (type check + Vite build) and, on MySQL 8.4, runs Django checks, the migration drift check, migrations and tests. No lint, frontend tests, secret scan or dependency scan. | Partial against Phase 03 requirements. | Phase 03. |
| F-05 | `docs/verification.md` claims coverage of BR-01–28 and parts of NFR-01–06, including 13 backend tests passing on MySQL 8.0.42 and browser smoke checks. | These are earlier claims, not gate evidence. Phase 00 did not re-run them. | Re-verify claims at the relevant phase gates; traceability.md labels them "Claimed". |
| F-06 | SQLite is the default database for local startup; MySQL is opt-in through `DB_ENGINE=mysql`. | The pack requires MySQL for integration and concurrency tests. | Phase 03. |
| F-07 | README publishes one shared password for all seeded demo accounts. | Acceptable only for synthetic local data. | Phase 04 must confirm seeding is refused outside development and no default production password exists. |
| F-08 | README states the demo product images were AI-generated. | Not suitable as production product imagery, especially for used devices. | D-03; Phase 02 asset register. |
| F-09 | `.runtime/` contains a local MySQL data directory (including the server's generated key files), package caches and QA scripts; `backend/db.sqlite3` exists. Both are excluded by `.gitignore`. | Must never be committed. | Verify ignore rules when Git is initialized (D-47). |
| F-10 | `.github/modernize/.runtime/agent-hooks/` contains scripts from another tool, including telemetry senders, unrelated to SMCS. | Unknown purpose in this project. Not inspected further or modified. | Owner to confirm whether they belong in the repository. |

## 7 Unresolved issues and risks

- **No approvals.** All 47 decisions await sign-off. The seven Blocked decisions need outside input: tax (D-15) and receipt/invoice format (D-16) from an accountant; merchant credentials (D-35), fees and settlement (D-36) and refund capability (D-37) from the payment provider; retention and privacy (D-39) from legal and accounting review; V2 scope (D-44) from the owner.
- **Decisions needed before Phase 01:** D-05 (locations/registers), D-25 (custody transfer point for deliveries), D-46 (existing build), D-47 (version control). Phase 01 can proceed on the proposed defaults, stated as assumptions.
- **Business-fit risk:** Q-11 / D-14. The BRD requires single-currency cash tender, while mixed USD/KHR tender and change is common in Cambodian retail. This needs an owner decision before POS design (Phase 02/11).
- **Risk register:** 15 risks in [backlog.md §4](../business/backlog.md#4-risk-register). Highest: R-02 (paid without payment), R-03 (provider access), R-04 (tax compliance), R-13 (restore untested).
- **Security:** no security-relevant change in this phase. F-07, F-09 and F-10 are recorded for follow-up.
- **Migration and rollback:** not applicable. Rollback is deleting `docs/business/` and `docs/phase-status/`.

## 8 Next step and commit message

Review this report and the six business documents. Ideally the owner marks decisions Approved or adjusts them. At minimum, confirm D-46 and D-47 before Phase 01.

The folder is not a Git repository (F-01). Once it is initialized, the recommended commit for this phase is:

```
docs(phase-00): business analysis and V1 scope freeze

Add requirements analysis for BR-01–30 and NFR-01–06, workflow
narratives, role/permission matrix, decision register (47 decisions,
none approved), backlog with Given/When/Then stories, traceability
map and the Phase 00 gate report with a coverage check script.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
```
