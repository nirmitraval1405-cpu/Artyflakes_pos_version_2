# Artyflakes POS — System Architecture, Background Jobs & Error Handling

> **Document Scope:** Section 10 (Background Jobs & Automation), Section 12 (Complete System Architecture Diagram), and Section 13 (Error Handling & Logging)

---

## 1. Complete System Architecture Diagram

```mermaid
flowchart TB
    subgraph Users["Users & External Clients"]
        ADMIN["Admin / Store Owner<br/>(Browser / PWA)"]
        CASHIER["Cashier / Staff<br/>(POS Screen / PWA)"]
        WC_HOOK["WooCommerce Store<br/>(Webhooks & REST API v3)"]
        SCHED["External Scheduler / Cron<br/>(HTTPS POST or CLI)"]
    end

    subgraph Edge["WSGI & Hosting Layer"]
        PASS["passenger_wsgi.py / config/wsgi.py<br/>(Phusion Passenger / WSGI)"]
        WN["WhiteNoiseMiddleware<br/>(Serves staticfiles/)"]
        MW["Django Middleware Stack<br/>(Security, Session, Common, CSRF, Auth, Messages, XFrame)"]
    end

    subgraph Django["Django Modular Monolith (config/urls.py)"]
        direction TB
        subgraph AuthCore["Foundation Layer"]
            ACC["accounts<br/>(Custom User, Login/Logout, CSRF handler)"]
            CORE["core<br/>(TimeStampedModel, Downloads, PDF-1.4, PWA)"]
            CFG["storeconfig<br/>(StoreSettings, PrintSettings, Users CRUD)"]
        end

        subgraph BizApps["Core Retail Apps"]
            POS["pos<br/>(Billing, Returns, Voids, Credit, Drawer, EOD)"]
            INV["inventory<br/>(Catalog, Barcodes, Stock Ledger, CSV I/O)"]
            PUR["purchase<br/>(Supplier Purchases, Payments, Cost Update)"]
            PEO["people<br/>(Customers, Suppliers, Walk-in)"]
            PRO["promotions<br/>(Auto Discount Rules Engine)"]
            EXP["expenses<br/>(Expenses, Voiding, Categories)"]
        end

        subgraph Insights["Analytics & Compliance"]
            DASH["dashboard<br/>(KPIs, Charts, Heatmap)"]
            REP["reports<br/>(31 Reports, GSTR-1 & GSTR-3B Excel)"]
        end

        subgraph Integration["Website Sync Module"]
            WOO["woosync<br/>(WooClient, Signals, Queue, WebOrders)"]
        end
    end

    subgraph Services["Service / Business Logic Layer"]
        POSSVC["pos/services.py & gst.py<br/>(Integer-Paise Bill Math, Atomic Checkout)"]
        PROENG["promotions/engine.py<br/>(best_discount, rules_for)"]
        PURSVC["purchase/services.py & expenses/services.py<br/>(Idempotent Creation & Reversals)"]
        WOOSVC["woosync/stock_sync.py, sync.py, products.py<br/>(Lease Lock, Circuit Breaker, Adaptive Batch)"]
        EXPSVC["core/downloads.py, pdf.py, gstr1.py, gstr3b.py<br/>(Streaming CSV, PDF-1.4, OpenPyXL)"]
    end

    subgraph Storage["Persistence Layer"]
        ORM["Django ORM<br/>(select_for_update, transaction.atomic)"]
        DB[("PostgreSQL (default)<br/>or MySQL (DB_ENGINE=mysql)<br/>43 Custom Tables")]
        FS_MEDIA[("MEDIA_ROOT<br/>(Product images, logos, barcode PNGs)")]
        FS_PRIV[("PRIVATE_DOWNLOAD_ROOT<br/>(private_downloads/, outside MEDIA_ROOT)")]
    end

    subgraph Workers["Background Jobs & CLI Commands"]
        CMD_WOO["sync_woo / sync_woo_orders<br/>sync_woo_stock / sync_woo_products<br/>process_woo_jobs"]
        CMD_DL["cleanup_downloads"]
        HTTP_W["POST /woo/worker/run/<br/>(Bearer / X-WooSync-Token)"]
    end

    ADMIN --> PASS
    CASHIER --> PASS
    WC_HOOK -->|"POST /woo/webhook/products/<br/>(HMAC-SHA256)"| PASS
    SCHED -->|"HTTPS POST"| HTTP_W
    SCHED -->|"CLI / Cron"| CMD_WOO
    SCHED -->|"CLI / Cron"| CMD_DL

    PASS --> WN --> MW --> Django
    HTTP_W --> WOOSVC

    POS --> POSSVC
    POSSVC --> PROENG
    POS --> INV
    POS --> PEO
    POS --> CFG
    PUR --> PURSVC
    EXP --> PURSVC
    PUR --> INV
    DASH --> POS & PUR & EXP & INV & PEO
    REP --> POS & PUR & EXP & INV & PEO & EXPSVC
    POS --> EXPSVC
    INV -->|"post_save / bulk_create<br/>on_commit()"| WOO
    WOO --> WOOSVC

    AuthCore & BizApps & Insights & Integration --> ORM --> DB
    INV & CFG --> FS_MEDIA
    CORE --> FS_PRIV

    CMD_WOO --> WOOSVC
    WOOSVC -->|"HTTPS REST wc/v3/*<br/>(Basic Auth / Query Auth)"| WC_HOOK
    CMD_DL --> CORE
```

