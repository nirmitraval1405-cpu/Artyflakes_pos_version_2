# Implementation Report — POS + WooCommerce Sync Optimization & GoDaddy Readiness

## 1. Issues Found
Detailed line-by-line findings are recorded in `WOOSYNC_AUDIT.md`. Confirmed issues included:
- **Critical:** In-request `threading.Thread(..., daemon=True)` spawning on every POS sale, stock edit, product edit, and `/woo/` action (`woosync/stock_sync.py`), competing across Passenger processes and getting killed on worker recycle.
- **Critical:** Open `transaction.atomic()` + `select_for_update()` row locks held across blocking 20-second WooCommerce HTTP calls inside `process_product_jobs()` (`woosync/products.py`).
- **Critical:** Order polling (`poll_orders_if_due()`) automatically executed inside POS stock sync loops (`woosync/stock_sync.py`).
- **Critical:** Unbounded `while True:` worker loops in `run_worker_loop()` and `process_woo_jobs`, plus `dry_run` busy-rescanning of pending jobs.
- **High:** `enqueue_product_job()` idempotency-key bug (`woosync/products.py`), where repeat edits to the same fields on a product collided with completed/failed keys and were silently dropped.
- **High:** Stock movement `schedule_stock_sync()` running `enqueue_stock_sync_for_products()` synchronously inside POS checkout transactions before commit.
- **High:** Worker lease expiration / stale-job recovery races without per-job `locked_until` / `locked_by` columns.
- **High:** 20s HTTP timeouts, 1.5s unconditional throttling, and a 30-minute global circuit breaker triggered by a single transient timeout/429/503.
- **High:** GoDaddy Deluxe shared hosting incompatibility (no Cron Jobs, no persistent Passenger workers, no confirmed SSH) and 0 existing automated tests.
- **Medium:** Non-retryable `4xx` stock errors retried 10 times; N+1 queries in `_send_stock_group`, `_save_sync_attempt`, `reconcile_stock`, `apply_order`, and per-request `WooRequestHour` cleanup.

## 2. Issues Fixed
1. **Enqueue-only Django Requests (`woosync/stock_sync.py`, `woosync/signals.py`)**:
   - `WOO_INLINE_WORKER` now defaults to `False` (`0`), so web requests and POS billing never spawn daemon threads.
   - `schedule_stock_sync()` defers queue insertion cleanly via `transaction.on_commit(..., robust=True)`, eliminating `woosync` lock contention inside POS checkout transactions and ensuring WooCommerce/queue issues cannot disrupt POS sales.
   - `enqueue_category_change()` batches affected online products inside a single `on_commit` callback.
2. **Non-Transactional Network Execution (`woosync/products.py`)**:
   - Refactored `process_product_jobs()` and `_run_pos_job()` / `_run_woo_job()` so jobs are claimed in a short transaction, WooCommerce HTTP calls run completely outside DB transactions, and results/conflicts/attempts are persisted in short atomic transactions.
3. **Coalesced Repeat Product Edits (`woosync/products.py`)**:
   - Updated `enqueue_product_job()` to merge new changed fields into any active `PENDING` job for that product, and generate unique job keys for new updates so repeat edits after `DONE`/`FAILED` always sync.
4. **Decoupled, Bounded Workers & Job Leases (`woosync/models.py`, `woosync/stock_sync.py`, `woosync/products.py`)**:
   - Added `ProductSyncJob.locked_until` and `ProductSyncJob.locked_by` (plus composite queue indexes) in migration `0010`.
   - `run_worker_loop()` enforces `max_jobs`, `max_seconds`, graceful shutdown (`stop_requested`), lease renewal (`JOB_LEASE_SECONDS`), and `poll_orders=False` by default so stock/product workers do not trigger unrelated order polls.
   - Stale `PROCESSING` recovery only reclaims jobs whose `locked_until` lease has expired.
   - Fixed `_send_stock_group()` / `_record_stock_job_result()` to preserve `retryable` flags (4xx errors other than 429 fail terminally instead of retrying 10 times), fixed `dry_run` N+1/rescanning, and preloaded products with `select_related("product")`.
5. **Configurable Transport & Smarter Circuit Breaker (`config/settings.py`, `woosync/client.py`)**:
   - Added env-configurable `WOOSYNC` settings: `WOO_TIMEOUT` (default `10s`), `WOO_API_RETRIES` (`2`), `WOO_THROTTLE_SECONDS` (`0.5s`), `WOO_WORKER_BATCH_SIZE` (`10`), `WOO_WORKER_MAX_JOBS` (`25`), `WOO_WORKER_MAX_SECONDS` (`45s`), `WOO_JOB_RETRY_DELAY` (`30s`), `WOO_JOB_LEASE_SECONDS` (`120s`), `WOO_CIRCUIT_FAILURE_THRESHOLD` (`3`), `WOO_CIRCUIT_OPEN_SECONDS` (`300s`), `WOO_INLINE_WORKER` (`0`), and `WOO_WORKER_TOKEN`.
   - Transient retries apply only to idempotent `GET`/`PUT` calls; circuit breaker requires `CIRCUIT_FAILURE_THRESHOLD` consecutive transient failures and uses atomic `SyncState` updates; `WooRequestHour` prunes old rows only when creating a new hourly bucket.
