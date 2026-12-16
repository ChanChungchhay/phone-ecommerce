"""ABA PayWay KHQR adapter (D-34, Phase 10), written only from the official developer documentation.

Source: https://developer.payway.com.kh/ (QR API, Check transaction, Close transaction, API endpoints),
read on 16 December 2026; the site shows no version number. docs/integrations/payment-provider.md records
every fact used here, where it came from, and what the documentation leaves open.

Rules this module keeps:
- Sandbox only, unless the owner approves live use in writing (SMCS_PAYWAY_LIVE_APPROVED) and the site runs
  as production. A sandbox gateway is refused in production, because a sandbox QR moves no real money.
- Called by the payment worker with no database transaction open; never inside stock locks.
- A callback is a hint. Only the status query (check-transaction-2) decides whether money arrived.
- The API key, request hashes and QR content never reach logs, events or API responses.
- Refunds through PayWay are switched off by the owner's decision (manual refund with bank evidence instead).
"""

import base64
import binascii
import hashlib
import hmac
import json
import logging
import re
import secrets
import ssl
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.core.checks import Tags, Warning, register

from .gateways import (
    GatewayCapabilities, GatewayError, InvalidEvent, PaymentRequest, PaymentResult, ProviderRejected, RefundRequest,
)

log = logging.getLogger("commerce.payway")

# "API Endpoints" page: one host per environment; the paths are the same on both.
HOSTS = {"sandbox": "https://checkout-sandbox.payway.com.kh/", "production": "https://checkout.payway.com.kh/"}
GENERATE_QR = "api/payment-gateway/v1/payments/generate-qr"
CHECK_TRANSACTION = "api/payment-gateway/v1/payments/check-transaction-2"
CLOSE_TRANSACTION = "api/payment-gateway/v1/payments/close-transaction"
PAYMENT_OPTION = "abapay_khqr"  # QR API: "Payway will response ABA KHQR."
MIN_LIFETIME_MINUTES = 3  # QR API: lifetime minimum 3 minutes.
# The QR stops taking money this long before the stock hold ends, so the last status check still falls inside the hold.
VERIFY_GRACE_MINUTES = 2
MIN_AMOUNT = {"USD": Decimal("0.01"), "KHR": Decimal("100")}  # QR API: at least 100 KHR or 0.01 USD.
MAX_RESPONSE_BYTES = 1_000_000  # QR images with templates "can be up to 0.5 MB" (ABA QR API overview).
MAX_QR_IMAGE_BYTES = 700_000
MAX_CALLBACK_BYTES = 16_384
SIGNATURE_HEADER = "X-PayWay-HMAC-SHA512"  # Ecommerce Checkout overview, callback example.
REFERENCE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
REFERENCE = re.compile(r"[A-Z0-9]{1,20}")  # tran_id: "<= 20 characters"; the character set is not documented.

# QR API status.code values that mean no transaction was created, so the reference can never be paid.
# "403" (Duplicated Transaction ID) is missing on purpose: that transaction exists. "8" and "11" may be transient.
REFUSED = {
    "1": "Wrong hash", "4": "Invalid data", "04": "Invalid data", "6": "Domain not whitelisted",
    "12": "Currency not allowed", "16": "Invalid first name", "17": "Invalid last name", "18": "Invalid phone",
    "19": "Invalid email", "21": "End of API lifetime", "23": "KHQR not enabled for this merchant profile",
    "32": "Service not enabled", "35": "Invalid payout", "44": "Transaction limit reached",
    "47": "KHR amount below 100", "48": "Invalid parameters", "96": "Invalid merchant data",
    "102": "URL not whitelisted", "429": "Too many attempts",
}
# Check transaction: payment_status and payment_status_code must agree, otherwise the result is UNKNOWN.
STATUSES = {
    "APPROVED": (0, "SUCCESS"), "PENDING": (2, "PENDING"), "DECLINED": (3, "FAILED"), "CANCELLED": (7, "EXPIRED"),
    # Money moved but not as a plain purchase. A person reviews these.
    "PRE-AUTH": (0, "UNKNOWN"), "REFUNDED": (4, "UNKNOWN"),
}