---

## 2. How Components Communicate

### Request Pipeline
1. **HTTP Entry:** Requests enter via `passenger_wsgi.py` (GoDaddy cPanel) or `config/wsgi.py` (standard WSGI) / `manage.py runserver`.
2. **Static Short-Circuit:** `WhiteNoiseMiddleware` (`config/settings.py:77`) intercepts `/static/` requests and serves files directly from `STATIC_ROOT` (`staticfiles/`).
3. **Middleware Chain:** Security headers → Session → Common → CSRF (`CSRF_FAILURE_VIEW = "accounts.views.csrf_failure"`) → Authentication → Messages → Clickjacking (`XFrameOptionsMiddleware`).
4. **Template Context Injection:** `storeconfig.context_processors.store` injects `store_name` and `store_logo_url` on every authenticated template render.
5. **URL Dispatch:** `config/urls.py` routes prefixes to each app (`pos` is mounted at root `""`; note `dashboard` is mounted at **`dashbord/`** — typo in `config/urls.py:22`).
6. **Service Execution & ORM:** Views delegate transactional mutations to `services.py` / `engine.py` / `stock_sync.py`. All critical counters (`InvoiceCounter`, `ReturnCounter`, `PurchaseCounter`, `ExpenseCounter`) and stock rows use `select_for_update()` inside `transaction.atomic()`.
7. **Post-Commit Side Effects:** Django signals in `woosync/signals.py` and `StockMovementManager.bulk_create()` (`inventory/models.py:165-179`) defer WooCommerce job enqueueing via `transaction.on_commit(..., robust=True)`. Thus a failed WooCommerce call **never rolls back** a POS sale or purchase.

### Cross-App Dependency Matrix