6. **Separated Bounded Management Commands & Optional HTTP Worker Trigger**:
   - Added `_worker_cmd.py`, `sync_woo_stock.py`, `sync_woo_products.py`, `sync_woo_orders.py`, and updated `process_woo_jobs.py` and `sync_woo.py` — all supporting `--once`, `--max-jobs`/`--max-pages`, `--max-seconds`, logging, signal handling, and proper exit codes.
   - Added `POST /woo/worker/run/` (`woosync/views.py`, `woosync/urls.py`) guarded by `WOO_WORKER_TOKEN` and strict limits (`<=25` jobs, `<=25s`) for hosts where external Remote MySQL port `3306` is blocked.
7. **Order Import Query Optimization (`woosync/sync.py`)**:
   - Bulk-preloaded unmatched order line matches in `reconcile_stock()`, passed `orders_since` cleanly in `import_orders()` / `apply_order()`, and added bounded `max_pages` support.

## 3. Files Changed / Added
- `config/settings.py`
- `.env.example`
- `woosync/models.py`
- `woosync/migrations/0010_productsyncjob_locked_by_productsyncjob_locked_until_and_more.py`
- `woosync/client.py`
- `woosync/signals.py`
- `woosync/stock_sync.py`
- `woosync/products.py`
- `woosync/sync.py`
- `woosync/views.py`
- `woosync/urls.py`
- `woosync/management/commands/_worker_cmd.py`
- `woosync/management/commands/process_woo_jobs.py`
- `woosync/management/commands/sync_woo.py`
- `woosync/management/commands/sync_woo_stock.py`
- `woosync/management/commands/sync_woo_products.py`
- `woosync/management/commands/sync_woo_orders.py`
- `woosync/tests.py`
- `WOOSYNC_AUDIT.md`, `IMPLEMENTATION_REPORT.md`, `DEPLOYMENT_CHECKLIST.md`
- `deployment_ready/` & `deployment_ready.zip`

## 4. Important Code Changes Summary
- **Checkout Isolation**: `StockMovement` saves/bulk inserts only enqueue after DB commit (`on_commit`); POS checkout never touches WooCommerce HTTP or holds sync row locks mid-transaction.
- **No-Lock HTTP Execution**: `process_product_jobs` releases DB transactions before HTTP calls and re-acquires short locks solely to record outcomes.
- **Per-Job Leasing**: `ProductSyncJob.locked_by` and `locked_until` ensure concurrent workers never double-execute active jobs while automatically recovering crashed jobs after lease expiry.

## 5. Tests Executed & Actual Results
- `python -B manage.py makemigrations woosync` & `python -B manage.py migrate woosync`: generated and applied `woosync.0010` cleanly on local MySQL (`OK`).
- `python -B manage.py check`: passed (`System check identified no issues (0 silenced)`).
- `python -B manage.py test -v 2 --noinput`: created temporary `test_artyflakes_pos` database on MySQL, applied all migrations across all apps, and executed **11 tests** in `woosync.tests` covering:
  1. Stock movement job creation & POS billing safety when WooCommerce circuit is open (`test_stock_movement_creates_job_without_threads_or_failures_when_woo_down`) — **ok**
  2. Duplicate prevention, coalescing & repeat product edits (`test_duplicate_job_prevention_and_repeat_product_edits`) — **ok**
  3. No open atomic transaction during HTTP calls (`test_transaction_safety_no_atomic_block_open_during_http`) — **ok**
  4. Order import stock deduction & cancellation restore without outbound bounce (`test_order_import_reconciles_and_restores_stock_without_outbound_loop`) — **ok**
  5. Multiple worker lease protection & expired job recovery (`test_multiple_worker_lease_protection_and_expired_job_recovery`) — **ok**
  6. Non-retryable vs retryable failure handling & queue isolation (`test_failed_and_retryable_jobs_do_not_block_queue`) — **ok**
  7. Bounded `max_jobs` / `max_seconds` limits & no order polling during stock runs (`test_worker_limits_and_no_order_polling_on_stock`) — **ok**
  8. Bounded `dry_run` without busy-looping (`test_dry_run_does_not_busy_loop`) — **ok**
  9. Disabled inline threads by default + client timeout retries & 3-failure circuit breaker (`test_dispatch_disabled_by_default_and_client_retries_and_timeouts`) — **ok**
  10. Bounded `--once` exit on all 5 commands: `sync_woo_stock`, `sync_woo_products`, `sync_woo_orders`, `process_woo_jobs`, `sync_woo` (`test_management_commands_once_exit_cleanly`) — **ok**
  11. Token-protected bounded HTTP worker endpoint `/woo/worker/run/` (`test_worker_http_endpoint_auth_and_execution`) — **ok**
  - **Result:** `Ran 11 tests in 9.013s — OK` (all WooCommerce HTTP calls mocked via `FakeWooClient` / `urlopen` patch so live production WooCommerce store was untouched).

