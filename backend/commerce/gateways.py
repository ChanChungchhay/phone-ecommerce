"""Payment adapter contract and a development-only simulator. The ABA PayWay adapter is in payway.py."""

import hashlib
import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Protocol

from django.core.signing import BadSignature, Signer
from django.db import transaction

from .models import MockTransaction
from .pricing import MAX_ORDER_AMOUNT, STEPS


class GatewayError(Exception):
    """The provider could not return a trusted result. Never assume final failure."""


class InvalidEvent(GatewayError):
    """An unauthenticated or malformed notification."""


class ProviderRejected(GatewayError):
    """The provider definitely refused to create the payment, so nothing can be paid on this reference."""

    def __init__(self, message, code=""):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class GatewayCapabilities:
    currencies: frozenset[str]
    refunds: bool
    simulated: bool
    mobile_handoff: bool = False
    closes: bool = False  # Can stop an unpaid payment from accepting money (PayWay close-transaction).


MOCK_MERCHANT = "SMCS-MOCK"


@dataclass(frozen=True)
class PaymentRequest:
    reference: str
    amount: Decimal
    currency: str
    merchant: str = MOCK_MERCHANT
    lifetime_minutes: int | None = None  # How long the provider should accept payment; the simulator ignores it.


@dataclass(frozen=True)
class PaymentResult:
    reference: str
    amount: Decimal
    currency: str
    merchant: str
    status: str
    event_id: str
    # What the customer needs to pay (provider QR, app link, expiry). Never proof of payment.
    handoff: dict | None = None


@dataclass(frozen=True)
class RefundRequest:
    reference: str
    amount: Decimal
    currency: str
    refund_id: str


@dataclass(frozen=True)
class RefundResult(RefundRequest):
    status: str


class Gateway(Protocol):
    """Authenticated events are hints. Always check the original reference independently."""

    @property
    def capabilities(self) -> GatewayCapabilities: ...
    def create_payment(self, request: PaymentRequest) -> PaymentResult: ...
    def verify_status(self, reference: str, expected: tuple[Decimal, str] | None = None) -> PaymentResult: ...
    def authenticate_event(self, envelope: bytes) -> PaymentResult: ...
    def normalize_status(self, raw: str) -> str: ...
    def refund(self, request: RefundRequest) -> RefundResult: ...


_MISMATCHES = {"MISMATCH_AMOUNT", "MISMATCH_CURRENCY", "MISMATCH_MERCHANT", "MISMATCH_REFERENCE"}
_STATUSES = {"SUCCESS", "FAILED", "EXPIRED", "PENDING", "UNKNOWN"}
_SCENARIOS = (_STATUSES - {"UNKNOWN"}) | _MISMATCHES | {"LATE", "TIMEOUT", "DUPLICATE"}
_EVENT_SALT = "commerce.mock-payment.v1"


def _enabled():
    from .services import mock_payments_enabled

    if not mock_payments_enabled():
        raise GatewayError("Simulated payments are disabled.")


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _check_money(amount: Decimal, currency: str):
    if (
        currency not in STEPS or not isinstance(amount, Decimal) or not amount.is_finite()
        or not 0 < amount <= MAX_ORDER_AMOUNT or amount != amount.quantize(STEPS[currency])
    ):
        raise GatewayError("Invalid amount or unsupported currency.")


def _lookup(reference: str, *, lock=False) -> MockTransaction:
    rows = MockTransaction.objects.select_for_update() if lock else MockTransaction.objects
    row = rows.filter(reference=reference).first()
    if row is None or row.reference != reference:
        raise GatewayError("Unknown simulated transaction.")
    return row