| App | Depends On (Imports From) | Depended On By |
|---|---|---|
| `accounts` | Django `auth` | All apps (via `settings.AUTH_USER_MODEL`, `is_admin_role`) |
| `core` | Django core | All apps (`TimeStampedModel`, `AdminRequiredMixin`, `downloads`, `pdf`, `dates`) |
| `storeconfig` | `core`, `people` (validators) | `pos`, `reports`, `templates/base.html` (context processor) |
| `people` | `core` | `pos`, `purchase`, `dashboard`, `reports`, `woosync`, `storeconfig` |
| `inventory` | `core`, `pos` (in `views.py` for purge/history), `purchase` (in `views.py`), `woosync` (in `models.py` manager & `views.py`) | `pos`, `purchase`, `promotions`, `dashboard`, `reports`, `woosync` |
| `promotions` | `core`, `inventory` | `pos` (`engine.py`) |
| `purchase` | `core`, `inventory`, `people` | `dashboard`, `reports`, `inventory` |
| `expenses` | `core` | `dashboard`, `reports` |
| `pos` | `core`, `inventory`, `people`, `promotions`, `storeconfig`, `woosync` (`views.py` badge count) | `dashboard`, `reports`, `inventory` (`views.py` history/purge) |
| `dashboard` | `core`, `inventory`, `expenses`, `people`, `pos`, `purchase` | `reports` (imports `inr`, `_metrics`, `PROFIT_SOLD`, `PROFIT_BACK`) |
| `reports` | `core`, `dashboard`, `expenses`, `inventory`, `people`, `pos`, `purchase`, `storeconfig` | Standalone leaf app |
| `woosync` | `core`, `inventory`, `people` | `inventory` (`signals.py`, `stock_sync.py`), `pos` (`screen` web order count) |

> **Architectural Observation:** `inventory` and `woosync` have a **circular import pattern** broken via lazy in-function imports inside `StockMovementManager.bulk_create()` (`inventory/models.py:175`). Similarly, `inventory/views.py` directly imports `pos.models`, `purchase.models`, and `woosync.models`.

---

## 3. Background Jobs & Automation

### Important Reality Check
This project does **not** use Celery, Redis, RabbitMQ, Django-Q, or APScheduler. Instead, it uses:
1. **Django Signals + `transaction.on_commit()`** for non-blocking enqueueing into SQL table `woosync_productsyncjob`.
2. **Database-backed bounded worker loops** invoked via management commands or an external HTTPS POST webhook.
3. **Optional inline daemon thread** (`WOO_INLINE_WORKER=1`, **disabled (`0`) in production** for GoDaddy Passenger safety).

### All Management Commands

| Command | File | Purpose | Key Flags | Execution Flow |
|---|---|---|---|---|
| `sync_woo` | `woosync/management/commands/sync_woo.py` | Full bounded sync: order import + job queue pass | `--max-jobs`, `--max-seconds`, `--max-pages` | Calls `run_sync("scheduled", sync_type="all")` then `run_worker_loop()` |
| `sync_woo_stock` | `woosync/management/commands/sync_woo_stock.py` | Outbound POS → WooCommerce stock sync worker | `--once`, `--max-jobs`, `--max-seconds`, `--poll-interval` | Calls `_run_loop(directions={"pos"}, event_types={"stock"})` |
| `sync_woo_orders` | `woosync/management/commands/sync_woo_orders.py` | Inbound WooCommerce → POS order poller & stock reconciler | `--once`, `--max-jobs`, `--max-seconds`, `--poll-interval`, `--max-pages`, `--force` | Loops calling `run_sync("scheduled", sync_type="orders")` |
| `sync_woo_products` | `woosync/management/commands/sync_woo_products.py` | Product metadata job worker + optional catalog pull | `--once`, `--direction`, `--pull`, `--max-jobs`, `--max-seconds`, `--poll-interval` | Optionally runs `run_sync(sync_type="products")`, then `_run_loop(event_types={"product"})` |
| `process_woo_jobs` | `woosync/management/commands/process_woo_jobs.py` | Generic queue processor with filters | `--once`, `--job-id`, `--direction`, `--event-type`, `--poll-orders`, `--max-jobs`, `--max-seconds`, `--poll-interval` | Calls `_run_loop()` with filtered directions/events |
| `cleanup_downloads` | `core/management/commands/cleanup_downloads.py` | Purges expired `DownloadHistory` rows & private files | `--limit` (default `500`) | Loops `cleanup_expired_downloads(limit=limit)` until drained |

