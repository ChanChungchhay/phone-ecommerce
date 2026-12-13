import hashlib
import json

from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .inventory_views import stock_event
from .models import AuditEvent, DeviceUnit, Inventory, OrderLine, SerializedStockCount, StockMovement
from .services import Conflict


def lock_stock(inventory_id):
    stock = get_object_or_404(Inventory.objects.select_for_update(), pk=inventory_id)
    if not stock.variant.track_serial:
        raise ValidationError("Select serialized inventory for this operation.")
    return stock


def stock_units(stock):
    return DeviceUnit.objects.filter(variant_id=stock.variant_id, location_id=stock.location_id)


def snapshot_for(stock):
    units = list(stock_units(stock).select_for_update().exclude(status=DeviceUnit.Status.SOLD).order_by("id").values(
        "id", "status", "serial_number", "reserved_line_id", "sold_line_id",
    ))
    reservations = [unit for unit in units if unit["status"] == DeviceUnit.Status.RESERVED]
    available = sum(unit["status"] == DeviceUnit.Status.AVAILABLE for unit in units)
    invalid_allocations = any(
        (unit["status"] == DeviceUnit.Status.RESERVED) != bool(unit["reserved_line_id"]) for unit in units
    )
    if len(reservations) != stock.reserved or available + len(reservations) != stock.on_hand or invalid_allocations:
        raise Conflict("Serialized units and recorded balances disagree. Investigate the stock ledger before counting.")
    dispatched = set(OrderLine.objects.filter(
        pk__in=[unit["reserved_line_id"] for unit in reservations], order__fulfillment_status="SHIPPED",
    ).values_list("pk", flat=True))
    for unit in units:
        unit["in_transit"] = unit["reserved_line_id"] in dispatched
        unit["expected_present"] = unit["status"] != DeviceUnit.Status.MISSING and not unit["in_transit"]
    movement = StockMovement.objects.filter(variant_id=stock.variant_id, location_id=stock.location_id).values_list("id", flat=True).first()
    return {"on_hand": stock.on_hand, "reserved": stock.reserved, "latest_movement_id": movement, "units": units}


def snapshot_token(snapshot):
    return hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def count_discrepancies(snapshot, observed_unit_ids):
    observed = set(observed_unit_ids)
    differences = {"missing": [], "found": [], "reservation_conflicts": []}
    for unit in snapshot["units"]:
        present = unit["id"] in observed
        if present == unit["expected_present"]:
            continue
        if unit["status"] == DeviceUnit.Status.RESERVED:
            differences["reservation_conflicts"].append(unit)
        else:
            differences["found" if present else "missing"].append(unit)
    return differences


@transaction.atomic
def start_count(inventory_id):
    stock = lock_stock(inventory_id)
    snapshot = snapshot_for(stock)
    return {"inventory": stock.pk, "sku": stock.variant.sku, "snapshot_token": snapshot_token(snapshot), **snapshot}


@transaction.atomic
def submit_count(*, inventory_id, actor, token, reference, observed_unit_ids, reason):
    stock = lock_stock(inventory_id)
    previous = stock.serialized_counts.filter(requested_by=actor, reference=reference).first()
    if previous:
        if (previous.snapshot_token, previous.observed_unit_ids, previous.reason) != (token, observed_unit_ids, reason):
            raise Conflict("This reference belongs to a different serialized count.")
        return previous, False
    snapshot = snapshot_for(stock)
    if snapshot_token(snapshot) != token:
        raise Conflict("Stock changed after the count was loaded. Reload the device list and recount.")
    eligible = {unit["id"] for unit in snapshot["units"]}
    if set(observed_unit_ids) - eligible:
        raise ValidationError({"observed_unit_ids": "Select only known devices from this inventory and location."})
    count = SerializedStockCount.objects.create(
        inventory=stock, requested_by=actor, reference=reference, snapshot_token=token, snapshot=snapshot,
        observed_unit_ids=observed_unit_ids, reason=reason,
    )
    AuditEvent.objects.create(
        actor=actor, action="SERIAL_COUNT_REQUESTED", target=f"serialized-count:{count.pk}",
        details={"inventory_id": stock.pk, "snapshot_token": token, "observed_count": len(observed_unit_ids)},
    )
    return count, True