class ProviderUnavailable(GatewayError):
    """No trustworthy answer (network, timeout, server error, unreadable reply). The outcome is unknown."""


@dataclass(frozen=True)
class PayWayConfig:
    environment: str
    merchant_id: str
    api_key: str
    qr_template: str
    callback_url: str
    callback_secret: str
    timeout: int

    @property
    def host(self):
        return HOSTS[self.environment]


def config():
    return PayWayConfig(
        environment=settings.SMCS_PAYWAY_ENVIRONMENT, merchant_id=settings.SMCS_PAYWAY_MERCHANT_ID,
        api_key=settings.SMCS_PAYWAY_API_KEY, qr_template=settings.SMCS_PAYWAY_QR_TEMPLATE,
        callback_url=settings.SMCS_PAYWAY_CALLBACK_URL, callback_secret=settings.SMCS_PAYWAY_CALLBACK_SECRET,
        timeout=settings.SMCS_PAYWAY_TIMEOUT_SECONDS,
    )


def issues(cfg=None):
    """(check id, reason) for each setting that keeps PayWay off. An empty list means it can run."""
    cfg = cfg or config()
    found = []
    if cfg.environment not in HOSTS:
        found.append(("smcs.W101", "SMCS_PAYWAY_ENVIRONMENT must be 'sandbox' or 'production'."))
    elif cfg.environment == "production":
        if not settings.SMCS_PAYWAY_LIVE_APPROVED:
            found.append(("smcs.W102", "Live PayWay needs the owner's written approval (SMCS_PAYWAY_LIVE_APPROVED)."))
        if settings.SMCS_ENVIRONMENT != "production":
            found.append(("smcs.W103", "Live PayWay runs only when SMCS_ENVIRONMENT is production."))
    elif settings.SMCS_ENVIRONMENT == "production":
        found.append(("smcs.W104", "The PayWay sandbox moves no real money and is refused in production."))
    if not cfg.merchant_id or len(cfg.merchant_id) > 30:
        found.append(("smcs.W105", "SMCS_PAYWAY_MERCHANT_ID is missing or longer than 30 characters."))
    if not cfg.api_key:
        found.append(("smcs.W106", "SMCS_PAYWAY_API_KEY is missing."))
    if not cfg.qr_template or len(cfg.qr_template) > 20:
        found.append(("smcs.W107", "SMCS_PAYWAY_QR_TEMPLATE is missing or longer than 20 characters (ask ABA for the name)."))
    if cfg.callback_url and (
        not cfg.callback_url.startswith("https://") or len(base64.b64encode(cfg.callback_url.encode())) > 255
    ):
        found.append(("smcs.W108", "SMCS_PAYWAY_CALLBACK_URL must be an HTTPS address of at most 190 characters."))
    if settings.SMCS_KHQR_HOLD_MINUTES < MIN_LIFETIME_MINUTES + VERIFY_GRACE_MINUTES:
        found.append(("smcs.W109", "SMCS_KHQR_HOLD_MINUTES must be at least 5 so each QR closes before the hold ends."))
    return found


def problems(cfg=None):
    """Why PayWay cannot run with the current settings. An empty list means it can."""
    return [reason for _, reason in issues(cfg)]


def enabled():
    return bool(settings.SMCS_PAYWAY_ENABLED) and not problems()


@register(Tags.security)
def check_settings(app_configs=None, **kwargs):
    """manage.py check: name what keeps PayWay off once someone switches it on. KHQR stays hidden meanwhile."""
    if not settings.SMCS_PAYWAY_ENABLED:
        return []
    return [Warning(reason, hint="ABA PayWay stays off until this is fixed. See docs/integrations/payment-provider.md.",
                    id=code) for code, reason in issues()]


def new_reference():
    """tran_id for one attempt: 20 characters, the documented maximum, unguessable and unique per attempt."""
    return "SM" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(18))


