# Payment provider: ABA PayWay KHQR

**Phase:** 10 — KHQR sandbox integration and provider approval gate
**Requirements:** BR-22–26, NFR-05, NFR-06
**Decisions:** D-34 approved (ABA PayWay). D-35 (credentials), D-36 (fees and settlement) and D-37 (refunds) stay **Blocked**.
**Sandbox gate:** **BLOCKED — NOT RUN.** No sandbox merchant ID or API key exists yet. Every result below comes from contract tests against the documented shapes, never from ABA.

## 1. Sources

All facts come from the official developer site, read on **16 December 2026**. The site publishes no version number or change date. The only version-like text is a linked Figma file titled "Merchant Integration Guideline - 2.11". Read the pages again before the sandbox run and record any difference here.

| Topic | Page |
| --- | --- |
| Hosts | <https://developer.payway.com.kh/api-endpoints> |
| QR API (create a KHQR) | <https://developer.payway.com.kh/aba-qr-api/qr-api> |
| QR API overview (callback, mobile, display) | <https://developer.payway.com.kh/aba-qr-api/overview> |
| Check transaction (`check-transaction-2`) | <https://developer.payway.com.kh/ecommerce-checkout/check-transaction> |
| Close transaction | <https://developer.payway.com.kh/ecommerce-checkout/close-transaction> |
| Refund API (not used) | <https://developer.payway.com.kh/ecommerce-checkout/refund-api> |
| Transaction details and lists (not used) | <https://developer.payway.com.kh/ecommerce-checkout/get-a-transaction-details> |
| Checkout overview (callback HMAC header) | <https://developer.payway.com.kh/ecommerce-checkout/overview> |
| KHQR guideline | <https://developer.payway.com.kh/khqr-guideline/overview> |
| Sandbox registration | <https://sandbox.payway.com.kh/register-sandbox/> |

## 2. Contract SMCS relies on

Hosts: sandbox `https://checkout-sandbox.payway.com.kh/`, production `https://checkout.payway.com.kh/`. All calls are JSON `POST`. Every request is signed with `hash = Base64(HMAC-SHA512(api_key, concatenated values))`. ABA publishes no hash test vector, so the tests check the algorithm against RFC 4231 test case 1 and the field order against the documentation.

| Call | Path | Signed values, in order | SMCS use |
| --- | --- | --- | --- |
| Create KHQR | `api/payment-gateway/v1/payments/generate-qr` | `req_time`, `merchant_id`, `tran_id`, `amount`, `items`, `first_name`, `last_name`, `email`, `phone`, `purchase_type`, `payment_option`, `callback_url`, `return_deeplink`, `currency`, `custom_fields`, `return_params`, `payout`, `lifetime`, `qr_image_template`, `credit_narration`, `debit_narration`, `extra_response_fields` | Once per attempt. `payment_option=abapay_khqr`. No customer name, phone, email or items are sent. Unsent optional fields are signed as empty text. |
| Check transaction | `api/payment-gateway/v1/payments/check-transaction-2` | `req_time`, `merchant_id`, `tran_id` | The only proof of payment. Transactions from the last 7 days only. |
| Close transaction | `api/payment-gateway/v1/payments/close-transaction` | `req_time`, `merchant_id`, `tran_id` | At hold end and before an owner settles a review as unpaid. A closed QR takes no more money. |

**Create response used:** `qrString`, `qrImage` (Base64 PNG data URL), `abapay_deeplink`, `amount`, `currency`, `status.code` and `status.trace_id`. SMCS checks that `qrString` looks like EMV/KHQR, that the echoed amount and currency match, and that the image really is a PNG under 700 KB.

**Create status codes:** `0` success. Definite refusals (nothing was created, so the attempt fails and the customer may retry): `1`, `04`, `6`, `12`, `16`–`19`, `21`, `23`, `32`, `35`, `44`, `47`, `48`, `96`, `102`, `429`. Uncertain (the worker checks the same `tran_id` instead): `403` *Duplicated Transaction ID*, `8`, any other code, HTTP errors, timeouts and unreadable replies.

**Status mapping** (`payment_status` and `payment_status_code` must agree, otherwise UNKNOWN):

| PayWay | Code | SMCS | Effect |
| --- | --- | --- | --- |
| APPROVED | 0 | SUCCESS | Paid only if original, total and paid amounts equal the order total, discount is 0 and the currency matches. Otherwise MISMATCH review. |
| PENDING | 2 | PENDING | Keep checking until the hold ends. |
| DECLINED | 3 | FAILED | Attempt failed; retry allowed during the hold. |
| CANCELLED | 7 | EXPIRED | Attempt expired (closed or cancelled). |
| PRE-AUTH | 0 | UNKNOWN | Review. SMCS never takes pre-authorisations. |
| REFUNDED | 4 | UNKNOWN | Review. |
| Status code not `00`, or no data | — | uncertain | Bounded retries, then review. Stock stays reserved. |

## 3. How SMCS uses it

