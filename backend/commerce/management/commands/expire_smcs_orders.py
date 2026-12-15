from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError

from commerce.services import expire_due_orders, expired_holds_awaiting_payment


class Command(BaseCommand):
    help = "Cancel expired unpaid reservations after excluding unresolved payment attempts."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=500)

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit <= 0:
            raise CommandError("--limit must be positive.")
        try:
            expired = expire_due_orders(limit)
        except OperationalError:
            raise CommandError("Reservation expiry stopped because the database was unavailable. Retry after recovery.") from None
        self.stdout.write(self.style.SUCCESS(f"Expired reservations released: {expired}"))
        waiting = expired_holds_awaiting_payment()
        if waiting:
            # Never released here: payment review decides, then the order is cancelled and released.
            self.stdout.write(self.style.WARNING(f"Expired reservations left for payment review: {waiting}"))
