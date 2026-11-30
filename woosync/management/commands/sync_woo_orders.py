import time

from django.core.management.base import CommandError
from django.utils import timezone

from woosync.client import WooError
from woosync.management.commands._worker_cmd import BoundedWooCommand
from woosync.sync import SyncBusy, SyncOff, run_sync


class Command(BoundedWooCommand):
    help = "Imports WooCommerce orders and reconciles POS stock cleanly."

    def add_arguments(self, parser):
        self.add_common_worker_args(parser)
        parser.add_argument(
            "--max-pages",
            type=int,
            default=1,
            help="Maximum order pages (20 orders/page) to fetch per pass.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            help="Poll immediately even if ORDER_POLL_INTERVAL has not elapsed.",
        )

    def handle(self, *args, **options):
        self._validate_bounds(options)
        if options["max_pages"] < 1:
            raise CommandError("--max-pages must be at least 1.")
        self._install_signal_handlers()
        client = self._build_client()
        started = time.monotonic()

        while True:
            stamp = timezone.localtime().strftime("%Y-%m-%d %H:%M:%S")
            try:
                run = run_sync(
                    "scheduled",
                    client=client,
                    sync_type="orders",
                    max_pages=options["max_pages"],
                    force_orders=options["force"],
                )
            except (SyncOff, SyncBusy) as exc:
                self.stdout.write(f"{stamp} skipped: {exc}")
            except WooError as exc:
                raise CommandError(f"{stamp} {exc}") from exc
            else:
                self.stdout.write(f"{stamp} {'OK' if run.ok else 'FAILED'}: {run.summary}")
                if not run.ok:
                    raise CommandError("Order sync reported a problem.")
            if options["once"] or self._stopping:
                return
            if time.monotonic() - started >= options["max_seconds"]:
                return
            time.sleep(options["poll_interval"])