Shared base class: `BoundedWooCommand` (`woosync/management/commands/_worker_cmd.py`) adds `--once`, `--max-jobs` (default `25`), `--max-seconds` (default `45.0`), `--poll-interval` (default `5.0`), and graceful `SIGINT`/`SIGTERM` signal handlers.

### Signals (`woosync/signals.py`, loaded by `woosync/apps.py:9`)

| Signal | Sender | Receiver Function | Action |
|---|---|---|---|
| `pre_save` | `Product` | `capture_product_changes` | Compares 15 tracked `LOCAL_FIELDS` against DB snapshot; saves changed Woo field names to `instance._woo_changed_fields` |
| `post_save` | `Product` | `enqueue_product_change` | Skips if `_sync_origin == "woocommerce"`; checks `WooLink(sell_online=True)`; schedules stock sync and/or `enqueue_product_job()` via `transaction.on_commit()` |
| `pre_delete` | `Product` | `preserve_woo_product_reference` | Stores `woo_product_id` on `instance._woo_deleted_id` before cascade removes `WooLink` |
| `post_delete` | `Product` | `enqueue_woo_product_archive` | On commit, creates `ProductSyncJob(event_type="deleted", idempotency_key="pos-delete:{woo_id}:{pk}")` |
| `post_save` | `StockMovement` | `enqueue_stock_change` | On commit (if `created` and `source != "woocommerce"`), calls `schedule_stock_sync([product_id])` |
| `post_save` | `Category` | `enqueue_category_change` | On commit (if `_sync_origin != "woocommerce"`), enqueues `updated` (`fields=["categories"]`) jobs for all online products in that category |

> **Important Note on `bulk_create()`:** Django does **not** emit `post_save` signals on `bulk_create()`. To compensate, `StockMovementManager.bulk_create()` (`inventory/models.py:165-179`) overrides `bulk_create()` to explicitly call `schedule_stock_sync(product_ids)` for all non-WooCommerce movements inside `transaction.atomic()`.

### HTTP Worker Trigger (`POST /woo/worker/run/`)
For shared hosts where cron/SSH and Remote MySQL port 3306 are blocked (`DEPLOYMENT_CHECKLIST.md:57`):
- External scheduler sends `POST https://pos.hiteshartcraft.com/woo/worker/run/` with header `X-WooSync-Token: <WOO_WORKER_TOKEN>` (or `Authorization: Bearer <token>`).
- Optional JSON body: `{"mode": "stock|products|orders|all", "max_jobs": 10, "max_seconds": 20.0}` (capped at `max_jobs <= 25`, `max_seconds <= 25.0`).
- Runs `run_worker_loop()` and/or `run_sync("worker", sync_type="orders")` synchronously within the bounded time budget.

### Opportunistic Cleanup & Auto-Seeding
- **Expired Downloads:** Cleaned opportunistically whenever `/downloads/` or `/downloads/api/recent/` is accessed (`core/views.py:55, 68`) and before every new download (`core/downloads.py:157`).
- **Default Expense Categories:** `ensure_default_categories()` (`expenses/services.py:29`) automatically seeds `Rent`, `Salary`, `Electricity`, `Transport`, `Packaging`, `Marketing`, `Repairs`, `Miscellaneous` on expense list/create/category list views.
- **Walk-in Customer:** Created lazily via `Contact.walk_in()` (`people/models.py:67`) on checkout or contact list load.
- **Hourly Request Metrics Pruning:** `WooClient._record_request()` (`woosync/client.py:291`) deletes `WooRequestHour` rows older than 2 days whenever a new hour bucket is created.

---

## 4. Error Handling, Concurrency & Logging