1. Checkout commits the order, stock reservation, payment intent, attempt (with a new 20-character `tran_id`) and a job, in one transaction, before calling PayWay.
2. The job asks for a QR whose lifetime ends 2 minutes before the stock hold (minimum 3 minutes), then checks the status once. The QR image, deep link and provider expiry are stored as a `PaymentHandoff`.
3. The customer sees the provider's own QR, an **Open ABA Mobile** link, instructions for paying from another device, a countdown to the QR expiry from the server clock, and **I have paid, check now**. The page never shows success until the server has verified it.
4. A PayWay callback (`POST /api/v1/payments/payway/callback/`) is recorded once per body and only triggers a status check. It never marks an order paid.
5. The worker (`reconcile_payments --watch 15`) keeps checking: 15 s, 30 s, 60 s … up to 5 minutes; 8 failed tries go to review. At hold end it closes the QR, then reads the final status. A PENDING payment after hold end goes to review.
6. A create timeout never creates a second QR. The same `tran_id` is checked instead; "transaction not found" stays uncertain until the retries run out.
7. A payment that PayWay reports after the hold ended counts only if the QR had already stopped taking money before the hold ended. Otherwise it is LATE and goes to the owner for a refund.

## 4. Gaps and assumptions to confirm in the sandbox

| # | Gap in the documentation | What SMCS does until confirmed |
| --- | --- | --- |
| G1 | The example body shows `amount` as a string but the field is described as a number. | Sends text such as `"100.00"` or `"40000"`, the exact digits that are signed. |
| G2 | "The hash must include all the parameters being posted"; optional ones may be skipped. | Signs unsent optional fields as empty text, which is the same concatenation. |
| G3 | `qr_image_template` is required but no template names are published. | `SMCS_PAYWAY_QR_TEMPLATE` must be set to the name ABA gives the merchant. |
| G4 | `tran_id` allows 20 characters; its character set is not stated. | Uses `SM` plus 18 uppercase letters and digits (no I, L, O or U). |
| G5 | The QR API pages document no callback signature. The checkout overview shows an `X-PayWay-HMAC-SHA512` header keyed with an undefined "secret key". | Optional `SMCS_PAYWAY_CALLBACK_SECRET`. Callbacks only trigger a status check, so an unsigned or forged one cannot pay an order. |
| G6 | Callback retries and timing are not documented. | The worker and the customer's check button do not depend on callbacks. |
| G7 | What `check-transaction-2` reports after a QR lifetime ends without a close. | SMCS closes the QR at hold end before the final check. |
| G8 | `check-transaction-2` returns no merchant ID or original currency. A KHR account paying a USD QR may report a different `payment_currency`. | The merchant is the one whose key signed the query. A different currency or amount goes to review, never to paid. |
| G9 | Status codes appear as both text (`"00"`) and numbers (`5`). | Codes are compared as text. |
| G10 | The KHQR display guideline is a Figma file. | The provider image is shown unchanged on white. Review the screen against the guideline during the sandbox run. |
| G11 | Callback and return domains must be whitelisted (error 6). | `SMCS_PAYWAY_CALLBACK_URL` must be HTTPS. Ask ABA to whitelist the domain. |
| G12 | Status checks cover only the last 7 days. | Reviews older than 7 days are settled from the merchant portal or bank statement with owner approval. |
| G13 | Refunds need RSA encryption with an ABA public key. | Not used (owner decision). Refunds are recorded manually with evidence (D-37). |

## 5. Configuration

All values are server-only environment variables. They never reach the browser, logs, events or API responses. PayWay stays off unless every required value is valid; `python backend/manage.py check` names what is missing (`smcs.W101`–`smcs.W109`).

| Variable | Default | Meaning |
| --- | --- | --- |
| `SMCS_PAYWAY_ENABLED` | `0` | Switches the KHQR method to PayWay. |
| `SMCS_PAYWAY_ENVIRONMENT` | `sandbox` | `sandbox` or `production`. A sandbox gateway is refused when `SMCS_ENVIRONMENT=production`. |
| `SMCS_PAYWAY_LIVE_APPROVED` | `0` | Must be `1`, with `SMCS_ENVIRONMENT=production`, for the live host. Set only after the production checklist below is signed. |
| `SMCS_PAYWAY_MERCHANT_ID` | empty | From ABA's sandbox or production email. |
| `SMCS_PAYWAY_API_KEY` | empty | From ABA. Secret. Rotate if exposed. |
| `SMCS_PAYWAY_QR_TEMPLATE` | empty | QR image template name from ABA (G3). |
| `SMCS_PAYWAY_CALLBACK_URL` | empty | Public `https://…/api/v1/payments/payway/callback/`, at most 190 characters. Optional; without it SMCS relies on checks. |
| `SMCS_PAYWAY_CALLBACK_SECRET` | empty | Optional HMAC key for the callback header (G5). |
| `SMCS_PAYWAY_TIMEOUT_SECONDS` | `10` | Per-call timeout. |
| `SMCS_KHQR_HOLD_MINUTES` | `15` | Stock hold. Must be at least 5 with PayWay, so each QR closes before the hold ends. |

