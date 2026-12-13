from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError

from operations.notifications import State, deliver_queued_notifications


class Command(BaseCommand):
    help = "Dispatch pending SMCS email and Telegram order notifications."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 500:
            raise CommandError("--limit must be between 1 and 500.")
        try:
            counts = deliver_queued_notifications(limit)
        except OperationalError:
            raise CommandError("Notification dispatch stopped because the database was unavailable. Retry after recovery.") from None
        for state in [State.DELIVERED, State.RETRY, State.REVIEW, State.FAILED, State.SUPPRESSED]:
            self.stdout.write(f"{state.lower()}: {counts[state]}")
