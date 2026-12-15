"""The stock engine (Phase 06): the only code that changes a stock balance.

Every change goes through apply_movement(). It checks the invariants (no negative
numbers, reserved never above sellable on-hand), writes the balance with a guarded
UPDATE and appends one StockMovement holding the before and after values. Callers
lock the balances first with lock_balances() or lock_balance() inside one database
transaction, so a multi-item operation either changes every balance or none.

Lock order, used by every service: the business record (order or purchase order)
first, then balance rows in ascending variant id, then device units.
"""

import time
from decimal import ROUND_HALF_UP, Decimal

from django.db import OperationalError, connection
from django.db.models import Count, Max, Q, Sum
from rest_framework.exceptions import APIException

from .models import DeviceUnit, Inventory, Location, OrderLine, ReturnRecord, StockMovement, Variant


class Conflict(APIException):
    status_code = 409
    default_code = "conflict"


MAIN_LOCATION = "MAIN"
COST_STEP = Decimal("0.0001")
# Orders in these states hold a reservation on every line (minus accepted returns of a shipped order).
HOLDING_STATUSES = ("PENDING", "CONFIRMED", "PROCESSING", "READY_FOR_PICKUP", "SHIPPED")
# MySQL: 1205 lock wait timeout, 1213 deadlock. SQLite reports a locked database by message.
LOCK_ERROR_CODES = {1205, 1213}
SQLITE_LOCK_MESSAGES = ("database is locked", "database table is locked")


def main_location():
    location, _ = Location.objects.get_or_create(code=MAIN_LOCATION, defaults={"name": "Main Store"})
    return location


def lock_balances(variant_ids, location_id=None):
    """Lock the balances of one location (the main store by default) in ascending variant order."""
    if location_id is None:
        location_id = Location.objects.filter(code=MAIN_LOCATION).values_list("pk", flat=True).first()
        if location_id is None:
            return {}
    rows = Inventory.objects.select_for_update().filter(variant_id__in=set(variant_ids), location_id=location_id)
    return {balance.variant_id: balance for balance in rows.order_by("variant_id")}


def lock_balance(inventory_id):
    return Inventory.objects.select_for_update().select_related("variant", "location").get(pk=inventory_id)


def lock_receipt_balance(variant_id, location):
    balance, _ = Inventory.objects.select_for_update().get_or_create(variant_id=variant_id, location=location)
    return balance


def money(value, currency):
    step = Decimal("1") if currency == "KHR" else Decimal("0.01")
    return Decimal(value).quantize(step, rounding=ROUND_HALF_UP)


def blended_cost(balance, added, unit_cost):
    """D-18 moving weighted average after adding `added` sellable items bought at `unit_cost`."""
    current = balance.average_cost
    if current is None:
        current = Variant.objects.values_list("cost", flat=True).get(pk=balance.variant_id)
    existing = balance.on_hand
    total = current * existing + Decimal(unit_cost) * added
    return (total / (existing + added)).quantize(COST_STEP, rounding=ROUND_HALF_UP)


def sale_cost(variant, balance=None, units=()):
    """D-18 cost of one item: the devices' receipt cost, or the moving average for quantity stock."""
    if variant.track_serial and units:
        costs = [unit.unit_cost if unit.unit_cost is not None else variant.cost for unit in units]
        return money(sum(costs) / len(costs), variant.currency)
    if balance is not None and balance.average_cost is not None:
        return money(balance.average_cost, variant.currency)
    return variant.cost


def apply_movement(
    balance, *, kind, quantity, reference, reason, actor,
    on_hand=0, reserved=0, quarantined=0, cost_in=None, unavailable="The requested stock is unavailable.",
):
    """Change one locked balance and append its ledger line. Raises Conflict instead of going negative."""
    before = (balance.on_hand, balance.reserved, balance.quarantined)
    after = (before[0] + on_hand, before[1] + reserved, before[2] + quarantined)
    if min(after) < 0 or after[1] > after[0]:
        raise Conflict(unavailable)
    average = balance.average_cost
    if cost_in is not None and on_hand > 0:
        average = blended_cost(balance, on_hand, cost_in)
    updated = Inventory.objects.filter(
        pk=balance.pk, on_hand=before[0], reserved=before[1], quarantined=before[2],
    ).update(on_hand=after[0], reserved=after[1], quarantined=after[2], average_cost=average)
    if not updated:
        raise Conflict("Stock changed while this request was being processed. Retry the request.")
    balance.on_hand, balance.reserved, balance.quarantined = after
    balance.average_cost = average
    return StockMovement.objects.create(
        variant_id=balance.variant_id, location_id=balance.location_id, kind=kind, quantity=quantity,
        before_on_hand=before[0], after_on_hand=after[0], before_reserved=before[1], after_reserved=after[1],
        before_quarantined=before[2], after_quarantined=after[2], actor=actor,
        reference=str(reference)[:120], reason=str(reason)[:240],
    )


def is_lock_error(error):
    code = error.args[0] if error.args else None
    return code in LOCK_ERROR_CODES or any(message in str(error).lower() for message in SQLITE_LOCK_MESSAGES)