def request_time(now=None):
    """req_time: "UTC format as YYYYMMDDHHmmss"."""
    return (now or datetime.now(UTC)).strftime("%Y%m%d%H%M%S")


def sign(parts, key):
    """Base64 of HMAC-SHA512 over the concatenated values, keyed with the API key (every endpoint page)."""
    message = "".join(parts).encode("utf-8")
    return base64.b64encode(hmac.new(key.encode("utf-8"), message, hashlib.sha512).digest()).decode("ascii")


def format_amount(amount, currency):
    """The exact text sent and signed: cents for USD, whole riel for KHR (KHQR guideline: no KHR decimals)."""
    if currency not in MIN_AMOUNT or not isinstance(amount, Decimal) or not amount.is_finite():
        raise GatewayError("Unsupported currency or amount.")
    if amount < MIN_AMOUNT[currency]:
        raise ProviderRejected(f"PayWay's minimum is {MIN_AMOUNT[currency]} {currency}.", "47" if currency == "KHR" else "")
    if currency == "KHR":
        if amount != amount.to_integral_value():
            raise GatewayError("KHR amounts must be whole riel.")
        return str(int(amount))
    if amount != amount.quantize(Decimal("0.01")):
        raise GatewayError("USD amounts must be in whole cents.")
    return f"{amount:.2f}"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # A redirected payment call is an error, never silently re-sent elsewhere.


