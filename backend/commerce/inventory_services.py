"""Purchasing and stock-keeping services (Phase 06).

Each function is one database transaction that locks what it changes in the engine's
lock order and changes balances only through commerce.stock.apply_movement. Requests
carry a client reference, so repeating a request returns the first result, and reusing
a reference for a different request is refused.
"""

import hashlib
import json
import uuid

from django.db import IntegrityError, transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import (
    AuditEvent, DeviceIdentifier, DeviceUnit, PurchaseLine, PurchaseOrder, PurchaseReceipt, ReceiptLine, StockAction,
    StockAdjustment, User, Variant,
)
from .stock import Conflict, apply_movement, lock_balance, lock_receipt_balance, main_location

OPEN_PURCHASE_STATES = {"OPEN", "PARTIAL"}


def may_approve_own(actor):
    """Owner decision (Phase 06): a second person approves stock counts; the owner is exempt."""
    return actor.is_superuser or actor.role == User.Role.OWNER


def luhn_valid(digits):
    total = 0
    for index, character in enumerate(reversed(digits)):
        value = int(character)
        if index % 2:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def mask_identifier(value):
    return "••••" + value[-4:] if len(value) > 4 else "••••"


def _signature(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def check_identifiers(lines):
    """Refuse duplicate serial numbers or IMEIs inside the receipt or already on record."""
    seen = {}
    for line in lines:
        for unit in line["units"]:
            for kind, value in [("serial number", unit["serial_number"]), *(("IMEI", imei) for imei in unit["imeis"])]:
                if value in seen:
                    raise ValidationError({"lines": f"{kind} {value} appears more than once in this receipt."})
                seen[value] = kind
    existing = list(DeviceIdentifier.objects.filter(value__in=list(seen)).values_list("value", flat=True)[:5])
    existing += list(DeviceUnit.objects.filter(serial_number__in=list(seen)).values_list("serial_number", flat=True)[:5])
    if existing:
        value = sorted(set(existing))[0]
        raise ValidationError({"lines": f"{seen[value]} {value} is already recorded for another device. No stock was received."})


def _create_units(variant, location, values, unit_cost):
    units = []
    for data in values:
        data = data.copy()
        state = DeviceUnit.Status.AVAILABLE if data.pop("accepted") else DeviceUnit.Status.QUARANTINED
        identifiers = [("SERIAL", data["serial_number"]), *(("IMEI", imei) for imei in data["imeis"])]
        unit = DeviceUnit.objects.create(variant=variant, location=location, status=state, unit_cost=unit_cost, **data)
        DeviceIdentifier.objects.bulk_create([DeviceIdentifier(unit=unit, kind=kind, value=value) for kind, value in identifiers])
        units.append(unit)
    return units


@transaction.atomic
def create_purchase(*, actor, supplier, lines):
    purchase = PurchaseOrder.objects.create(
        number=f"PO-{uuid.uuid4().hex[:12].upper()}", supplier=supplier, actor=actor, location=main_location(),
    )
    PurchaseLine.objects.bulk_create([PurchaseLine(purchase=purchase, **line) for line in lines])
    AuditEvent.objects.create(actor=actor, action="PURCHASE_CREATED", target=f"purchase:{purchase.pk}")
    return purchase


@transaction.atomic
def receive_purchase(*, purchase_id, actor, reference, lines):
    """Receive part or all of a purchase order. Accepted items become sellable; the rest go to quarantine."""
    purchase = get_object_or_404(PurchaseOrder.objects.select_for_update(), pk=purchase_id)
    signature = _signature(lines)
    previous = purchase.receipts.filter(reference=reference).first()
    if previous:
        if previous.signature != signature:
            raise Conflict("This receipt reference was already used for different quantities or devices.")
        return purchase, False
    if purchase.status not in OPEN_PURCHASE_STATES:
        raise ValidationError("This purchase order is closed.")
    purchase_lines = purchase.lines.in_bulk([item["line"] for item in lines])
    if len(purchase_lines) != len(lines):
        raise ValidationError("One or more purchase lines do not belong to this order.")
    check_identifiers(lines)
    receipt = PurchaseReceipt.objects.create(purchase=purchase, actor=actor, reference=reference, signature=signature)
    location = purchase.location
    for values in sorted(lines, key=lambda item: purchase_lines[item["line"]].variant_id):
        line = purchase_lines[values["line"]]
        balance = lock_receipt_balance(line.variant_id, location)
        variant = Variant.objects.get(pk=line.variant_id)
        accepted, rejected, unit_data = values["accepted"], values["rejected"], values["units"]
        total = accepted + rejected
        if line.received + total > line.quantity:
            raise ValidationError(f"Receipt exceeds the ordered quantity for {variant.sku}.")
        if variant.track_serial and (len(unit_data) != total or sum(unit["accepted"] for unit in unit_data) != accepted):
            raise ValidationError(f"Record one device and its inspection outcome for each received {variant.sku}.")
        if unit_data and not variant.track_serial:
            raise ValidationError(f"{variant.sku} is tracked by quantity; do not enter devices.")
        PurchaseLine.objects.filter(pk=line.pk).update(received=F("received") + total)
        received = ReceiptLine.objects.create(receipt=receipt, purchase_line=line, accepted=accepted, rejected=rejected)
        if unit_data:
            received.units.set(_create_units(variant, location, unit_data, line.unit_cost))
        apply_movement(
            balance, on_hand=accepted, quarantined=0 if variant.track_serial else rejected,
            kind="RECEIPT", quantity=total, reference=purchase.number, actor=actor,
            reason=f"Receipt {reference}: {accepted} accepted, {rejected} quarantined",
            cost_in=None if variant.track_serial else line.unit_cost,
        )
    purchase.status = "PARTIAL" if purchase.lines.filter(received__lt=F("quantity")).exists() else "RECEIVED"
    purchase.save(update_fields=["status"])
    AuditEvent.objects.create(
        actor=actor, action="PURCHASE_RECEIVED", target=f"purchase:{purchase.pk}", details={"reference": reference},
    )
    return purchase, True


def receive_purchase_safely(**kwargs):
    try:
        return receive_purchase(**kwargs)
    except IntegrityError as error:
        # A concurrent receipt recorded the same serial number or IMEI first; nothing was saved.
        raise ValidationError("A serial number or IMEI already exists. No stock was received.") from error


@transaction.atomic
def close_purchase(*, purchase_id, actor, reason):
    """Stop expecting the rest of a purchase order. Nothing received stays as received."""
    purchase = get_object_or_404(PurchaseOrder.objects.select_for_update(), pk=purchase_id)
    if purchase.status in {"CLOSED", "CANCELLED"}:
        return purchase
    if purchase.status not in OPEN_PURCHASE_STATES:
        raise Conflict("This purchase order is already fully received.")
    purchase.status = "CLOSED" if purchase.lines.filter(received__gt=0).exists() else "CANCELLED"
    purchase.save(update_fields=["status"])
    AuditEvent.objects.create(
        actor=actor, action=f"PURCHASE_{purchase.status}", target=f"purchase:{purchase.pk}", details={"reason": reason},
    )
    return purchase


@transaction.atomic
def request_adjustment(*, actor, inventory_id, counted_available, reason, reference):
    balance = lock_balance(inventory_id)
    if balance.variant.track_serial:
        raise ValidationError({"inventory": "Count serialized stock device by device."})
    previous = StockAdjustment.objects.filter(inventory=balance, requested_by=actor, reference=reference).first()
    if previous:
        if (previous.counted_available, previous.reason) != (counted_available, reason):
            raise Conflict("This reference belongs to a different count request.")
        return previous, False
    if balance.available == counted_available:
        raise ValidationError({"counted_available": "The count already matches available stock."})
    change = StockAdjustment.objects.create(
        inventory=balance, requested_by=actor, observed_available=balance.available,
        counted_available=counted_available, reason=reason, reference=reference,
    )
    AuditEvent.objects.create(actor=actor, action="STOCK_COUNT_REQUESTED", target=f"adjustment:{change.pk}")
    return change, True


@transaction.atomic
def review_adjustment(*, adjustment_id, actor, decision):
    change = get_object_or_404(StockAdjustment.objects.select_for_update(), pk=adjustment_id)
    if change.status == decision:
        return change
    if change.status != "PENDING":
        raise Conflict("This count was already reviewed.")
    if change.requested_by_id == actor.pk and not may_approve_own(actor):
        raise PermissionDenied("Another authorized staff member must review this count.")
    if decision == "APPROVED":
        balance = lock_balance(change.inventory_id)
        if balance.available != change.observed_available:
            raise Conflict("Stock changed since this count. Reject it and request a new count.")
        delta = change.counted_available - change.observed_available
        apply_movement(
            balance, on_hand=delta, kind="ADJUSTMENT", quantity=delta, reference=f"adjustment:{change.pk}",
            reason=change.reason, actor=actor, unavailable="The adjustment would make stock negative.",
        )
    change.status = decision
    change.approved_by = actor
    change.reviewed_at = timezone.now()
    change.save(update_fields=["status", "approved_by", "reviewed_at"])
    AuditEvent.objects.create(actor=actor, action=f"STOCK_COUNT_{decision}", target=f"adjustment:{change.pk}")
    return change


@transaction.atomic
def stock_action(*, actor, inventory_id, kind, quantity, reason, reference, unit_id=None):
    """Quarantine sellable stock, or restock or write off quarantined quantity stock."""
    balance = lock_balance(inventory_id)
    previous = StockAction.objects.filter(inventory=balance, reference=reference).first()
    if previous:
        if (previous.kind, previous.quantity, previous.unit_id, previous.reason) != (kind, quantity, unit_id, reason):
            raise Conflict("This reference belongs to a different stock action.")
        return previous, False
    unit = None
    if balance.variant.track_serial:
        if kind != StockAction.Kind.QUARANTINE:
            raise ValidationError({"kind": "Review a quarantined device through its inspection instead."})
        if quantity != 1 or unit_id is None:
            raise ValidationError({"unit": "Select the one device to move to quarantine."})
        unit = DeviceUnit.objects.select_for_update().filter(
            pk=unit_id, variant_id=balance.variant_id, location_id=balance.location_id,
        ).first()
        if unit is None or unit.status != DeviceUnit.Status.AVAILABLE:
            raise Conflict("Only an available device that is not reserved can move to quarantine.")
        unit.status = DeviceUnit.Status.QUARANTINED
        unit.save(update_fields=["status"])
        apply_movement(balance, on_hand=-1, kind="QUARANTINE", quantity=1, reference=reference, reason=reason, actor=actor)
    else:
        if unit_id is not None:
            raise ValidationError({"unit": "This stock is tracked by quantity."})
        change = {
            StockAction.Kind.QUARANTINE: {"on_hand": -quantity, "quarantined": quantity},
            StockAction.Kind.RESTOCK: {"on_hand": quantity, "quarantined": -quantity},
            StockAction.Kind.WRITE_OFF: {"quarantined": -quantity},
        }[kind]
        unavailable = {
            StockAction.Kind.QUARANTINE: "Only available stock that is not reserved can move to quarantine.",
        }.get(kind, "There is not that much stock in quarantine.")
        apply_movement(
            balance, kind=kind, quantity=quantity, reference=reference, reason=reason, actor=actor,
            unavailable=unavailable, **change,
        )
    action = StockAction.objects.create(
        inventory=balance, unit=unit, kind=kind, quantity=quantity, reason=reason, reference=reference, actor=actor,
    )
    AuditEvent.objects.create(
        actor=actor, action=f"STOCK_{kind}", target=f"inventory:{balance.pk}",
        details={"quantity": quantity, "unit": unit_id, "reference": reference},
    )
    return action, True
