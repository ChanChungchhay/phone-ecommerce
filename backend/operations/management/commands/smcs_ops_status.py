import json

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Count, Exists, F, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.utils import timezone

from commerce.models import DeviceUnit, Inventory, Order, PaymentAttempt
from commerce.services import UNCERTAIN_ATTEMPT_STATES
from operations.models import CashShift, NotificationDelivery
from operations.notifications import CLAIM_TIMEOUT


class Command(BaseCommand):
    help = "Print read-only, aggregate SMCS integrity checks and operations queues as JSON."

    def add_arguments(self, parser):
        parser.add_argument("--strict", action="store_true", help="Exit nonzero when an integrity check detects mismatches.")

    def handle(self, *args, **options):
        now = timezone.now()
        device_status = DeviceUnit.Status
        active_states = [device_status.AVAILABLE, device_status.RESERVED]
        active_groups = DeviceUnit.objects.filter(
            variant_id=OuterRef("variant_id"), location_id=OuterRef("location_id"), status__in=active_states,
        ).order_by().values("variant_id", "location_id").annotate(
            units=Count("pk"), held=Count("pk", filter=Q(status=device_status.RESERVED)),
        )
        inconsistent_stock = Inventory.objects.filter(variant__track_serial=True).annotate(
            device_on_hand=Coalesce(Subquery(active_groups.values("units")), 0),
            device_reserved=Coalesce(Subquery(active_groups.values("held")), 0),
        ).exclude(on_hand=F("device_on_hand"), reserved=F("device_reserved"))
        inconsistent_allocations = DeviceUnit.objects.filter(
            Q(status=device_status.RESERVED, reserved_line__isnull=True)
            | (~Q(status=device_status.RESERVED) & Q(reserved_line__isnull=False))
            | (Q(reserved_line__isnull=False) & ~Q(variant_id=F("reserved_line__variant_id")))
        )
        matching_inventory = Inventory.objects.filter(variant_id=OuterRef("variant_id"), location_id=OuterRef("location_id"))
        unmatched_units = DeviceUnit.objects.filter(status__in=active_states).filter(~Exists(matching_inventory))
        attempts = PaymentAttempt.objects.filter(order_id=OuterRef("pk"))
        verified = attempts.filter(
            status__in=["PAID", "REFUNDED"], verified_at__isnull=False, amount=OuterRef("total"),
            currency=OuterRef("currency"),
        )
        unverified_orders = Order.objects.filter(payment_status__in=["PAID", "PARTIALLY_REFUNDED", "REFUNDED"]).filter(~Exists(verified))
        integrity = {
            "serialized_balance_mismatches": inconsistent_stock.count(),
            "serialized_allocation_mismatches": inconsistent_allocations.count(),
            "sellable_devices_without_inventory": unmatched_units.count(),
            "settled_orders_without_verified_receipt": unverified_orders.count(),
        }

        elapsed_holds = Order.objects.filter(
            status__in=["PENDING", "CONFIRMED", "PROCESSING", "READY_FOR_PICKUP"], expires_at__lte=now,
            payment_status__in=["UNPAID", "PENDING", "FAILED", "EXPIRED", "REFUNDED"],
        )
        uncertain = Exists(attempts.filter(status__in=UNCERTAIN_ATTEMPT_STATES))
        notification_state = NotificationDelivery.State
        waiting = NotificationDelivery.objects.filter(
            state__in=[notification_state.PENDING, notification_state.RETRY], available_at__lte=now,
        )
        oldest_due = waiting.order_by("available_at", "pk").values_list("available_at", flat=True).first()
        reports = {
            "expired_holds_pending_payment_resolution": elapsed_holds.filter(uncertain).count(),
            "expired_holds_eligible_for_release": elapsed_holds.filter(
                payment_status__in=["UNPAID", "FAILED", "EXPIRED", "REFUNDED"],
            ).filter(~uncertain).count(),
            "payment_attempts_in_review": PaymentAttempt.objects.filter(status="REVIEW").count(),
            "notification_deliveries_due": waiting.count(),
            "oldest_due_notification_seconds": int((now - oldest_due).total_seconds()) if oldest_due else 0,
            "notification_claims_expired_before_send": NotificationDelivery.objects.filter(
                state=notification_state.CLAIMED, claimed_at__lte=now - CLAIM_TIMEOUT,
            ).count(),
            "notification_deliveries_stalled": NotificationDelivery.objects.filter(
                state=notification_state.SENDING, claimed_at__lte=now - CLAIM_TIMEOUT,
            ).count(),
            "notification_deliveries_in_review": NotificationDelivery.objects.filter(state=notification_state.REVIEW).count(),
            "cash_shifts_with_unreviewed_discrepancy": CashShift.objects.filter(
                closed_at__isnull=False, reviewed_at__isnull=True,
            ).exclude(closing_count=F("expected_count")).count(),
        }
        healthy = not any(integrity.values())
        self.stdout.write(json.dumps({"observed_at": now.isoformat(), "integrity_ok": healthy,
                                      "integrity": integrity, "queues": reports}, indent=2))
        if options["strict"] and not healthy:
            raise CommandError("SMCS integrity checks flagged mismatches. Review the aggregate counts.")
