import logging
import signal
import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from woosync.client import WooClient, WooError
from woosync.models import SyncState
from woosync.stock_sync import run_worker_loop

log = logging.getLogger("woosync")


class BoundedWooCommand(BaseCommand):
    """Shared bounded worker base supporting --once, limits, logging, and clean signal shutdown."""

    def add_common_worker_args(self, parser, include_poll=True):
        cfg = getattr(settings, "WOOSYNC", None) or {}
        parser.add_argument(
            "--once",
            action="store_true",
            help="Process a single bounded batch/pass and exit cleanly.",
        )
        parser.add_argument(
            "--max-jobs",
            type=int,
            default=cfg.get("WORKER_MAX_JOBS", 25),
            help="Maximum number of jobs to process per execution.",
        )
        parser.add_argument(
            "--max-seconds",
            type=float,
            default=cfg.get("WORKER_MAX_SECONDS", 45.0),
            help="Maximum execution time in seconds per pass.",
        )
        if include_poll:
            parser.add_argument(
                "--poll-interval",
                type=float,
                default=5.0,
                help="Seconds to sleep between passes when not using --once.",
            )

    def _install_signal_handlers(self):
        self._stopping = False

        def _handle_signal(signum, frame):
            self._stopping = True
            log.info("Received signal %s; shutting down WooSync worker gracefully.", signum)

        for sig_name in ("SIGINT", "SIGTERM"):
            sig = getattr(signal, sig_name, None)
            if sig is not None:
                try:
                    signal.signal(sig, _handle_signal)
                except ValueError:
                    pass

    def _validate_bounds(self, options, include_poll=True):
        if options["max_jobs"] < 1:
            raise CommandError("--max-jobs must be at least 1.")
        if options["max_seconds"] <= 0:
            raise CommandError("--max-seconds must be greater than zero.")
        if include_poll and options.get("poll_interval", 1.0) <= 0:
            raise CommandError("--poll-interval must be greater than zero.")

    def _build_client(self):
        try:
            return WooClient()
        except WooError as exc:
            raise CommandError(str(exc)) from exc

    def _run_loop(self, client, options, *, directions, event_types, job_ids=None, poll_orders=False):
        self._validate_bounds(options)
        self._install_signal_handlers()
        started = time.monotonic()
        while True:
            if not SyncState.objects.filter(pk=1, is_enabled=True).exists():
                if options["once"] or self._stopping:
                    self.stdout.write("Website sync is switched off; nothing processed.")
                    return {"processed": 0, "failed": 0, "stopped_reason": "disabled"}
                time.sleep(options["poll_interval"])
                continue

            elapsed = time.monotonic() - started
            remaining_seconds = max(0.5, options["max_seconds"] - elapsed) if options["once"] else options["max_seconds"]
            counts = run_worker_loop(
                client,
                directions=directions,
                job_ids=job_ids,
                max_jobs=options["max_jobs"],
                max_seconds=remaining_seconds,
                event_types=event_types,
                poll_orders=poll_orders,
                stop_requested=lambda: self._stopping,
            )
            self.stdout.write(
                f"Processed {counts['processed']} job(s), {counts['failed']} failed "
                f"(reason={counts['stopped_reason']})."
            )
            if options["once"] or self._stopping:
                return counts
            time.sleep(options["poll_interval"])
