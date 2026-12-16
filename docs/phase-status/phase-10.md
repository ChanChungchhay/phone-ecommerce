# Phase 10 — KHQR sandbox integration and provider approval gate

**Date:** 16 December 2026
**Branch:** `phase/08-checkout` (from the Phase 07 commit `0dc0163`). Committed on 2026-12-16 in one commit with Phases 08 and 09 as "Phases 08-10: checkout, verified payments and ABA PayWay KHQR gate", because the three phases change the same files; not merged into `main` yet.
**Result:** Mock and contract gate **PASS**. Sandbox gate **BLOCKED — NOT RUN** (no credentials, D-35). Production gateway disabled.

## 1 Objective

Integrate one approved KHQR gateway, ABA PayWay, against its official documentation only. Keep the sandbox and live gateways off until credentials and approvals exist. Requirements: BR-22 (KHQR online and POS), BR-23 (server-side verification), BR-24 (exceptions and late payments), BR-25 (reconciliation), BR-26 (refunds), NFR-05 (security), NFR-06 (auditability).

## 2 Owner decisions

Asked in the development chat on 16 December 2026; the owner chose the recommended option each time.

| Question | Answer | Effect |
| --- | --- | --- |
| Which provider (D-34)? | "ABA PayWay (Recommended)" | D-34 approved. Bakong not built. |
| Sandbox credentials available? | "Not yet (Recommended)" | Build from the documentation with contract tests. Sandbox tests NOT RUN; D-35 stays Blocked. |
| Refunds through PayWay? | "Keep refunds manual (Recommended)" | No RSA library download. The adapter reports refunds unsupported; the owner records KHQR refunds with evidence. D-37 stays Blocked. |

## 3 Changes

