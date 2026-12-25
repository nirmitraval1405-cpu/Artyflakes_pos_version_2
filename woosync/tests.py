import io
import json
import socket
import threading
import uuid
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch
from urllib import error

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from inventory.models import Product, StockMovement
from pos.services import create_sale
from woosync.client import WooClient, WooError
from woosync.models import (
    ProductSyncAttempt,
    ProductSyncJob,
    SyncState,
    WebOrder,
    WooLink,
    WooRequestHour,
)
from woosync.products import (
    enqueue_product_job,
    enqueue_webhook_job,
    process_product_jobs,
    process_stock_jobs,
)
from woosync.stock_sync import (
    _acquire_worker_lease,
    dispatch_product_sync,
    enqueue_stock_sync_for_products,
    run_worker_loop,
)
from woosync.sync import apply_order, import_orders


class FakeWooClient:
    """In-memory mock of WooClient capturing calls and checking transaction state."""

    def __init__(self, *, fail_ids=None, non_retryable_ids=None, orders=None, on_call=None):
        self.calls = []
        self.in_atomic_during_call = []
        self.last_http_status = 200
        self.last_duration = 0.05
        self.last_request = None
        self.fail_ids = set(fail_ids or ())
        self.non_retryable_ids = set(non_retryable_ids or ())
        self.orders = list(orders or [])
        self.on_call = on_call

    def _record_tx(self):
        self.in_atomic_during_call.append(connection.in_atomic_block)

    def get_page(self, path, params=None):
        self._record_tx()
        self.calls.append(("GET", path, params))
        if self.on_call:
            self.on_call("GET", path, params)
        if path == "orders":
            return self.orders, {"X-WP-TotalPages": "1"}
        if path.startswith("products/"):
            pid = int(path.split("/")[1])
            return {
                "id": pid,
                "type": "simple",
                "name": "Remote Product",
                "sku": f"ART-{pid}",
                "regular_price": "100.00",
                "sale_price": "",
                "status": "publish",
                "manage_stock": True,
                "stock_quantity": 5,
                "stock_status": "instock",
                "date_modified_gmt": "2026-11-29T10:00:00",
            }, {}
        return [], {}

    def get_all(self, path, params=None):
        data, _ = self.get_page(path, params)
        return data

    def put(self, path, body):
        self._record_tx()
        self.calls.append(("PUT", path, body))
        if self.on_call:
            self.on_call("PUT", path, body)
        pid = int(path.split("/")[-1])
        if pid in self.non_retryable_ids:
            raise WooError("Bad product", endpoint=f"PUT /{path}", status_code=404, retryable=False)
        if pid in self.fail_ids:
            raise WooError("Timeout", endpoint=f"PUT /{path}", status_code=503, retryable=True)
        resp = {
            "id": pid,
            "type": "simple",
            "name": body.get("name", "Synced Product"),
            "sku": body.get("sku", f"ART-{pid}"),
            "regular_price": body.get("regular_price", "100.00"),
            "sale_price": body.get("sale_price", ""),
            "status": body.get("status", "publish"),
            "manage_stock": body.get("manage_stock", True),
            "stock_status": "instock",
            "date_modified_gmt": "2026-11-29T10:05:00",
        }
        if "stock_quantity" in body:
            resp["stock_quantity"] = body["stock_quantity"]
        return resp

    def post(self, path, body):
        self._record_tx()
        self.calls.append(("POST", path, body))
        if self.on_call:
            self.on_call("POST", path, body)
        if path.endswith("/batch"):
            updates = []
            for row in body.get("update", []):
                wid = row["id"]
                if wid in self.non_retryable_ids:
                    updates.append(
                        {"id": wid, "error": {"code": "invalid", "message": "Invalid ID", "data": {"status": 400}}}
                    )
                elif wid in self.fail_ids:
                    raise WooError("Gateway timeout", endpoint=f"POST /{path}", status_code=504, retryable=True)
                else:
                    item = {"id": wid, "manage_stock": row["manage_stock"], "stock_status": "instock"}
                    if "stock_quantity" in row:
                        item["stock_quantity"] = row["stock_quantity"]
                    updates.append(item)
            return {"update": updates}
        return {"id": 9999, "name": body.get("name", ""), "type": "simple"}


