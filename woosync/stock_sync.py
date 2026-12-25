import logging
import threading
import time
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import close_old_connections, transaction
from django.db.models import Q
from django.utils import timezone

from inventory.models import Product
from inventory.stock import with_stock

from .models import ProductSyncJob, SyncState, WooLink

log = logging.getLogger("woosync")

_worker_state_lock = threading.Lock()
_worker_running = False
_worker_requested = False
_worker_directions = set()
_worker_event_types = set()


def _woo_cfg(key, default):
    return (getattr(settings, "WOOSYNC", None) or {}).get(key, default)


def enable_mapped_stock_sync(product_id):
    """Enable outbound stock sync on a mapped WooLink when stock is updated in POS."""
    if not product_id:
        return 0
    return WooLink.objects.filter(
        product_id=product_id,
        sell_online=False,
        woo_product_id__isnull=False,
    ).filter(
        Q(woo_type="simple", woo_variation_id__isnull=True)
        | Q(woo_type="variable", woo_variation_id__isnull=False)
    ).update(sell_online=True)


def _enqueue_stock_after_commit(product_ids):
    try:
        enqueue_stock_sync_for_products(product_ids, dispatch=True)
    except Exception:
        log.exception("Failed to enqueue WooCommerce stock sync for products %s", sorted(product_ids))


def schedule_stock_sync(product_ids):
    """Queue stock sync after DB commit without blocking POS billing transactions."""
    product_ids = {int(product_id) for product_id in product_ids if product_id}
    if not product_ids:
        return
    transaction.on_commit(
        lambda ids=sorted(product_ids): _enqueue_stock_after_commit(ids),
        robust=True,
    )


def dispatch_stock_sync_for_products(product_ids):
    product_ids = {int(product_id) for product_id in product_ids if product_id}
    if not product_ids:
        return 0
    return enqueue_stock_sync_for_products(product_ids, dispatch=True)


def enqueue_stock_sync_for_products(product_ids, dispatch=True):
    product_ids = {int(product_id) for product_id in product_ids if product_id}
    if not product_ids:
        return 0

    queued_count = 0
    with transaction.atomic():
        mapped_links = list(WooLink.objects.filter(
            product_id__in=product_ids,
            sell_online=True,
            woo_product_id__isnull=False,
        ).filter(
            Q(woo_type="simple", woo_variation_id__isnull=True)
            | Q(woo_type="variable", woo_variation_id__isnull=False)
        ).select_related("product"))
        if not mapped_links:
            return 0
        stock_by_product = dict(
            with_stock(Product.objects.filter(pk__in=[link.product_id for link in mapped_links]))
            .values_list("pk", "stock")
        )
        state = SyncState.objects.filter(pk=1).only("holdback_units").first()
        holdback = state.holdback_units if state else 0
        now = timezone.now()
        for link in mapped_links:
            product = link.product
            quantity = None
            if product.track_stock:
                quantity = (
                    0 if not product.is_active
                    else max(0, int(stock_by_product.get(product.pk, 0)) - holdback)
                )
            key = f"pos-stock:{product.pk}"
            job, _ = ProductSyncJob.objects.get_or_create(
                idempotency_key=key,
                defaults={
                    "product_id": product.pk,
                    "woo_product_id": link.woo_product_id,
                    "woo_variation_id": link.woo_variation_id,
                    "stock_quantity": quantity,
                    "direction": "pos",
                    "event_type": "stock",
                    "payload": {"fields": ["stock"], "manage_stock": quantity is not None},
                },
            )
            job = ProductSyncJob.objects.select_for_update().get(pk=job.pk)
            job.product_id = product.pk
            job.woo_product_id = link.woo_product_id
            job.woo_variation_id = link.woo_variation_id
            job.stock_quantity = quantity
            job.direction = "pos"
            job.event_type = "stock"
            job.payload = {"fields": ["stock"], "manage_stock": quantity is not None}
            job.status = ProductSyncJob.Status.PENDING
            job.attempts = 0
            job.available_at = now
            job.locked_until = None
            job.locked_by = ""
            job.last_error = ""
            job.save(update_fields=[
                "product", "woo_product_id", "direction", "event_type", "payload",
                "woo_variation_id", "stock_quantity", "status", "attempts",
                "available_at", "locked_until", "locked_by", "last_error", "updated_at",
            ])
            WooLink.objects.filter(product_id=product.pk).update(
                sync_status="pending",
                sync_error="",
            )
            queued_count += 1

        if queued_count and dispatch and _woo_cfg("INLINE_WORKER", False):
            transaction.on_commit(dispatch_stock_sync, robust=True)
    return queued_count