**Assumptions** (each listed with its evidence in [payment-provider.md §4](../integrations/payment-provider.md#4-gaps-and-assumptions-to-confirm-in-the-sandbox)): amounts sent as exact text; unsent optional fields signed as empty text; QR template name comes from ABA; `tran_id` is 20 uppercase letters and digits; callbacks are hints only; the QR closes 2 minutes before the 15-minute hold.

**Backend**
- `backend/commerce/payway.py` (new): `PayWayGateway` for generate-qr, check-transaction-2 and close-transaction; documented hash order; verified TLS without redirects; 10 s timeout; 1 MB reply cap; exact decimals; response validation; refusal vs uncertain error mapping; redacted logs; settings validation with `manage.py check` warnings `smcs.W101`–`W109`; callback reader with optional HMAC header.
- `gateways.py`: `gateway_for("payway")`, `ProviderRejected`, QR lifetime and handoff fields, `closes` capability.
- `services.py`: `KHQR` method mapped to provider `payway`, refused while PayWay is off; provider references; owner capability for KHQR refunds. `access.py`: owner-only `resolve_provider_payments`.
- `payments.py`: provider-neutral attempts, retries (PayWay needs 5 minutes left), capture timing (`_paid_within_hold`), owner-only resolution that closes and re-checks first, manual KHQR refund records, `notify_payway` (record once, then check).
- `payment_jobs.py`: any enabled provider; refusal fails the attempt; create timeout checks the same reference; close at hold end before the final check; QR stored as `PaymentHandoff`; `verify_now`. `reconcile_payments --watch`.
- `models.py` + `migrations/0009_payment_handoff.py`: `PaymentHandoff`.
- `commerce_views.py` / `commerce_urls.py`: `KHQR` online method; `payment_handoff`, `khqr_enabled`, `payment_sandbox`; QR image, check, retry, owner resolve and PayWay callback routes. `capabilities.py`: `khqr_method`, `khqr_sandbox`. `reconciliation_views.py`: `can_resolve`. `timeline.py`, `operations/reports.py`: PayWay events and receipts. `apps.py`: settings check. `smcs/settings.py`: PayWay settings (off, sandbox) and two throttles.
- Tests: `test_payway.py` (new, 25 tests), `test_payway_sandbox.py` (new, 5 opt-in tests), `test_commerce.py` (capabilities fields).

**Frontend:** `api.ts`, `checkout-logic.ts` (+ tests), `checkout.tsx`, `store.tsx`, `payment-state.ts` (+ tests), `payment-status.tsx/.css` (provider QR, ABA Mobile link, other-device help, server countdown, sandbox badge, check button), `customer.tsx` (panel for both KHQR methods, provider polling, owner-only KHQR refunds), `paymentAdmin.tsx` (owner settlement). `payment-state.test.ts` also gained the `reason` field its return fixtures lacked, which had failed the test type check since Phase 09.

**Docs and config:** `docs/integrations/payment-provider.md` (new), `docs/payments.md`, ADR-0005, `docs/api/README.md`, decision register (D-34 approved; notes on D-35 and D-37; summary paragraph corrected to the 13 approvals), `.env.example`, `.env.staging.example`, `compose.staging.yaml` (PayWay pinned off), `check_phase10.py` and this report.

## 4 Commands

Run on Windows with `TMP`/`TEMP` in `.runtime/tmp` and SQLite. Exit status as reported.

| Command | Result |
| --- | --- |
| Baseline `manage.py test --parallel 1` before changes | 0 — 218 tests OK, 11 skipped |
| `manage.py test commerce.test_payway` | 0 — 25 OK |
| `manage.py test --parallel 1` (full) | 0 — 248 tests OK, 16 skipped (11 earlier + 5 sandbox NOT RUN) |
| `ruff check .` (backend) | 0 |
| `manage.py check`; with `SMCS_PAYWAY_ENABLED=1` and nothing else | 0, no issues; warnings W105–W107 name the missing settings |
| `manage.py spectacular --validate --fail-on-warn` | 0 |
| `tsc -p tsconfig.json --noEmit` / test config | 0 / 0 |
| `node run-unit-tests.cjs` | 0 — 55 passed |
| `eslint .` (already installed locally) | 0 — 0 errors, 7 older `exhaustive-deps` warnings, none in Phase 10 code |
| `vitest run` (already installed locally) | 0 — 55 passed |
| `vite build` | 0 |
| `python -m unittest discover -s ../deploy` | 0 — 7 OK |
| `check_phase00.py docs/business` … `check_phase09.py`, before and again after the document edits | 0 — all PASS |
| `check_phase10.py` | 0 — 84 passed, 0 failed, including 6 runtime checks: the deployment boundary in 5 environments, then the contract tests with the 5 sandbox tests skipped |
| `scripts/check_secrets.py` | 0 — 0 problems in 404 tracked files; the same rules over 425 tracked and untracked files also found 0 |

### 4a Browser checks

On a scratch API (port 8010) whose PayWay transport was replaced in-process by an offline stub answering in the documented shapes, and a scratch storefront (port 5180). No request left the machine and no credential existed. The owner's servers on 8000 and 5173 were not touched; both scratch servers were stopped afterwards.

1. Capabilities reported `khqr_method: "KHQR"`, `khqr_sandbox: true`. Checkout offered **KHQR · ABA PayWay sandbox (no real money)**.
2. The order page showed the provider QR (stub image), the sandbox badge, a countdown to the code expiry about 3 minutes before the hold end, **Open ABA Mobile**, other-device instructions and **I have paid, check now**.
3. With the stub at APPROVED, the check button turned the order CONFIRMED/PAID with **Payment verified**.
4. With the stub at DECLINED, a new order showed **Payment not completed** and **Get a new KHQR code**, which issued a new QR.
5. With the stub at PRE-AUTH, the payment went to **Payment under review** and the QR disappeared.
6. The manager saw "Only the owner can settle a KHQR payment by hand, with bank evidence." The owner settled it as unpaid with a test evidence reference. The server log shows close-transaction then check-transaction before the settlement.
7. Each provider call logged only the operation, `tran_id`, HTTP status, provider code, trace ID and environment.

## 5 Acceptance

| Requirement | Status | Evidence |
| --- | --- | --- |
| Provider verified from official documentation; version/date and links recorded | Done | [payment-provider.md §1](../integrations/payment-provider.md#1-sources) (no version published; read 16 Dec 2026) |
| Nothing invented: endpoints, hash, fields, codes, fees, capabilities | Done | §2 and §4 list every source and gap; fees unknown (D-36) |
| Server-only config, documented signing, TLS, timeouts, response validation, redacted logs, error mapping | Done | `payway.py`; contract and log tests |
| Attempt and reference saved before the request; timeout answered by checking the same reference | Done | `test_create_timeout_checks_the_same_reference_and_never_creates_twice` |
| Signatures tested against official examples | Partly | ABA publishes no hash vector; algorithm tested on RFC 4231, field order against the docs, replies against the documented examples |
| Callback authenticated as documented and verified independently | Done | Optional HMAC header (the QR API documents none); every callback triggers check-transaction-2; tests for replay, bad signature, size, unknown reference |
| Amount, currency, merchant, reference and final status matched | Done | `_matches` plus adapter rules; mismatch and discount tests |
| Idempotent repeated events with audit; restricted exposure; no secrets logged | Done | NOTIFIED event once per body; `payment.verify` audit; throttles, 16 KB limit, 404 when off |
| Durable polling with bounded retries, expiry job, late-payment flow, verify before release | Done | Worker tests; close then check at hold end; LATE review; expiry keeps uncertain holds |
| UI: real QR only when available, mobile alternative, server countdown, cancel/retry, review, no early success | Done | Browser checks 1–5; unit tests |
| Sandbox runs with redacted evidence | **BLOCKED** | No credentials (D-35); plan in [§6 of payment-provider.md](../integrations/payment-provider.md#6-sandbox-test-plan-blocked--not-run) |
| Manual fallback and refund need owner approval and independent evidence | Done | Owner-only capability; screenshot rule documented; tests |
| Settlement and reconciliation procedure | Done | [payment-provider.md §8](../integrations/payment-provider.md#8-daily-reconciliation-with-payway), [payments.md](../payments.md) |
| Production disabled by default; production checklist; no environment switch or real transaction | Done | Settings defaults; runtime boundary checks; [§9 checklist](../integrations/payment-provider.md#9-production-checklist-all-required-before-smcs_payway_live_approved1) |

## 6 Sandbox gate

**BLOCKED — NOT RUN.** The owner has no PayWay sandbox account yet. `commerce.test_payway_sandbox` is skipped with "NOT RUN". To unblock: register at <https://sandbox.payway.com.kh/register-sandbox/>, ask ABA for the KHQR QR template name and callback domain whitelisting, put the merchant ID and key only in your own `.env`, then follow the plan in [payment-provider.md §6](../integrations/payment-provider.md#6-sandbox-test-plan-blocked--not-run). Mark the gate PASS only after every scenario there has a real result.

## 7 Examples

Order detail while a PayWay QR is open (shortened):

```json
{"payment_method": "KHQR", "status": "PENDING", "payment_status": "PENDING", "khqr_enabled": true, "payment_sandbox": true,
 "payment_handoff": {"attempt_id": 3, "has_qr_image": true, "deeplink": "abamobilebank://…", "expires_at": "2026-12-16T13:40:00Z", "sandbox": true}}
```

Redacted provider log line:

```text
INFO commerce.payway payway check-transaction tran_id=SMP5YRY2VT3Q3EP8NTB3 http=200 code=00 trace=- env=sandbox
```

## 8 Unresolved

1. Sandbox gate blocked on credentials (D-35); every gap G1–G13 in payment-provider.md §4 must be confirmed there.
2. Fees, settlement timing and account currency unknown (D-36). Fees show as variances until approved.
3. Refund policy and PayWay refund API not decided (D-37). Manual refunds only.
4. A KHR account paying a USD QR may report another currency; SMCS sends it to review (G8). Confirm in the sandbox.
5. POS still uses the simulator for KHQR; switching POS to PayWay belongs to Phase 11.
6. No scheduler is installed for `reconcile_payments --watch` and `expire_smcs_orders`; deployment scheduling belongs to Phase 16.
7. The QR display has not been reviewed against ABA's Figma guideline (G10).
8. Phases 08, 09 and 10 share one commit on `phase/08-checkout`, which is not merged into `main` yet.

## 9 Commit message

Committed together with Phases 08 and 09 under the title above. The Phase 10 part of the message:

```text
Phase 10: ABA PayWay KHQR adapter behind a sandbox gate

- PayWay adapter from the official docs: generate-qr, check-transaction-2,
  close-transaction; HMAC-SHA512 signing, verified TLS, timeouts, redacted logs
- Status query is the only proof; callback records once and triggers a check
- Create timeouts re-check the same tran_id; QR closes before the stock hold
- Customer QR panel with ABA Mobile link, server countdown and check button
- Owner-only settlement and manual KHQR refunds with independent evidence
- PayWay off by default; live use needs written approval and production
- Sandbox gate BLOCKED (no credentials); contract tests and Phase 10 checks

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>
```