def apply_count(stock, count, actor):
    if snapshot_token(snapshot_for(stock)) != count.snapshot_token:
        raise Conflict("Stock changed after this count was submitted. Reject it and request a fresh count.")
    differences = count_discrepancies(count.snapshot, count.observed_unit_ids)
    if differences["reservation_conflicts"]:
        raise Conflict("Resolve discrepancies on reserved devices through the order workflow and recount.")
    missing = differences["missing"]
    found = differences["found"]
    if not missing and not found:
        return
    stock_units(stock).filter(pk__in=[unit["id"] for unit in missing]).update(status=DeviceUnit.Status.MISSING)
    stock_units(stock).filter(pk__in=[unit["id"] for unit in found]).update(status=DeviceUnit.Status.QUARANTINED)
    lost_sellable = sum(unit["status"] == DeviceUnit.Status.AVAILABLE for unit in missing)
    before = stock.on_hand
    stock.on_hand -= lost_sellable
    if lost_sellable:
        stock.save(update_fields=["on_hand"])
    stock_event(
        stock, actor=actor, kind="SERIAL_COUNT", quantity=-lost_sellable, before=before,
        reference=f"serialized-count:{count.pk}", reason=count.reason,
    )


@transaction.atomic
def review_count(*, count_id, actor, decision):
    count = get_object_or_404(SerializedStockCount.objects.select_for_update(), pk=count_id)
    if count.requested_by_id == actor.pk:
        raise PermissionDenied("Another authorized staff member must review this count.")
    if count.status == decision:
        return count
    if count.status != SerializedStockCount.Status.PENDING:
        raise Conflict("This serialized count was already reviewed.")
    if decision == SerializedStockCount.Status.APPROVED:
        apply_count(lock_stock(count.inventory_id), count, actor)
    count.status = decision
    count.reviewed_by = actor
    count.reviewed_at = timezone.now()
    count.save(update_fields=["status", "reviewed_by", "reviewed_at"])
    AuditEvent.objects.create(
        actor=actor, action=f"SERIAL_COUNT_{decision}", target=f"serialized-count:{count.pk}",
        details={"inventory_id": count.inventory_id, "snapshot_token": count.snapshot_token},
    )
    return count


@transaction.atomic
def inspect_unit(*, inventory_id, unit_id, actor, disposition, reason, reference):
    stock = lock_stock(inventory_id)
    unit = get_object_or_404(stock_units(stock).select_for_update(), pk=unit_id)
    target = f"device:{unit.pk}"
    previous = AuditEvent.objects.filter(action="SERIAL_UNIT_INSPECTED", target=target, details__reference=reference).first()
    if previous:
        if (previous.details["disposition"], previous.details["reason"]) != (disposition, reason):
            raise Conflict("This reference belongs to a different inspection.")
        return unit
    if unit.status != DeviceUnit.Status.QUARANTINED or unit.reserved_line_id:
        raise Conflict("Only quarantined, unreserved devices are eligible for inspection review.")
    review = {"disposition": disposition, "reason": reason, "reference": reference}
    unit.inspection = {**unit.inspection, "stock_review": {**review, "actor_id": actor.pk, "reviewed_at": timezone.now().isoformat()}}
    unit.status = disposition
    available = unit.status == DeviceUnit.Status.AVAILABLE
    if available:
        unit.sold_line = None
    unit.save(update_fields=["inspection", "status", "sold_line"])
    before = stock.on_hand
    if available:
        Inventory.objects.filter(pk=stock.pk).update(on_hand=F("on_hand") + 1)
        stock.on_hand += 1
    event = AuditEvent.objects.create(actor=actor, action="SERIAL_UNIT_INSPECTED", target=target, details=review)
    stock_event(
        stock, actor=actor, kind="SERIAL_INSPECTION", quantity=int(available), before=before,
        reference=f"inspection:{event.pk}", reason=reason,
    )
    return unit
