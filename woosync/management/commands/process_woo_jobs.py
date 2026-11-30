from woosync.management.commands._worker_cmd import BoundedWooCommand


class Command(BoundedWooCommand):
    help = "Processes queued WooCommerce sync jobs cleanly with strict job and time bounds."

    def add_arguments(self, parser):
        self.add_common_worker_args(parser)
        parser.add_argument("--job-id", type=int, help="Process only this queued job ID.")
        parser.add_argument(
            "--direction",
            choices=("pos", "woocommerce", "all"),
            default="all",
            help="Filter queue direction.",
        )
        parser.add_argument(
            "--event-type",
            choices=("stock", "product", "all"),
            default="all",
            help="Filter job type.",
        )
        parser.add_argument(
            "--poll-orders",
            action="store_true",
            help="Also poll website orders if due (disabled by default to keep job queues isolated).",
        )

    def handle(self, *args, **options):
        client = self._build_client()
        directions = {"pos", "woocommerce"} if options["direction"] == "all" else {options["direction"]}
        event_types = {"stock", "product"} if options["event_type"] == "all" else {options["event_type"]}
        job_ids = [options["job_id"]] if options["job_id"] else None
        self._run_loop(
            client,
            options,
            directions=directions,
            event_types=event_types,
            job_ids=job_ids,
            poll_orders=options["poll_orders"],
        )