def dispatch_stock_sync():
    return dispatch_product_sync(direction="pos", event_types={"stock"})


def dispatch_product_sync(direction="pos", event_types=None):
    """Opt-in inline worker only when WOOSYNC['INLINE_WORKER'] is True. Never blocks web requests otherwise."""
    if not _woo_cfg("INLINE_WORKER", False):
        return False
    if not SyncState.objects.filter(pk=1, is_enabled=True).exists():
        return False

    global _worker_running, _worker_requested
    requested_events = {"stock", "product"} if event_types is None else set(event_types)
    with _worker_state_lock:
        if direction is None:
            _worker_directions.update(("pos", "woocommerce"))
        else:
            _worker_directions.add(direction)
        _worker_event_types.update(requested_events)
        _worker_requested = True
        if _worker_running:
            return True
        _worker_running = True

    worker = threading.Thread(
        target=_run_product_sync_worker,
        name="woosync-product-sync",
        daemon=True,
    )
    try:
        worker.start()
        return True
    except Exception:
        with _worker_state_lock:
            _worker_running = False
            _worker_requested = False
        log.exception("Could not start the WooCommerce sync worker.")
        return False


def _run_product_sync_worker():
    global _worker_running, _worker_requested
    try:
        while True:
            with _worker_state_lock:
                directions = set(_worker_directions)
                _worker_directions.clear()
                event_types = set(_worker_event_types)
                _worker_event_types.clear()
                _worker_requested = False

            close_old_connections()
            try:
                from .client import WooClient

                client = WooClient()
                run_worker_loop(
                    client,
                    directions or {"pos"},
                    max_jobs=_woo_cfg("WORKER_MAX_JOBS", 25),
                    max_seconds=_woo_cfg("WORKER_MAX_SECONDS", 45.0),
                    event_types=event_types or {"stock"},
                    poll_orders=False,
                )
            except Exception:
                log.exception("Automatic WooCommerce stock synchronization failed.")
            finally:
                close_old_connections()

            with _worker_state_lock:
                if _worker_requested:
                    continue
                _worker_running = False
                return
    except Exception:
        log.exception("The WooCommerce sync worker stopped unexpectedly.")
        with _worker_state_lock:
            _worker_running = False


def _acquire_worker_lease(lease_seconds=None):
    lease_seconds = lease_seconds or _woo_cfg("JOB_LEASE_SECONDS", 120)
    state, _ = SyncState.objects.get_or_create(pk=1)
    now = timezone.now()
    token = uuid.uuid4().hex
    acquired = SyncState.objects.filter(
        pk=state.pk,
        is_enabled=True,
        is_paused=False,
    ).filter(
        Q(circuit_open_until__isnull=True) | Q(circuit_open_until__lte=now),
    ).filter(
        Q(stock_worker_lock_until__isnull=True) | Q(stock_worker_lock_until__lte=now),
    ).update(
        stock_worker_lock_until=now + timedelta(seconds=lease_seconds),
        stock_worker_token=token,
    )
    return token if acquired else None


