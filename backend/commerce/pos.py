"""Point-of-sale services (Phase 11): scan lookup, pickup lookup and cancelling an unpaid QR sale.

Sales themselves go through services.checkout with channel POS, so the till uses the same prices, stock,
reservations, payments and order lifecycle as the storefront. There is no separate POS inventory.
"""

import re

from django.db import transaction
from django.db.models import Q
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError

from . import services
from .access import allowed
from .gateways import GatewayError, gateway_for
from .models import AuditEvent, DeviceIdentifier, DeviceUnit, Order, PaymentAttempt, Variant
from .pricing import available_counts
from .stock import Conflict, run_with_lock_retry

UNIT_REASONS = {
    "RESERVED": "This device is reserved for another order.",
    "SOLD": "This device has already been sold.",
    "QUARANTINED": "This device is in quarantine and cannot be sold.",
    "DAMAGED": "This device is recorded as damaged and cannot be sold.",
    "MISSING": "This device is recorded as missing.",
}
PICKUP_CODE = re.compile(r"[A-Z0-9]{4,60}")
DEVICE_CODE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,99}")


def lookup_code(code):
    """Resolve what a scanner or keyboard typed: a SKU, a product barcode, or a device serial/IMEI.

    Returns (variant, unit, reason). unit is set for a device; reason explains why it cannot be sold now.
    """
    text = code.strip()
    if not text:
        raise ValidationError({"code": "Scan or type a code."})
    upper = text.upper()
    variant = (Variant.objects.select_related("product")
               .filter(Q(sku=upper) | Q(barcode=upper), active=True, product__archived_at__isnull=True).first())
    unit = None
    if variant is None:
        unit = None
        if DEVICE_CODE.fullmatch(text):
            # Serial numbers and IMEIs are indexed in DeviceIdentifier (Phase 06); older units by serial alone.
            identifier = DeviceIdentifier.objects.select_related("unit__variant__product").filter(value=text).first()
            unit = identifier.unit if identifier else (
                DeviceUnit.objects.select_related("variant__product").filter(serial_number__iexact=text).first())
        if unit is None:
            raise NotFound("No item matches this code.")
        variant = unit.variant
        if not variant.active or variant.product.archived_at:
            return variant, unit, "This product is not on sale."
        return variant, unit, UNIT_REASONS.get(unit.status, "")
    if not available_counts([variant.pk]).get(variant.pk, 0):
        return variant, None, "Out of stock."
    return variant, None, ""


def find_pickup(actor, code):
    """The original online pickup order for an authorized reference (never a new POS sale)."""
    upper = code.strip().upper()
    order = Order.objects.filter(channel="ONLINE", fulfillment_method="PICKUP", pickup_code=upper).first() \
        if PICKUP_CODE.fullmatch(upper) else None
    if order is None:
        raise NotFound("No pickup order matches this reference.")
    AuditEvent.objects.create(actor=actor, action="order.pickup_lookup", target=order.number, details={})
    return order


def open_sales(actor):
    """The cashier's POS sales that still need a payment result or a handover, oldest first."""
    return Order.objects.filter(channel="POS", actor=actor).exclude(status__in=["COMPLETED", "CANCELLED"]).order_by("created_at")


def cancel_pos_payment(order_id, actor):
    """The shopper left without paying a POS QR. Stop the QR, ask the provider once, release only if unpaid.

    A payment that arrived meanwhile is kept (hand the items over). An uncertain answer keeps the reservation.
    Provider calls happen outside any database lock.
    """
    from .payment_jobs import verify_now

    order = Order.objects.get(pk=order_id)
    if order.channel != "POS" or order.payment_method not in services.KHQR_METHODS:
        raise Conflict("Only a QR sale at the till can be cancelled here.")
    if not (allowed(actor, "manage_payments") or (order.actor_id == actor.pk and allowed(actor, "create_pos"))):
        raise PermissionDenied()
    if order.status == "CANCELLED":
        return order
    if order.status != "PENDING":
        raise Conflict("The payment was verified. Hand the items over instead.")
    attempt = order.payment_attempts.filter(status__in=services.UNCERTAIN_ATTEMPT_STATES).order_by("-pk").first()
    if attempt is not None and attempt.status == "REVIEW":
        raise Conflict("This payment is under review. Payment staff must settle it before the items are released.")
    if attempt is not None:
        close = getattr(gateway_for(attempt.provider), "close_payment", None)
        try:
            if close is not None:
                close(attempt.provider_reference)
        except (GatewayError, TimeoutError, ConnectionError):
            raise Conflict("The payment provider did not answer. The items stay reserved; try again.") from None
        verify_now(attempt.pk, due_only=False)

    def release():
        with transaction.atomic():
            locked = services._locked_order(order.pk)
            if locked.status == "CANCELLED":
                return locked
            if locked.status != "PENDING":
                raise Conflict("The payment was verified. Hand the items over instead.")
            if PaymentAttempt.objects.filter(order=locked, status__in=services.UNCERTAIN_ATTEMPT_STATES).exists():
                raise Conflict("The payment is still being checked. The items stay reserved until the provider "
                               "confirms it was not paid.")
            services._cancel(locked, actor, "QR sale cancelled at the till")
            return locked

    return run_with_lock_retry(release)
