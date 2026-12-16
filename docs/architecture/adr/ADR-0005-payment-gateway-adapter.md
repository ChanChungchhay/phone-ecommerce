# ADR-0005 — Payment gateway adapter with server-side verification

**Status:** Proposed — pending technical lead review; provider approved as ABA PayWay (D-34, 16 December 2026); credentials blocked (D-35)
**Date:** 13 December 2026
**Requirements:** BR-22–26, NFR-05

## Phase 09 implementation on 16 December 2026

The implementation uses the existing commerce app. One immutable `PaymentIntent` shares the order key with its attempts. The aggregate state remains on `Order.payment_status`. Verified attempts and completed refunds supply decimal balances by currency. A late or extra verified receipt stays in review even if the order was already closed. It can only be refunded through a separate, permissioned resolution.

The `Gateway` protocol in `backend/commerce/gateways.py` uses `create_payment`, `verify_status`, `authenticate_event`, `normalize_status`, `refund` and a capabilities property. The only registered adapter is a development simulator. Its signed notifications are generated server-side. The simulated provider ledger, payment events and stock movements are independent. The immutable event identity is the attempt plus a reference scoped to that transaction. The schema exposes no external callback route. Staging and production disable simulation and omit its URLs even when enable flags are set.

The order transaction writes a durable job. Immediate dispatch and background retries use the same lease and reference. A create timeout moves the job to verification. Unknown attempts use `REVIEW` and retain the reservation. A failed refund and an unknown refund have different recovery procedures. See [worker and reconciliation procedures](../../payments.md) and [the implemented API](../../api/README.md#phase-09-payment-api). The proposal below remains design context for future providers.

## Phase 10 implementation on 16 December 2026

`backend/commerce/payway.py` adds `PayWayGateway`, written only from the official PayWay developer documentation ([contract and gaps](../../integrations/payment-provider.md)). `gateway_for("payway")` returns it only when every setting is valid, and a sandbox gateway is refused in production. The order method `KHQR` maps to provider `payway`; `KHQR_MOCK` stays the simulator.

Decisions taken in this phase:

1. **Status query is the only proof.** `check-transaction-2` decides. The PayWay callback route records the body once and triggers a check; it cannot capture. The QR API documents no callback signature, so the optional HMAC header check is defence in depth, not proof (amends point 4 below: no "authenticated callback **and** query" pair is required).
2. **Close before the final check.** At hold end, and before an owner settles a review as unpaid, the worker calls `close-transaction` so the QR stops taking money, then queries the status. The QR lifetime ends 2 minutes before the hold, so a payment reported after the hold still counts if the QR closed inside it.
3. **Definite refusals fail the attempt.** Create codes that mean nothing was created (wrong hash, option disabled, invalid data …) fail the attempt and allow a retry. `403 Duplicated Transaction ID`, timeouts and unreadable replies stay uncertain and switch to a status query of the same `tran_id`.
4. **Refunds stay manual.** PayWay's refund API needs RSA encryption with an extra library; the owner chose manual refunds with evidence. The adapter reports `refunds=False`, and manual KHQR refunds and unpaid settlements need the owner-only capability `resolve_provider_payments`.
5. **Customer handoff is data, not proof.** `PaymentHandoff` stores the provider QR, deep link and provider expiry for the open attempt. The QR image is served on its own private route so order polling stays small.

## Context

V1 supports dynamic KHQR (online and POS), cash, COD and pay-at-pickup. ABA PayWay is the proposed gateway and Bakong the alternative, but neither contract nor credentials are available. The BRD forbids treating screenshots, redirects or client claims as proof, and requires mock → sandbox → approved production.

## Decision

1. **Payment domain is provider-independent.** `payments_payment_intent` (one per order: amount due, captured, refunded, aggregate status) and `payments_payment_attempt` (one per try: method, provider, reference, amount, currency, status). Cash, COD collection and manual exception confirmations are attempts too, so every receipt of money has one record type.
2. **Gateway interface** (`payments/gateways/base.py`):

   | Method | Purpose |
   | --- | --- |
   | `capabilities()` | Supported currencies, QR lifetime, refund support, status query support, mobile deep link support |
   | `create_payment(attempt) → CreateResult` | Create the provider transaction for a saved attempt; returns provider reference, QR payload, provider expiry |
   | `get_status(attempt) → StatusResult` | Authoritative status query by merchant reference |
   | `authenticate_callback(raw_request) → CallbackAuth` | Verify the callback exactly as the provider documents (signature, token, source) using the raw body |
   | `parse_callback(raw_request) → ProviderEvent` | Extract event ID, reference, amount, currency, merchant, status |
   | `refund(refund) → RefundResult` | Only if `capabilities().refund` is true |
   | `normalize_status(provider_status) → AttemptStatus` | Map provider vocabulary to ours |

3. **Implementations:** `MockGateway` (deterministic scenarios; loaded only when `SMCS_ENVIRONMENT` is `development` or `test`; startup fails if enabled elsewhere), `PayWayGateway` and `BakongGateway` written in Phase 10 only from verified official documentation. A gateway is selected by configuration; the live gateway flag defaults to off in every environment.
4. **Verification rule.** A KHQR attempt becomes `SUCCEEDED` only when an authenticated callback **and** an independent status query (or a status query alone, when polling) report a final paid state whose reference, amount, currency and merchant match the attempt. Any mismatch opens a payment exception instead.
5. **No calls inside locks.** The attempt row is committed before the provider is called; the provider response is applied in a second short transaction. A create timeout leaves the attempt `UNKNOWN`; the next step is a status query for the same reference, never a new attempt.
6. **Idempotent events.** `payments_payment_event` is unique on `(provider, provider_event_key)`; duplicates are acknowledged and ignored.
7. **Secrets** live only in server environment variables or a secret store; logs and stored payloads are redacted.

## Consequences

- Development and all non-live tests run against the mock gateway; sandbox results are a separate gate (Phase 10).
- Adding a provider means adding one adapter plus its contract tests, not touching orders or stock.
- The double check (callback plus status query) adds latency of one provider call per payment; acceptable.

## Alternatives considered

- **Trust signed callbacks alone:** rejected as the default because the BRD requires independent verification where the provider supports status queries; may be relaxed per provider only by ADR after reading its documentation.
- **Client-side redirect result:** rejected; never proof of payment.