## 6. Remaining Risks & Uncertainties
- **GoDaddy External Worker Requirement:** Because GoDaddy Deluxe shared hosting has no Cron Jobs, no SSH, and Passenger cannot keep persistent workers alive, automatic background WooCommerce syncing **will not run automatically on GoDaddy alone**. Queued jobs remain safely in `ProductSyncJob` until triggered by an external scheduler/worker.
- **`enable_mapped_stock_sync` Business Rule:** Left unchanged (`inventory/views.py:899, 1000`) to preserve existing POS behavior; adjusting stock on a mapped product still marks `sell_online=True`.
- **Large Catalog Manual Imports (`/woo/` UI):** Manual full catalog imports (`sync_component` `"products"` / `"customers"`) remain synchronous HTTP requests if triggered from the browser; for very large catalogs, prefer CSV matching (`map_products_from_csv`) or running `manage.py sync_woo_products --pull --once` from an external worker.

## 7. Database Migration Requirements
- Apply `woosync.0010_productsyncjob_locked_by_productsyncjob_locked_until_and_more` before serving traffic (`python manage.py migrate` or via the schema changes reflected in a fresh MySQL export if migrating DB from local).

## 8. GoDaddy vs External Worker Responsibility Split
| Component | Runs on GoDaddy Passenger | Requires External Worker / Scheduler | Notes |
| :--- | :---: | :---: | :--- |
| POS Billing, Inventory, Sales, Reports | Yes | No | Zero background threads spawned (`WOO_INLINE_WORKER=0`). |
| Signal Queueing (`ProductSyncJob`) | Yes | No | Enqueues after commit in milliseconds. |
| WooCommerce Product Webhook (`/woo/webhook/products/`) | Yes | Only to process queued jobs | Accepts & verifies webhook (`202 Accepted`) cleanly. |
| Pushing Queued Stock/Product Jobs & Polling Orders | Manual UI only | **Yes** | Needs either External Worker (Remote MySQL) OR External Cron calling `POST /woo/worker/run/`. |
| Cron Jobs / SSH | N/A | **Hosting upgrade needed for on-box cron** | Not available on GoDaddy Deluxe shared hosting. |

## 9. External Worker Architecture Options

### Option A — Remote MySQL Worker (External PC / VPS running `manage.py ... --once`)
1. **GoDaddy cPanel -> Remote MySQL**: Allowlist the static public IPv4 of the external worker machine (never use `%` wildcard on production DBs if avoidable).
2. **MySQL User & Least Privilege**: Create a dedicated MySQL user with privileges restricted to your POS database (`SELECT, INSERT, UPDATE, DELETE` on application tables; no `DROP`/`GRANT`).
3. **Encryption**: Configure MySQL SSL/TLS if your GoDaddy MySQL host supports TLS (`OPTIONS: {"ssl": ...}` in `DATABASES`).
4. **Execution**: Run bounded commands on a Windows Task Scheduler / Linux cron every 1–5 minutes:
   - `python manage.py sync_woo_stock --once --max-jobs 25 --max-seconds 40`
   - `python manage.py sync_woo_orders --once --max-pages 1 --max-seconds 30`
   - `python manage.py sync_woo_products --once --max-jobs 10 --max-seconds 40`

### Option B — If GoDaddy Blocks External Port `3306` (Recommended Fallback)
Many shared GoDaddy hosts block external Remote MySQL port `3306` at the firewall. In that case:
1. Generate a long random secret `WOO_WORKER_TOKEN` and put it in your GoDaddy server `.env`.
2. Configure any external scheduler (your shop PC Windows Task Scheduler `curl`/`PowerShell`, GitHub Actions, cron-job.org, or a small VPS) to `POST` over HTTPS with header `X-WooSync-Token: <WOO_WORKER_TOKEN>`:
   - `https://pos.hiteshartcraft.com/woo/worker/run/` with JSON `{"mode": "stock", "max_jobs": 10, "max_seconds": 20}` (every 1–2 min)
   - `https://pos.hiteshartcraft.com/woo/worker/run/` with JSON `{"mode": "orders", "max_seconds": 20}` (every 10 min)
   - `https://pos.hiteshartcraft.com/woo/worker/run/` with JSON `{"mode": "products", "max_jobs": 5, "max_seconds": 20}` (every 5 min)

## 10. Rollback Instructions
1. Keep a backup ZIP of the previous code and a `.sql` backup of the MySQL database taken before deployment.
2. To revert code: restore the previous code archive on cPanel and restart the Python App in cPanel -> **Setup Python App**.
3. To revert migration `0010` cleanly (if needed before restoring previous code):
   - Run `python manage.py migrate woosync 0009` (or restore the pre-deployment MySQL backup in phpMyAdmin).