def _base_woosync(**overrides):
    cfg = {
        "URL": "https://example.com",
        "KEY": "ck_test",
        "SECRET": "cs_test",
        "TIMEOUT": 5,
        "API_RETRIES": 2,
        "THROTTLE_SECONDS": 0.0,
        "WORKER_BATCH_SIZE": 10,
        "WORKER_MAX_JOBS": 25,
        "WORKER_MAX_SECONDS": 30.0,
        "JOB_RETRY_DELAY": 10,
        "JOB_LEASE_SECONDS": 120,
        "CIRCUIT_FAILURE_THRESHOLD": 3,
        "CIRCUIT_OPEN_SECONDS": 300,
        "INLINE_WORKER": False,
        "WORKER_TOKEN": "secret-worker-token",
        "QUERY_AUTH": False,
        "WEBHOOK_SECRET": "",
    }
    cfg.update(overrides)
    return cfg


@override_settings(WOOSYNC=_base_woosync())
class WooSyncQueueAndPosTests(TransactionTestCase):
    def setUp(self):
        User = get_user_model()
        self.user = User.objects.create_user(username="cashier_test", password="x", role="admin")
        self.state = SyncState.load()
        self.state.is_enabled = True
        self.state.holdback_units = 2
        self.state.save()
        self.product = Product.objects.create(
            code="ART-TEST-1",
            name="Resin Kit",
            sale_price=Decimal("200.00"),
            mrp=Decimal("250.00"),
            track_stock=True,
        )
        StockMovement.objects.create(
            product=self.product,
            quantity=Decimal("10.000"),
            movement_type=StockMovement.Type.OPENING,
        )
        self.link = WooLink.objects.create(
            product=self.product,
            sell_online=True,
            woo_product_id=101,
            woo_type="simple",
        )
        ProductSyncJob.objects.all().delete()

    def test_stock_movement_creates_job_without_threads_or_failures_when_woo_down(self):
        SyncState.objects.filter(pk=1).update(
            circuit_open_until=timezone.now() + timedelta(minutes=10),
            circuit_reason="outage",
        )
        with patch("woosync.stock_sync.threading.Thread") as thread_cls:
            res = create_sale(
                self.user,
                {
                    "items": [{"product_id": self.product.pk, "quantity": "3", "discount": {"type": "none"}}],
                    "payments": [{"method": "cash", "amount": "600.00"}],
                },
            )
            self.assertEqual(res["total"], "600.00")
            thread_cls.assert_not_called()

        job = ProductSyncJob.objects.get(product=self.product, event_type="stock")
        # 10 opening - 3 sold - 2 holdback = 5
        self.assertEqual(job.stock_quantity, Decimal("5.000"))
        self.assertEqual(job.status, ProductSyncJob.Status.PENDING)

    def test_duplicate_job_prevention_and_repeat_product_edits(self):
        job1, created1 = enqueue_product_job(self.product, "updated", ["name"])
        job2, created2 = enqueue_product_job(self.product, "updated", ["sale_price"])
        self.assertTrue(created1)
        self.assertFalse(created2)
        self.assertEqual(job1.pk, job2.pk)
        self.assertEqual(set(job2.payload["fields"]), {"name", "sale_price"})

        # After first job completes, repeat edit to same field MUST create a fresh job
        ProductSyncJob.objects.filter(pk=job2.pk).update(status=ProductSyncJob.Status.DONE)
        job3, created3 = enqueue_product_job(self.product, "updated", ["name"])
        self.assertTrue(created3)
        self.assertNotEqual(job3.pk, job2.pk)
        self.assertEqual(job3.status, ProductSyncJob.Status.PENDING)

        # Webhook delivery deduplication
        wh1, wh_c1 = enqueue_webhook_job(555, "updated", {"id": 555}, "deliv-abc")
        wh2, wh_c2 = enqueue_webhook_job(555, "updated", {"id": 555}, "deliv-abc")
        self.assertTrue(wh_c1)
        self.assertFalse(wh_c2)
        self.assertEqual(wh1.pk, wh2.pk)

    def test_transaction_safety_no_atomic_block_open_during_http(self):
        enqueue_product_job(self.product, "updated", ["name"])
        client = FakeWooClient()
        res = process_product_jobs(client, limit=5, direction="pos")
        self.assertEqual(res["processed"], 1)
        self.assertEqual(res["failed"], 0)
        self.assertTrue(client.in_atomic_during_call)
        self.assertTrue(all(in_tx is False for in_tx in client.in_atomic_during_call))

    def test_order_import_reconciles_and_restores_stock_without_outbound_loop(self):
        self.link.last_pushed_qty = 8
        self.link.save(update_fields=["last_pushed_qty"])
        self.state.orders_since = timezone.now() - timedelta(hours=1)
        self.state.save(update_fields=["orders_since"])

        now_utc = timezone.now().astimezone(timezone.utc) if hasattr(timezone, "utc") else timezone.now()
        order_payload = {
            "id": 7001,
            "number": "7001",
            "status": "processing",
            "date_created_gmt": (timezone.now() - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%S"),
            "date_modified_gmt": (timezone.now() - timedelta(minutes=4)).strftime("%Y-%m-%dT%H:%M:%S"),
            "currency": "INR",
            "discount_total": "0.00",
            "shipping_total": "0.00",
            "total_tax": "0.00",
            "total": "400.00",
            "billing": {"first_name": "Asha", "email": "asha@example.com", "phone": "9999999999"},
            "shipping": {},
            "line_items": [
                {
                    "id": 11,
                    "product_id": 101,
                    "variation_id": 0,
                    "name": "Resin Kit",
                    "sku": "ART-TEST-1",
                    "quantity": 2,
                    "price": "200.00",
                    "subtotal": "400.00",
                    "total": "400.00",
                    "total_tax": "0.00",
                }
            ],
        }
        client = FakeWooClient(orders=[order_payload])
        stats = {"orders_seen": 0, "orders_new": 0, "orders_updated": 0, "orders_failed": 0, "orders_skipped": 0, "errors": []}
        import_orders(client, self.state, stats)
        self.assertEqual(stats["orders_new"], 1)
        self.assertEqual(
            StockMovement.objects.filter(product=self.product, reference="WC-7001").count(),
            1,
        )
        # Source.WOOCOMMERCE must NOT enqueue outbound stock sync jobs
        self.assertFalse(ProductSyncJob.objects.filter(product=self.product, event_type="stock").exists())

        # Cancel order restores stock
        order_payload["status"] = "cancelled"
        apply_order(order_payload)
        order = WebOrder.objects.get(woo_id=7001)
        self.assertEqual(order.items.first().applied_qty, Decimal("0.000"))
        self.assertEqual(
            StockMovement.objects.filter(product=self.product, reference="WC-7001").count(),
            2,
        )


@override_settings(WOOSYNC=_base_woosync())
class WooSyncWorkerSafetyTests(TestCase):
    def setUp(self):
        self.state = SyncState.load()
        self.state.is_enabled = True
        self.state.save()
        self.products = []
        for idx in range(1, 5):
            p = Product.objects.create(code=f"SKU-{idx}", name=f"Item {idx}", sale_price=Decimal("50.00"))
            StockMovement.objects.create(product=p, quantity=Decimal("5.000"), movement_type=StockMovement.Type.OPENING)
            WooLink.objects.create(product=p, sell_online=True, woo_product_id=500 + idx, woo_type="simple")
            self.products.append(p)
        ProductSyncJob.objects.all().delete()

    def test_multiple_worker_lease_protection_and_expired_job_recovery(self):
        SyncState.objects.filter(pk=1).update(
            stock_worker_lock_until=timezone.now() + timedelta(minutes=2),
            stock_worker_token=uuid.uuid4(),
        )
        self.assertIsNone(_acquire_worker_lease())
        res = run_worker_loop(FakeWooClient(), max_jobs=10, max_seconds=10)
        self.assertEqual(res["stopped_reason"], "busy")

        # Release SyncState lease and create an expired PROCESSING job
        SyncState.objects.filter(pk=1).update(stock_worker_lock_until=None, stock_worker_token=None)
        enqueue_stock_sync_for_products([self.products[0].pk], dispatch=False)
        job = ProductSyncJob.objects.get(product=self.products[0], event_type="stock")
        job.status = ProductSyncJob.Status.PROCESSING
        job.locked_by = "crashed-worker"
        job.locked_until = timezone.now() - timedelta(seconds=30)
        job.save(update_fields=["status", "locked_by", "locked_until"])

        client = FakeWooClient()
        res = process_stock_jobs(client, limit=5, worker_id="worker-2")
        self.assertEqual(res["processed"], 1)
        self.assertEqual(res["failed"], 0)
        job.refresh_from_db()
        self.assertEqual(job.status, ProductSyncJob.Status.DONE)
        self.assertEqual(job.locked_by, "")
        self.assertIsNone(job.locked_until)

    def test_failed_and_retryable_jobs_do_not_block_queue(self):
        enqueue_stock_sync_for_products([p.pk for p in self.products[:3]], dispatch=False)
        # 501 = non-retryable 400 error, 502 = retryable 504 timeout -> switch batch size to 1 so each item runs cleanly
        SyncState.objects.filter(pk=1).update(stock_batch_size=1)
        client = FakeWooClient(non_retryable_ids={501}, fail_ids={502})

        res = run_worker_loop(client, directions={"pos"}, event_types={"stock"}, max_jobs=10, max_seconds=10)
        self.assertEqual(res["processed"], 3)
        self.assertEqual(res["failed"], 2)

        j1 = ProductSyncJob.objects.get(product=self.products[0], event_type="stock")
        j2 = ProductSyncJob.objects.get(product=self.products[1], event_type="stock")
        j3 = ProductSyncJob.objects.get(product=self.products[2], event_type="stock")
        self.assertEqual(j1.status, ProductSyncJob.Status.FAILED)   # 400 -> terminal
        self.assertEqual(j2.status, ProductSyncJob.Status.PENDING)  # 504 -> retry with backoff
        self.assertGreater(j2.available_at, timezone.now())
        self.assertEqual(j3.status, ProductSyncJob.Status.DONE)     # unaffected queue item succeeded

    def test_worker_limits_and_no_order_polling_on_stock(self):
        enqueue_stock_sync_for_products([p.pk for p in self.products], dispatch=False)
        SyncState.objects.filter(pk=1).update(stock_batch_size=1, orders_last_polled_at=None)
        client = FakeWooClient()

        res = run_worker_loop(client, directions={"pos"}, event_types={"stock"}, max_jobs=2, max_seconds=10, poll_orders=False)
        self.assertEqual(res["processed"], 2)
        self.assertEqual(res["stopped_reason"], "max_jobs")
        self.assertFalse(any(path == "orders" for _, path, _ in client.calls))

        # max_seconds cap stops loop cleanly without brittle call counts
        enqueue_stock_sync_for_products([p.pk for p in self.products], dispatch=False)
        ticks = iter([0.0, 0.0, 2.0, 2.0, 2.0, 2.0, 2.0])
        with patch("woosync.stock_sync.time.monotonic", side_effect=lambda: next(ticks, 2.0)):
            res2 = run_worker_loop(FakeWooClient(), directions={"pos"}, event_types={"stock"}, max_jobs=10, max_seconds=1.0)
        self.assertEqual(res2["stopped_reason"], "max_seconds")

    def test_dry_run_does_not_busy_loop(self):
        enqueue_stock_sync_for_products([self.products[0].pk], dispatch=False)
        SyncState.objects.filter(pk=1).update(dry_run=True)
        res = run_worker_loop(FakeWooClient(), directions={"pos"}, event_types={"stock"}, max_jobs=10, max_seconds=5)
        self.assertEqual(res["processed"], 0)
        self.assertEqual(res["stopped_reason"], "drained")
        self.assertEqual(ProductSyncAttempt.objects.filter(dry_run=True).count(), 1)

    def test_dispatch_disabled_by_default_and_client_retries_and_timeouts(self):
        self.assertFalse(dispatch_product_sync("pos"))

        client = WooClient(url="https://example.com", key="k", secret="s", timeout=2, retries=2, throttle_seconds=0.0)
        attempts = {"n": 0}

        def fake_urlopen(req, timeout=None):
            attempts["n"] += 1
            if attempts["n"] < 2:
                raise socket.timeout("timed out")
            raise error.HTTPError(req.full_url, 404, "Not Found", {}, io.BytesIO(b"{}"))

        with patch("woosync.client.request.urlopen", side_effect=fake_urlopen), patch("woosync.client.time.sleep"):
            with self.assertRaises(WooError) as ctx:
                client.get_page("products/1")
        self.assertEqual(attempts["n"], 2)
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertFalse(ctx.exception.retryable)

        # Circuit opens only after threshold consecutive failures (3)
        state = SyncState.load()
        self.assertIsNone(state.circuit_open_until)
        with patch("woosync.client.request.urlopen", side_effect=socket.timeout("timed out")), patch("woosync.client.time.sleep"):
            for _ in range(2):
                with self.assertRaises(WooError):
                    client.post("products/batch", {"update": []})
        state.refresh_from_db()
        self.assertIsNotNone(state.circuit_open_until)
        self.assertGreaterEqual(WooRequestHour.objects.count(), 1)


@override_settings(WOOSYNC=_base_woosync())
class WooSyncCommandsAndEndpointTests(TestCase):
    def setUp(self):
        self.state = SyncState.load()
        self.state.is_enabled = True
        self.state.save()
        self.product = Product.objects.create(code="CMD-1", name="Cmd Item", sale_price=Decimal("90.00"))
        StockMovement.objects.create(product=self.product, quantity=Decimal("4.000"), movement_type=StockMovement.Type.OPENING)
        WooLink.objects.create(product=self.product, sell_online=True, woo_product_id=801, woo_type="simple")
        ProductSyncJob.objects.all().delete()

    def test_management_commands_once_exit_cleanly(self):
        enqueue_stock_sync_for_products([self.product.pk], dispatch=False)
        enqueue_product_job(self.product, "updated", ["name"])

        fake = FakeWooClient()
        out = io.StringIO()
        with patch("woosync.management.commands._worker_cmd.WooClient", return_value=fake):
            call_command("sync_woo_stock", "--once", "--max-jobs", "5", "--max-seconds", "10", stdout=out)
            call_command("sync_woo_products", "--once", "--max-jobs", "5", "--max-seconds", "10", stdout=out)
            call_command("sync_woo_orders", "--once", "--max-pages", "1", "--max-seconds", "10", "--force", stdout=out)
            call_command("process_woo_jobs", "--once", "--max-jobs", "5", "--max-seconds", "10", stdout=out)
            call_command("sync_woo", "--once", "--max-jobs", "5", "--max-seconds", "10", "--max-pages", "1", stdout=out)

        self.assertEqual(
            ProductSyncJob.objects.filter(status=ProductSyncJob.Status.PENDING).count(),
            0,
        )

    def test_worker_http_endpoint_auth_and_execution(self):
        url = reverse("woosync:worker_run")
        bad = self.client.post(url, data=json.dumps({"mode": "stock"}), content_type="application/json")
        self.assertEqual(bad.status_code, 401)

        enqueue_stock_sync_for_products([self.product.pk], dispatch=False)
        fake = FakeWooClient()
        with patch("woosync.views.WooClient", return_value=fake):
            ok = self.client.post(
                url,
                data=json.dumps({"mode": "stock", "max_jobs": 5, "max_seconds": 10}),
                content_type="application/json",
                HTTP_X_WOOSYNC_TOKEN="secret-worker-token",
            )
        self.assertEqual(ok.status_code, 200)
        payload = ok.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["jobs"]["processed"], 1)

    def test_stock_update_dispatches_only_when_inline_worker_enabled(self):
        with self.captureOnCommitCallbacks(execute=True):
            with patch("woosync.stock_sync.dispatch_stock_sync") as mock_dispatch:
                StockMovement.objects.create(
                    product=self.product,
                    quantity=Decimal("2.000"),
                    movement_type=StockMovement.Type.ADJUSTMENT,
                )
        self.assertEqual(mock_dispatch.call_count, 0)
        self.assertEqual(
            ProductSyncJob.objects.filter(
                product=self.product, event_type="stock", status=ProductSyncJob.Status.PENDING
            ).count(),
            1,
        )

        enabled_cfg = {**_base_woosync(), "INLINE_WORKER": True}
        with override_settings(WOOSYNC=enabled_cfg):
            with self.captureOnCommitCallbacks(execute=True):
                with patch("woosync.stock_sync.dispatch_stock_sync") as mock_dispatch:
                    StockMovement.objects.create(
                        product=self.product,
                        quantity=Decimal("1.000"),
                        movement_type=StockMovement.Type.ADJUSTMENT,
                    )
        self.assertEqual(mock_dispatch.call_count, 1)
        job = ProductSyncJob.objects.get(product=self.product, event_type="stock")
        self.assertEqual(job.stock_quantity, Decimal("7"))