### Transaction Rollback & Concurrency Protection
| Module | Mechanism | Details |
|---|---|---|
| **POS Checkout** (`pos/services.py:280`) | `transaction.atomic()` + `select_for_update().order_by("pk")` | Locks products in PK order to prevent deadlocks. `InvoiceCounter.next_invoice_no()` locks counter row. Catches `IntegrityError` for `client_token` race conditions and returns duplicate bill cleanly. |
| **POS Returns** (`pos/services.py:546`) | `transaction.atomic()` + `select_for_update()` on `Sale` | Prevents concurrent over-refunding of the same sale item. |
| **Purchase Creation** (`purchase/services.py:143`) | `transaction.atomic()` + `client_token` + `IntegrityError` handler | Prevents double-submission of supplier purchases. |
| **Expenses** (`expenses/services.py:106`) | `transaction.atomic()` + `client_token` + DB `CheckConstraint` | Enforces positive amounts and void-field consistency at SQL level. |
| **Stock Entries** (`inventory/views.py:1049`) | `transaction.atomic()` + `select_for_update()` on `Product` | Serializes concurrent stock counts/adjustments. |
| **WooSync Worker** (`woosync/stock_sync.py:209`) | DB lease (`stock_worker_lock_until` + `stock_worker_token`) | Prevents overlapping worker processes; expired leases self-heal after `JOB_LEASE_SECONDS` (default 120s). |
| **WooSync Jobs** (`woosync/products.py:1544`) | `_recover_expired_jobs()` + `select_for_update()` | Re-queues stuck `PROCESSING` jobs whose lease expired. |

### Domain Exceptions
- `pos.services.CheckoutError(message, status=400)` — carries HTTP status (`400`, `403`, `404`, `409`).
- `purchase.services.PurchaseError(message, status=400)` — carries HTTP status.
- `expenses.services.ExpenseError(message, status=400)` — carries HTTP status.
- `promotions.services.PromotionError` — form-level validation message.
- `woosync.client.WooError` — carries `endpoint`, `status_code`, redacted `response_body`, `request_payload`, `retryable`.
- `woosync.sync.SyncBusy`, `SyncOff`, `InvalidOrderPayload`.

### API Error Handling & Circuit Breaker (`woosync/client.py`)
- **Credential Redaction:** `_http_message()` and `_safe_response_body()` strip `WOO_CONSUMER_KEY`, `WOO_CONSUMER_SECRET` (raw & URL-encoded), `consumer_key=...`, `consumer_secret=...`, and `Authorization: Basic ...` before saving or displaying any error.
- **Retries:** `GET` and `PUT` retry up to `WOO_API_RETRIES` (default 2) on `429, 500, 502, 503, 504`, timeout, or connection error with backoff `min(2.0, 0.4 * 2**attempt)`. `POST` is NOT retried inside `WooClient` (handled at job queue level instead).
- **Circuit Breaker:** After `CIRCUIT_FAILURE_THRESHOLD` (default 3) consecutive `429`/`503`/timeout/connection failures, `SyncState.circuit_open_until` is set to `now + CIRCUIT_OPEN_SECONDS` (default 300s). All requests fail fast until expiry.

### Logging Configuration
- **Gap Identified:** `config/settings.py` defines **NO `LOGGING` dictionary**! Django therefore falls back to its default logging configuration (console errors when `DEBUG=True`, silent/mail-admins otherwise).
- Modules instantiate loggers (`logging.getLogger(__name__)` in `pos/views.py`, `core/downloads.py`; `logging.getLogger("woosync")` in `woosync/*.py`), and `woosync` persists audit records in DB tables `SyncRun`, `ProductSyncAttempt`, and `WooRequestHour`.
- `passenger_wsgi.py` has an optional file-based request trace (`request_trace.txt`), disabled unless `DJANGO_WSGI_TRACE=1`.
- **Missing Error Handling:** There is no Sentry/APM integration, no custom `500.html` template (only `403.html` and `404.html` exist), and `pos/services.py` checkout errors rely on Django's generic `logger.exception("Checkout failed")` without structured request correlation IDs.
