# ADR-0005 — Payment gateway adapter with server-side verification

**Status:** Proposed — pending technical lead review; provider choice pending D-34, credentials blocked (D-35)
**Date:** 13 December 2026
**Requirements:** BR-22–26, NFR-05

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