class MockGateway:
    """Only the simulator writes this ledger. It never reads application attempts or orders."""

    capabilities = GatewayCapabilities(currencies=frozenset(STEPS), refunds=True, simulated=True)

    @staticmethod
    def normalize_status(raw: str) -> str:
        if raw in _MISMATCHES or raw == "LATE":
            return "SUCCESS"
        return raw if raw in _STATUSES else "UNKNOWN"

    def _receipt(self, row: MockTransaction, scenario: str, event_id: str) -> PaymentResult:
        # A mismatch corrupts the reported receipt, leaving the original request available for a later correction.
        reference, amount, currency, merchant = row.reference, row.amount, row.currency, row.merchant
        if scenario == "MISMATCH_AMOUNT":
            amount = Decimal("1.00") if amount != 1 else Decimal("2.00")
        elif scenario == "MISMATCH_CURRENCY":
            currency = "KHR" if currency == "USD" else "USD"
        elif scenario == "MISMATCH_MERCHANT":
            merchant = "OTHER-MOCK"
        elif scenario == "MISMATCH_REFERENCE":
            reference = "wrong-" + _digest(reference)
        return PaymentResult(reference, amount, currency, merchant, self.normalize_status(scenario), event_id)

    def create_payment(self, request: PaymentRequest) -> PaymentResult:
        _enabled()
        _check_money(request.amount, request.currency)
        if request.merchant != MOCK_MERCHANT or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", request.reference):
            raise GatewayError("Invalid simulated merchant or reference.")
        row, _ = MockTransaction.objects.get_or_create(
            reference=request.reference, defaults={
                "amount": request.amount, "currency": request.currency, "merchant": request.merchant,
                "status": "PENDING", "event_id": _digest(request.reference + ":PENDING"),
            },
        )
        if (row.reference, row.amount, row.currency, row.merchant) != (
            request.reference, request.amount, request.currency, request.merchant,
        ):
            raise GatewayError("Transaction reference was already used for a different request.")
        return self._receipt(row, row.status, row.event_id)

    def close_payment(self, reference: str) -> bool:
        """Stop a pending simulated QR taking money, as a till does when the shopper leaves (Phase 11).

        Only an explicit cancel calls this; capabilities.closes stays False, so the hold-end path is unchanged.
        Returns False when the simulator never created the transaction.
        """
        _enabled()
        with transaction.atomic():
            try:
                row = _lookup(reference, lock=True)
            except GatewayError:
                return False
            if row.status == "PENDING":
                outcomes = row.events.setdefault("outcomes", {row.event_id: row.status})
                row.status, row.event_id = "EXPIRED", _digest(f"{reference}:EXPIRED:closed")
                outcomes[row.event_id] = "EXPIRED"
                row.events["last"] = row.event_id
                row.save(update_fields=["status", "event_id", "events"])
        return True

    def verify_status(self, reference: str, expected: tuple[Decimal, str] | None = None) -> PaymentResult:
        _enabled()
        row = _lookup(reference)
        if row.status == "TIMEOUT":
            raise TimeoutError("Simulated status query timed out.")
        return self._receipt(row, row.status, row.event_id)

    def simulate(self, reference: str, outcome: str, *, event_id: str | None = None) -> bytes:
        """Advance the test provider, then deliver a signed notification. No caller-supplied receipt fields."""
        _enabled()
        if outcome not in _SCENARIOS or (event_id is not None and not re.fullmatch("[0-9a-f]{64}", event_id)):
            raise GatewayError("Invalid simulation scenario or event identifier.")
        with transaction.atomic():
            row = _lookup(reference, lock=True)
            # The most recent delivery can be stale. Keep its ID separate from the current verified state.
            outcomes = row.events.setdefault("outcomes", {row.event_id: row.status})
            last = row.events.get("last", row.event_id)
            if outcome == "DUPLICATE":
                outcome, event_id = outcomes[last], last
            elif event_id is None:
                event_id = last if outcome == outcomes[last] else _digest(f"{reference}:{outcome}:{last}")
            previous = outcomes.get(event_id)
            if previous is not None and previous != outcome:
                raise GatewayError("The event identifier was already used for a different outcome.")
            receipt = self._receipt(row, outcome, event_id)
            stale = row.status in {"SUCCESS", "LATE"} or (
                row.status in {"FAILED", "EXPIRED"} and outcome in {"PENDING", "TIMEOUT"}
            )
            if not previous and not stale:
                row.status, row.event_id = outcome, event_id
            if event_id != last:
                outcomes[event_id] = outcome
                row.events["last"] = event_id
                row.save(update_fields=["status", "event_id", "events"])
        payload = json.dumps([
            receipt.reference, format(receipt.amount, ".2f"), receipt.currency,
            receipt.merchant, receipt.status, receipt.event_id,
        ], separators=(",", ":"))
        return Signer(salt=_EVENT_SALT).sign(payload).encode("ascii")

    def authenticate_event(self, envelope: bytes) -> PaymentResult:
        _enabled()
        try:
            if not isinstance(envelope, bytes) or len(envelope) > 1024:
                raise ValueError
            payload = Signer(salt=_EVENT_SALT).unsign(envelope.decode("ascii"))
            fields = json.loads(payload)
            if not isinstance(fields, list) or not all(isinstance(value, str) for value in fields):
                raise ValueError
            reference, amount, currency, merchant, status, event_id = fields
            if (
                not re.fullmatch("[0-9a-f]{64}", event_id) or status not in _STATUSES
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,120}", reference)
                or merchant not in {MOCK_MERCHANT, "OTHER-MOCK"} or currency not in STEPS
                or not re.fullmatch(r"[0-9]{1,12}\.[0-9]{2}", amount) or Decimal(amount) <= 0
            ):
                raise ValueError
            return PaymentResult(reference, Decimal(amount), currency, merchant, status, event_id)
        except (BadSignature, ValueError, InvalidOperation):
            raise InvalidEvent("Invalid simulated payment notification.") from None

    def refund(self, request: RefundRequest, *, fail: bool = False) -> RefundResult:
        """One immutable outcome per transaction and refund key, including simulated failures."""
        _enabled()
        _check_money(request.amount, request.currency)
        if not request.refund_id:
            raise GatewayError("A refund identifier is required.")
        key = _digest(request.refund_id)
        with transaction.atomic():
            row = _lookup(request.reference, lock=True)
            if row.status not in {"SUCCESS", "LATE"} or row.currency != request.currency:
                raise GatewayError("Refund requires a matching successful charge.")
            previous = row.refunds.get(key)
            if previous:
                if Decimal(previous["amount"]) != request.amount:
                    raise GatewayError("Refund identifier was already used for another amount.")
                status = previous["status"]
            else:
                refunded = sum(Decimal(item["amount"]) for item in row.refunds.values() if item["status"] == "SUCCESS")
                if refunded + request.amount > row.amount:
                    raise GatewayError("Refund exceeds the remaining charge.")
                status = "FAILED" if fail else "SUCCESS"
                row.refunds[key] = {"amount": format(request.amount, ".2f"), "status": status}
                row.save(update_fields=["refunds"])
        return RefundResult(request.reference, request.amount, request.currency, request.refund_id, status)


def gateway_for(provider: str) -> Gateway:
    """The simulator in development, or ABA PayWay when configured (sandbox unless the owner approves live use)."""
    if provider == "payway":
        from . import payway

        if not payway.enabled():
            raise GatewayError("No enabled adapter for this provider.")
        return payway.PayWayGateway()
    if provider != "mock":
        raise GatewayError("No enabled adapter for this provider.")
    _enabled()
    return MockGateway()
