from django.core.management.base import CommandError

from woosync.client import WooError
from woosync.management.commands._worker_cmd import BoundedWooCommand
from woosync.sync import SyncBusy, SyncOff, run_sync


class Command(BoundedWooCommand):
    help = "Processes queued product sync jobs or pulls WooCommerce products cleanly."

    def add_arguments(self, parser):
        self.add_common_worker_args(parser)
        parser.add_argument(
            "--direction",
            choices=("pos", "woocommerce", "all"),
            default="all",
            help="Filter queued product job direction.",
        )
        parser.add_argument(
            "--pull",
            action="store_true",
            help="Also pull products/categories/tags from WooCommerce API.",
        )

    def handle(self, *args, **options):
        client = self._build_client()
        directions = {"pos", "woocommerce"} if options["direction"] == "all" else {options["direction"]}
        if options["pull"]:
            try:
                run = run_sync("scheduled", client=client, sync_type="products")
            except (SyncOff, SyncBusy) as exc:
                self.stdout.write(f"Product pull skipped: {exc}")
            except WooError as exc:
                raise CommandError(str(exc)) from exc
            else:
                self.stdout.write(f"Product pull {'OK' if run.ok else 'FAILED'}: {run.summary}")
                if not run.ok:
                    raise CommandError("Product catalog sync reported errors.")
        self._run_loop(
            client,
            options,
            directions=directions,
            event_types={"product"},
            poll_orders=False,
        )
