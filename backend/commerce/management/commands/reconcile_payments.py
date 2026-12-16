import time

from django.core.management.base import BaseCommand, CommandError

from commerce.payment_jobs import drain, enabled_providers, resume


class Command(BaseCommand):
    help = "Run due payment status checks and refund retries (simulator in development, ABA PayWay when configured)."

    def add_arguments(self, parser):
        parser.add_argument("--limit", type=int, default=50)
        parser.add_argument("--resume", type=int, help="Recheck one REVIEW job with its original provider reference.")
        parser.add_argument(
            "--watch", type=int, metavar="SECONDS",
            help="Keep running, checking due jobs every SECONDS (5 to 300) until stopped. For a worker process.",
        )

    def handle(self, *args, **options):
        if not 1 <= options["limit"] <= 500:
            raise CommandError("Choose a limit from 1 to 500.")
        if options["watch"] is not None and not 5 <= options["watch"] <= 300:
            raise CommandError("Choose a watch interval from 5 to 300 seconds.")
        if not enabled_providers():
            raise CommandError(
                "No enabled payment adapter. Simulation needs development or test settings; PayWay needs its settings.",
            )
        if options["resume"] is not None:
            if not resume(options["resume"]):
                raise CommandError("Select a verification or refund job awaiting review.")
            self.stdout.write("Requeued the existing job. Check its status in Admin > Payments.")
            return
        while True:
            count = drain(options["limit"])
            self.stdout.write(f"Payment jobs processed: {count}")
            if options["watch"] is None:
                return
            time.sleep(options["watch"])
