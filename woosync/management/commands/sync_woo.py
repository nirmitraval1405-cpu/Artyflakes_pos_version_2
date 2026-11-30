from django.core.management.base import CommandError
from django.utils import timezone

from woosync.client import WooError
from woosync.management.commands._worker_cmd import BoundedWooCommand
from woosync.stock_sync import run_worker_loop
from woosync.sync import SyncBusy, SyncOff, run_sync


class Command(BoundedWooCommand):
    help = "Runs a bounded WooCommerce order import and queued job pass cleanly."

    def add_arguments(self, parser):
        self.add_common_worker_args(parser, include_poll=False)
        parser.add_argument(
            "--max-pages",
            type=int,
            default=1,
            help="Maximum order pages (20 orders/page) to fetch.",
        )

    def handle(self, *args, **options):
        self._validate_bounds(options, include_poll=False)
        if options["max_pages"] < 1:
            raise CommandError("--max-pages must be at least 1.")
        self._install_signal_handlers()
        stamp = timezone.localtime().strftime("%Y-%m-%d %H:%M:%S")
        client = self._build_client()
        try:
            run = run_sync(
                "scheduled",
                client=client,
                sync_type="all",
                max_pages=options["max_pages"],
            )
        except (SyncOff, SyncBusy) as exc:
            self.stdout.write(f"{stamp} skipped: {exc}")
            return
        except WooError as exc:
            raise CommandError(f"{stamp} {exc}") from exc

        counts = run_worker_loop(
            client,
            directions={"pos", "woocommerce"},
            max_jobs=options["max_jobs"],
            max_seconds=options["max_seconds"],
            poll_orders=False,
            stop_requested=lambda: self._stopping,
        )
        self.stdout.write(
            f"{stamp} {'OK' if run.ok else 'FAILED'}: {run.summary} "
            f"(jobs={counts['processed']}, job_failed={counts['failed']}, reason={counts['stopped_reason']})"
        )
        if not run.ok:
            raise CommandError("The sync reported a problem.")