def post_json(url, body, timeout):
    """POST JSON over verified TLS. Returns (HTTP status, decoded object); numbers keep their exact decimal value."""
    request = urllib.request.Request(
        url, data=json.dumps(body, separators=(",", ":")).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "SMCS/1.0"},
    )
    opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    try:
        with opener.open(request, timeout=timeout) as response:
            status, raw = response.status, response.read(MAX_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read(MAX_RESPONSE_BYTES + 1)
    except (urllib.error.URLError, TimeoutError, OSError):
        raise ProviderUnavailable("PayWay could not be reached.") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ProviderUnavailable("PayWay sent an oversized reply.")
    try:
        payload = json.loads(raw, parse_float=Decimal)
    except ValueError:
        raise ProviderUnavailable(f"PayWay sent an unreadable reply (HTTP {status}).") from None
    if not isinstance(payload, dict):
        raise ProviderUnavailable(f"PayWay sent an unexpected reply (HTTP {status}).")
    return status, payload


def _status(payload):
    info = payload.get("status")
    return (str(info.get("code", "")).strip(), str(info.get("trace_id", ""))[:64]) if isinstance(info, dict) else ("", "")


def _decimal(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return None
    return number if number.is_finite() else None


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class PayWayGateway:
    capabilities = GatewayCapabilities(
        currencies=frozenset(MIN_AMOUNT), refunds=False, simulated=False, mobile_handoff=True, closes=True,
    )

    def __init__(self, cfg=None, transport=None):
        self.cfg = cfg or config()
        self.transport = transport or post_json

    def _post(self, path, body, operation, reference):
        status, payload = self.transport(self.cfg.host + path, body, self.cfg.timeout)
        code, trace = _status(payload)
        # Redacted on purpose: no key, hash, merchant ID, payer details or QR content.
        log.info("payway %s tran_id=%s http=%s code=%s trace=%s env=%s",
                 operation, reference, status, code or "-", trace or "-", self.cfg.environment)
        return status, code, payload

    def _signed(self, reference):
        req_time = request_time()
        return {
            "req_time": req_time, "merchant_id": self.cfg.merchant_id, "tran_id": reference,
            "hash": sign([req_time, self.cfg.merchant_id, reference], self.cfg.api_key),
        }

    @staticmethod
    def _check_reference(reference):
        if not isinstance(reference, str) or not REFERENCE.fullmatch(reference):
            raise GatewayError("Invalid PayWay transaction reference.")

    def create_payment(self, request: PaymentRequest) -> PaymentResult:
        """QR API (generate-qr). Only fields SMCS needs are sent: no names, phone, email or items."""
        self._check_reference(request.reference)
        if request.merchant != self.cfg.merchant_id:
            raise GatewayError("The payment belongs to a different merchant than the one configured.")
        amount = format_amount(request.amount, request.currency)
        lifetime = max(MIN_LIFETIME_MINUTES, int(request.lifetime_minutes or settings.SMCS_KHQR_HOLD_MINUTES))
        callback = base64.b64encode(self.cfg.callback_url.encode()).decode("ascii") if self.cfg.callback_url else ""
        req_time = request_time()
        # The documented hash order. Optional fields SMCS does not send count as empty text
        # (API Endpoints: "Developers may skip optional parameters"); the PHP sample concatenates them as such.
        hashed = [
            req_time, self.cfg.merchant_id, request.reference, amount,
            "", "", "", "", "",  # items, first_name, last_name, email, phone
            "",  # purchase_type (default purchase)
            PAYMENT_OPTION, callback,
            "",  # return_deeplink
            request.currency,
            "", "", "",  # custom_fields, return_params, payout
            str(lifetime), self.cfg.qr_template,
            "", "", "",  # credit_narration, debit_narration, extra_response_fields
        ]
        body = {
            "req_time": req_time, "merchant_id": self.cfg.merchant_id, "tran_id": request.reference,
            # Sent as text so PayWay reads exactly the digits that were signed (the docs' JSON example uses a string).
            "amount": amount, "currency": request.currency, "payment_option": PAYMENT_OPTION,
            "lifetime": lifetime, "qr_image_template": self.cfg.qr_template,
            "hash": sign(hashed, self.cfg.api_key),
        }
        if callback:
            body["callback_url"] = callback
        started = datetime.now(UTC)
        status, code, payload = self._post(GENERATE_QR, body, "generate-qr", request.reference)
        if code in REFUSED:
            raise ProviderRejected(f"PayWay refused the payment request: {REFUSED[code]}.", code)
        if status != 200 or code != "0":
            raise ProviderUnavailable(f"PayWay did not confirm the QR (HTTP {status}, code {code or 'none'}).")
        qr_string, image, deeplink = payload.get("qrString"), payload.get("qrImage"), payload.get("abapay_deeplink")
        echoed = _decimal(payload.get("amount"))
        if (
            not isinstance(qr_string, str) or not 20 <= len(qr_string) <= 1024 or not qr_string.startswith("00020101")
            or echoed != request.amount or str(payload.get("currency", "")).upper() != request.currency
        ):
            # The QR may exist but cannot be trusted; the worker checks this reference instead of creating another.
            raise ProviderUnavailable("PayWay's QR reply did not match the request.")
        return PaymentResult(
            request.reference, request.amount, request.currency, self.cfg.merchant_id, "PENDING",
            _digest(f"payway:{request.reference}:created"),
            handoff={
                "qr_string": qr_string, "qr_image": _png(image),
                "deeplink": deeplink if isinstance(deeplink, str) and deeplink.startswith("abamobilebank://")
                and len(deeplink) <= 2048 else "",
                "expires_at": started + timedelta(minutes=lifetime),
            },
        )

    def verify_status(self, reference, expected=None) -> PaymentResult:
        """Check transaction (check-transaction-2), the authority on whether money arrived.

        The reply has no merchant or original currency. The query is signed with this merchant's key, so the
        merchant is the configured one. A paid result reports what the payer actually paid; any discount,
        currency change or partial amount fails the order's match and goes to a person for review.
        """
        self._check_reference(reference)
        status, code, payload = self._post(CHECK_TRANSACTION, self._signed(reference), "check-transaction", reference)
        if status != 200 or code != "00":
            raise ProviderUnavailable(f"PayWay could not report this transaction (HTTP {status}, code {code or 'none'}).")
        data = payload.get("data")
        if not isinstance(data, dict):
            raise ProviderUnavailable("PayWay's status reply had no transaction data.")
        status_name = str(data.get("payment_status", "")).upper()
        normalized = self.normalize_status(status_name)
        code_value = data.get("payment_status_code")
        if status_name in STATUSES and (isinstance(code_value, bool) or code_value != STATUSES[status_name][0]):
            normalized = "UNKNOWN"
        original, total = _decimal(data.get("original_amount")), _decimal(data.get("total_amount"))
        paid, discount = _decimal(data.get("payment_amount")), _decimal(data.get("discount_amount")) or Decimal(0)
        expected_amount, expected_currency = expected or (original, "")
        if normalized == "SUCCESS":
            currency = str(data.get("payment_currency", "")).upper()
            consistent = original is not None and original == total == paid and discount == 0
            amount = paid if consistent else Decimal("-1")  # A sentinel no order can match.
        else:
            # Nothing was paid, so no payment currency is reported. The amount must still be the one requested.
            currency, amount = expected_currency, original if original is not None else Decimal("-1")
        return PaymentResult(
            reference, amount, currency, self.cfg.merchant_id, normalized,
            _digest(f"payway:{reference}:{status_name}:{data.get('apv', '')}"),
        )

    def close_payment(self, reference):
        """Close transaction: "it will no longer accept payment". True when closed, False when PayWay has no such QR."""
        self._check_reference(reference)
        status, code, _ = self._post(CLOSE_TRANSACTION, self._signed(reference), "close-transaction", reference)
        if status == 200 and code == "00":
            return True
        if code == "5":  # Transaction not found
            return False
        raise ProviderUnavailable(f"PayWay did not confirm the close (HTTP {status}, code {code or 'none'}).")

    @staticmethod
    def normalize_status(raw):
        return STATUSES.get(raw, (None, "UNKNOWN"))[1]

    def authenticate_event(self, envelope):
        raise InvalidEvent("PayWay callbacks are read with payway.read_callback and only trigger a status check.")

    def refund(self, request: RefundRequest):
        raise GatewayError("PayWay refunds are switched off; record a manual refund with bank evidence.")


def _png(value):
    """qrImage arrives as a base64 PNG data URL. Keep the base64 part only if it really is a PNG of sane size."""
    prefix = "data:image/png;base64,"
    if not isinstance(value, str) or not value.startswith(prefix):
        return ""
    data = value[len(prefix):].strip()
    try:
        decoded = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError):
        return ""
    if not decoded.startswith(b"\x89PNG\r\n\x1a\n") or len(decoded) > MAX_QR_IMAGE_BYTES:
        return ""
    return base64.b64encode(decoded).decode("ascii")


def _php_text(value):
    """How the documented PHP example turns a decoded callback value into text before hashing."""
    if value is None or value is False:
        return ""
    if value is True:
        return "1"
    if isinstance(value, (list, dict)):
        return json.dumps(value, separators=(",", ":")).replace("/", "\\/")
    return str(value)


def read_callback(raw, signature, secret):
    """Return the tran_id a callback names. It proves nothing about payment; the caller checks the status.

    With a secret configured, the X-PayWay-HMAC-SHA512 header must match the documented example: keys sorted,
    values concatenated, HMAC-SHA512, Base64. Numbers are hashed as sent. ABA gives no test vector, and the
    QR API pages do not say callbacks are signed, so the secret is optional.
    """
    if not isinstance(raw, bytes) or len(raw) > MAX_CALLBACK_BYTES:
        raise InvalidEvent("Invalid PayWay callback.")
    try:
        fields = json.loads(raw, parse_float=str, parse_int=str)
    except ValueError:
        raise InvalidEvent("Invalid PayWay callback.") from None
    if not isinstance(fields, dict):
        raise InvalidEvent("Invalid PayWay callback.")
    if secret:
        expected = sign([_php_text(fields[key]) for key in sorted(fields)], secret)
        if not signature or not hmac.compare_digest(expected, signature.strip()):
            raise InvalidEvent("PayWay callback signature did not match.")
    reference = fields.get("tran_id")
    if not isinstance(reference, str) or not REFERENCE.fullmatch(reference):
        raise InvalidEvent("PayWay callback names no valid transaction.")
    return reference
