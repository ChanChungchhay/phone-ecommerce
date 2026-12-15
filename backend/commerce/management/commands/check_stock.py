import json

from django.core.management.base import BaseCommand, CommandError

from commerce.stock import reconcile


class Command(BaseCommand):
    help = "Reconcile stock balances with device records, open orders and the stock ledger (read-only)."

    def add_arguments(self, parser):
        parser.add_argument("--full", action="store_true", help="Also check that every ledger entry starts where the last ended.")
        parser.add_argument("--json", action="store_true", help="Print the problems as JSON.")

    def handle(self, *args, **options):
        problems = reconcile(full=options["full"])
        if options["json"]:
            self.stdout.write(json.dumps(problems, indent=2, default=str))
        for problem in problems if not options["json"] else ():
            self.stdout.write(
                f"{problem['sku']} @ {problem['location']}: {problem['message']} "
                f"Expected {problem['expected']}, recorded {problem['recorded']}.",
            )
        if problems:
            raise CommandError(f"{len(problems)} stock problem(s) found.")
        self.stdout.write(self.style.SUCCESS("Stock reconciles: balances match devices, open orders and the ledger."))