def run_with_lock_retry(action, attempts=3, pause=0.05):
    """Run one self-contained transactional action, replaying it after a lock timeout or deadlock.

    InnoDB rolls back the whole transaction on a deadlock, so replaying from the start is
    safe. Inside an outer transaction nothing can be replayed, so the error becomes a 409
    that tells the client to repeat the same (idempotent) request.
    """
    for attempt in range(1, attempts + 1):
        try:
            return action()
        except OperationalError as error:
            if not is_lock_error(error):
                raise
            if attempt == attempts or connection.in_atomic_block:
                raise Conflict("The database was busy. Retry the same request.") from error
            time.sleep(pause * attempt)
    raise AssertionError("unreachable")


def _problem(balance, check, message, expected, recorded):
    return {
        "inventory": balance.pk, "sku": balance.variant.sku, "location": balance.location.code,
        "check": check, "message": message, "expected": expected, "recorded": recorded,
    }


def reconcile(*, full=False):
    """Compare every balance with device records, open orders and the ledger. Read-only.

    Returns a list of problems; an empty list means serial and quantity totals agree.
    With full=True every ledger line is also checked to start where the previous one ended.
    """
    problems = []
    balances = list(Inventory.objects.select_related("variant", "location").order_by("variant_id", "location_id"))
    devices = {
        (row["variant_id"], row["location_id"]): row
        for row in DeviceUnit.objects.filter(status__in=[DeviceUnit.Status.AVAILABLE, DeviceUnit.Status.RESERVED])
        .order_by().values("variant_id", "location_id").annotate(units=Count("pk"), held=Count("pk", filter=Q(status=DeviceUnit.Status.RESERVED)))
    }
    held = {
        row["variant_id"]: row["quantity"]
        for row in OrderLine.objects.filter(order__status__in=HOLDING_STATUSES)
        .order_by().values("variant_id").annotate(quantity=Sum("quantity"))
    }
    for row in ReturnRecord.objects.filter(status="ACCEPTED", order__status__in=HOLDING_STATUSES).order_by().values(
        "line__variant_id",
    ).annotate(quantity=Sum("quantity")):
        held[row["line__variant_id"]] = held.get(row["line__variant_id"], 0) - row["quantity"]
    latest_ids = StockMovement.objects.order_by().values("variant_id", "location_id").annotate(last=Max("id")).values_list("last", flat=True)
    latest = {(entry.variant_id, entry.location_id): entry for entry in StockMovement.objects.filter(pk__in=list(latest_ids))}
    for balance in balances:
        key = (balance.variant_id, balance.location_id)
        if balance.variant.track_serial:
            row = devices.get(key, {"units": 0, "held": 0})
            if balance.on_hand != row["units"]:
                problems.append(_problem(balance, "devices_on_hand", "Sellable devices do not match on-hand stock.", row["units"], balance.on_hand))
            if balance.reserved != row["held"]:
                problems.append(_problem(balance, "devices_reserved", "Reserved devices do not match reserved stock.", row["held"], balance.reserved))
        if balance.location.code == MAIN_LOCATION and balance.reserved != held.get(balance.variant_id, 0):
            problems.append(_problem(
                balance, "order_reservations", "Open orders do not match reserved stock.", held.get(balance.variant_id, 0), balance.reserved,
            ))
        entry = latest.get(key)
        if entry is None:
            if balance.on_hand or balance.reserved or balance.quarantined:
                problems.append(_problem(balance, "ledger", "Stock exists without any ledger entry.", 0, balance.on_hand))
            continue
        recorded = [balance.on_hand, balance.reserved]
        expected = [entry.after_on_hand, entry.after_reserved]
        if entry.after_quarantined is not None:
            recorded.append(balance.quarantined)
            expected.append(entry.after_quarantined)
        if recorded != expected:
            problems.append(_problem(balance, "ledger", "The balance differs from the last ledger entry.", expected, recorded))
    if full:
        problems.extend(_ledger_gaps({balance.pk: balance for balance in balances}))
    return problems


def _ledger_gaps(balances):
    by_key = {(balance.variant_id, balance.location_id): balance for balance in balances.values()}
    problems = []
    previous = {}
    fields = ("variant_id", "location_id", "id", "before_on_hand", "after_on_hand", "before_reserved", "after_reserved",
              "before_quarantined", "after_quarantined")
    for entry in StockMovement.objects.order_by("variant_id", "location_id", "id").values(*fields).iterator():
        key = (entry["variant_id"], entry["location_id"])
        last = previous.get(key)
        if last is not None:
            gap = (entry["before_on_hand"], entry["before_reserved"]) != (last["after_on_hand"], last["after_reserved"])
            if entry["before_quarantined"] is not None and last["after_quarantined"] is not None:
                gap = gap or entry["before_quarantined"] != last["after_quarantined"]
            if gap and key in by_key:
                problems.append(_problem(
                    by_key[key], "ledger_chain", f"Ledger entry {entry['id']} does not start where entry {last['id']} ended.",
                    [last["after_on_hand"], last["after_reserved"]], [entry["before_on_hand"], entry["before_reserved"]],
                ))
        previous[key] = entry
    return problems