def _renew_worker_lease(token, lease_seconds=None):
    lease_seconds = lease_seconds or _woo_cfg("JOB_LEASE_SECONDS", 120)
    return SyncState.objects.filter(pk=1, stock_worker_token=token).update(
        stock_worker_lock_until=timezone.now() + timedelta(seconds=lease_seconds)
    ) == 1


def _release_worker_lease(token):
    SyncState.objects.filter(pk=1, stock_worker_token=token).update(
        stock_worker_lock_until=None,
        stock_worker_token=None,
    )


def run_worker_loop(
    client,
    directions=None,
    job_ids=None,
    *,
    max_jobs=None,
    max_seconds=None,
    event_types=None,
    poll_orders=False,
    stop_requested=None,
):
    """Run a bounded worker pass over stock/product queues without polling orders unless requested."""
    from .products import process_product_jobs, process_stock_jobs
    from .sync import poll_orders_if_due

    directions = set(directions or {"pos", "woocommerce"})
    event_types = set(event_types) if event_types is not None else {"stock", "product"}
    max_jobs = max(1, int(max_jobs if max_jobs is not None else _woo_cfg("WORKER_MAX_JOBS", 25)))
    max_seconds = max(1.0, float(max_seconds if max_seconds is not None else _woo_cfg("WORKER_MAX_SECONDS", 45.0)))
    lease_seconds = max(15, int(_woo_cfg("JOB_LEASE_SECONDS", 120)))

    lease = _acquire_worker_lease(lease_seconds=lease_seconds)
    if lease is None:
        return {"processed": 0, "failed": 0, "stopped_reason": "busy"}

    started = time.monotonic()
    totals = {"processed": 0, "failed": 0, "stopped_reason": "drained"}
    orders_checked = not poll_orders
    try:
        while True:
            if stop_requested and stop_requested():
                totals["stopped_reason"] = "interrupted"
                break
            if totals["processed"] >= max_jobs:
                totals["stopped_reason"] = "max_jobs"
                break
            if time.monotonic() - started >= max_seconds:
                totals["stopped_reason"] = "max_seconds"
                break

            remaining = max_jobs - totals["processed"]
            pass_processed = 0

            if "pos" in directions and "stock" in event_types:
                counts = process_stock_jobs(
                    client,
                    limit=remaining,
                    job_ids=job_ids,
                    worker_id=str(lease),
                )
                totals["processed"] += counts["processed"]
                totals["failed"] += counts["failed"]
                pass_processed += counts["processed"]
                if pass_processed:
                    if not _renew_worker_lease(lease, lease_seconds=lease_seconds):
                        totals["stopped_reason"] = "lease_lost"
                        break
                    continue

            if not orders_checked:
                state = SyncState.objects.filter(pk=1).only("dry_run").first()
                if state and not state.dry_run:
                    poll_orders_if_due(client)
                orders_checked = True

            remaining = max_jobs - totals["processed"]
            if remaining > 0 and "pos" in directions and "product" in event_types:
                counts = process_product_jobs(
                    client,
                    limit=min(1, remaining),
                    direction="pos",
                    job_ids=job_ids,
                    worker_id=str(lease),
                )
                totals["processed"] += counts["processed"]
                totals["failed"] += counts["failed"]
                pass_processed += counts["processed"]

            remaining = max_jobs - totals["processed"]
            if remaining > 0 and "woocommerce" in directions and "product" in event_types:
                counts = process_product_jobs(
                    client,
                    limit=min(1, remaining),
                    direction="woocommerce",
                    job_ids=job_ids,
                    worker_id=str(lease),
                )
                totals["processed"] += counts["processed"]
                totals["failed"] += counts["failed"]
                pass_processed += counts["processed"]

            if not pass_processed:
                totals["stopped_reason"] = "drained"
                break
            if not _renew_worker_lease(lease, lease_seconds=lease_seconds):
                totals["stopped_reason"] = "lease_lost"
                break
    finally:
        _release_worker_lease(lease)
    return totals
