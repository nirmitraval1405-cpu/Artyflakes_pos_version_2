from woosync.management.commands._worker_cmd import BoundedWooCommand


class Command(BoundedWooCommand):
    help = "Synchronizes queued POS stock changes to WooCommerce within bounded limits."

    def add_arguments(self, parser):
        self.add_common_worker_args(parser)

    def handle(self, *args, **options):
        client = self._build_client()
        self._run_loop(
            client,
            options,
            directions={"pos"},
            event_types={"stock"},
            poll_orders=False,
        )