Transport: HTTPS only with certificate and host-name checks, no redirects, a 1 MB reply limit, and exact decimal parsing. Each call logs only the operation, `tran_id`, HTTP status, provider code, `trace_id` and environment.

## 6. Sandbox test plan (BLOCKED — NOT RUN)

When ABA sends sandbox credentials, the owner adds them to their own local `.env` (never in chat or Git), sets `SMCS_PAYWAY_ENABLED=1`, and runs:

```powershell
$env:SMCS_PAYWAY_SANDBOX_TESTS = "1"; .\.venv\Scripts\python.exe backend\manage.py test commerce.test_payway_sandbox
```

That covers create, pending, close, duplicate reference, wrong key and unknown reference automatically. The scenarios below also need a person with the ABA sandbox app and a public HTTPS callback address.

| Scenario | Steps | Expected | Evidence to keep (redacted) | Status |
| --- | --- | --- | --- | --- |
| Happy path | Order with KHQR, pay the sandbox QR | Order CONFIRMED/PAID after the status check; callback recorded once | `tran_id`, APV, trace IDs, order number, screenshot of the order page | NOT RUN |
| Failure | Decline or cancel in the sandbox app | Attempt FAILED; **Get a new KHQR code** works | Same | NOT RUN |
| Expiry | Let the QR expire unpaid | Close at hold end, EXPIRED, stock released | Same, plus job history | NOT RUN |
| Duplicate and mismatch | Resend a callback; replay an old `tran_id`; change `SMCS_PAYWAY_MERCHANT_ID` | One NOTIFIED event per body; duplicate `tran_id` uncertain; wrong merchant refused | Event list | NOT RUN |
| Retry | Fail one attempt, retry, pay the second | Two references, one paid | Attempt list | NOT RUN |
| Network interruption | Block outbound HTTPS during create and during checks | No second QR; review after 8 tries; resume with `reconcile_payments --resume <job>` | Job history | NOT RUN |
| Refund | Refund from the PayWay merchant portal, then record it in SMCS as owner with the portal reference | Order REFUNDED/PARTIALLY_REFUNDED; nothing sent to PayWay by SMCS | Portal refund reference, never a screenshot alone | NOT RUN |

Record the run date, the page re-read date and each result in `docs/phase-status/phase-10.md` before marking the sandbox gate PASS.

## 7. Manual settlement and refunds

- Only the owner (capability `resolve_provider_payments`) can settle a KHQR review or record a KHQR refund. A manager can view but not settle.
- Settling as unpaid: confirm in the PayWay merchant portal or on the bank statement that no money arrived for the `tran_id`. SMCS first closes the QR and asks PayWay again; if PayWay reports a payment, the request is refused.
- Refunding: refund through the PayWay merchant portal or the bank first, then record the refund in SMCS with its reference. SMCS stores only a digest of the evidence text.
- Evidence must be independent: a merchant-portal transaction ID, APV, statement line or bank refund reference. **A screenshot alone is never evidence.** Never type card numbers, account numbers or credentials into an evidence field.
- Static QR fallback (D-38) stays disabled.

## 8. Daily reconciliation with PayWay

Follow [payment operations](../payments.md#close-the-business-day). For PayWay: export the day's transactions from the merchant portal, match each line to an SMCS attempt by `tran_id` (shown as the provider reference) and APV, and record each settlement line once. Fees, settlement timing and the settlement account currency are unknown (D-36), so record the gross receipt and treat any fee as a variance for the owner until D-36 is approved.

## 9. Production checklist (all required before `SMCS_PAYWAY_LIVE_APPROVED=1`)

- [ ] Signed PayWay merchant contract; KHQR enabled on the production profile (D-35).
- [ ] Fees, settlement schedule and settlement account currency confirmed in writing (D-36).
- [ ] Accepted currencies confirmed (USD, KHR) and the QR template name for production.
- [ ] Callback URL on the production domain, valid TLS certificate, domain whitelisted by ABA; callback secret agreed if ABA signs callbacks.
- [ ] Production credentials stored only in the server secret store; rotation procedure and owner contact for a leaked key documented.
- [ ] Refund policy approved (D-37); staff trained on the manual refund and evidence rules above.
- [ ] Sandbox gate in section 6 PASSED and recorded.
- [ ] Worker (`reconcile_payments --watch 15`) and `expire_smcs_orders` scheduled and monitored.
- [ ] Owner-controlled live test: one small real payment and its refund, made by the owner with their own account, reconciled against the merchant portal. Nobody else, and no automated test, makes a live payment.
- [ ] Owner signs the go-live decision. Only then set `SMCS_PAYWAY_ENVIRONMENT=production`, `SMCS_PAYWAY_LIVE_APPROVED=1` and `SMCS_ENVIRONMENT=production`.
