# Artyflakes POS — Complete Feature Workflows

> **Document Scope:** Section 6 (Complete End-to-End Feature Workflows with Mermaid Flowcharts)

---

## 1. POS Sales & Checkout Workflow

- **Starting Screen:** `/` (`pos:screen`, `templates/pos/screen.html`)
- **Trigger:** Cashier scans barcode, searches product, builds cart, clicks **Payment (`F10`)** → **Complete Sale**.

```mermaid
flowchart TD
    A["Open POS Screen (GET /)"] --> B["Search / Scan Barcode (GET /api/products/?q=...)"]
    B --> C["Backend: exact barcode/SKU match first, then tokenized search + rules_for()"]
    C --> D["Add item to JS cart (static/js/pos.js)"]
    D --> E["Browser computes preview in integer paise (compute())"]
    E --> F{"Customer / Discount / Price / Hold?"}
    F -->|Optional| G["Search or Create Customer (/api/customers/*) or Hold (F9 -> /api/held/save/)"]
    G --> E
    F -->|Pay F10| H["Refresh promos (GET /api/promotions/?ids=...)"]
    H --> I["Cashier enters Cash / UPI / Card / Cheque / Online or Credit"]
    I --> J["POST /api/checkout/ with client_token + expected_total"]
    J --> K{"Session locked?"}
    K -->|Yes| L["HTTP 423 Error"]
    K -->|No| M["create_sale() inside transaction.atomic()"]
    M --> N{"Idempotent client_token exists?"}
    N -->|Yes| O["Return existing Sale receipt (duplicate=True)"]
    N -->|No| P["Lock Products ordered by PK, fetch StoreSettings & Promotions"]
    P --> Q["Recompute bill in paise; verify expected_total & cashier discount limit"]
    Q -->|Mismatch| R["HTTP 409 Refresh Totals / HTTP 400 Error"]
    Q -->|Valid| S["Lock InvoiceCounter -> Create Sale, SaleItem, StockMovement, Payment"]
    S --> T["Commit DB -> on_commit() queues woosync ProductSyncJob (pos-stock:id)"]
    T --> U["Show post-sale screen (pos-done.js): Receipt / Invoice / PDF / WhatsApp / Note"]
```

**Step-by-step verified flow:**
1. `GET /` renders `pos/screen.html` with `max_discount`, `store`, `print_dialog` (admin only), and unread `web_new` WooCommerce order count.
2. Typing/scanning queries `GET /api/products/?q=...` → `pos.views.product_search()` returns exact barcode/code matches first, then `inventory.search.search_products()` with live `stock` annotation and active `promotions.engine.rules_for()`.
3. Cart lives in browser state inside `static/js/pos.js`. Every cart mutation calls `touch()` to reset `state.token = null` so a new idempotency key is generated on checkout.
4. Clicking Payment refreshes active promotions via `GET /api/promotions/?ids=...`.
5. `POST /api/checkout/` runs `pos.services.create_sale()`:
   - Checks `request.session["pos_locked"]` (returns HTTP 423 if locked).
   - Checks `Sale.objects.filter(client_token=token)` (returns existing result if retried).
   - Validates items, quantities (≤ 3 decimals; whole numbers for units with `allow_fraction=False`), discounts, payments, credit rule (credit requires named customer).
   - Inside `transaction.atomic()`: locks `Product` rows ordered by `pk`, loads `StoreSettings.load()`, evaluates promotions server-side, checks `expected_total` (HTTP 409 if prices/promos changed mid-checkout), checks cashier manual discount limit against `cfg.cashier_max_discount_percent`.
   - Generates `AF-YYYY-NNNN` via `InvoiceCounter.next_invoice_no()` (`select_for_update()`).
   - Bulk-inserts `SaleItem` (snapshot of name/code/HSN/unit/MRP/cost/GST), `StockMovement` (negative `SALE` rows for `track_stock=True` products; collects negative-stock warnings without blocking sale), and `Payment` (net cash = `cash - change`).
   - On DB commit, `StockMovementManager.bulk_create()` calls `woosync.stock_sync.schedule_stock_sync()` to enqueue outbound WooCommerce stock updates.
6. Frontend (`static/js/pos-done.js`) opens the post-sale actions panel (`Print receipt`, `Print invoice`, `WhatsApp bill` via `wa.me`, `Save as PDF`, `Add notes`).

---

## 2. Sales Return & Bill Void Workflow

- **Starting Screen:** `/sales/<pk>/` (`pos:sale_detail`, admin-only actions).
- **Void Flow (`POST /sales/<pk>/void/`):**
  1. Verifies `request.user.is_admin_role` and non-empty `reason`.
  2. `pos.services.void_sale()` locks `Sale`; rejects if already `VOIDED` or has any `SaleReturn`.
  3. Queries original `SALE` `StockMovement` rows for `reference=sale.invoice_no` and bulk-creates equal-and-opposite `SALE_RETURN` rows (triggers WooSync stock re-queue on commit).
  4. Sets `status="voided"`, `voided_at`, `voided_by`, `void_reason`.
- **Return Flow (`GET/POST /sales/<pk>/return/`):**
  1. Admin enters return quantities (`qty_<sale_item_id>`), refund method, and reason. Form includes hidden `client_token`.
  2. `pos.services.create_return()` locks `Sale`; rejects voided bills.
  3. Sums prior `SaleReturnItem`s per `sale_item_id` to compute remaining returnable quantity/amount/tax.
  4. If returning the last remaining qty (`r_milli == left_milli`), refunds exact remainder (`line_paise - paid_back`) so rounding never over-refunds.
  5. Creates `SaleReturn` (`AF-R-YYYY-NNNN`), `SaleReturnItem` rows, and positive `SALE_RETURN` `StockMovement` rows (only for products that originally had `SALE` movements).

---

## 3. Credit Sale & Later Collection Workflow

1. During checkout (`POST /api/checkout/`), cashier sets `allow_credit=True`, chooses a **named** customer (Walk-in is rejected), and enters payment less than `total` (or empty payments).
2. `Sale.total` exceeds sum of `Payment.amount`.
3. Staff opens `/credit-payments/` (`pos:credit_payments`), which runs `_sales_with_credit_balance()` using correlated `Subquery` sums of `Payment`, `CreditPayment`, and `SaleReturn` to list all completed sales with `balance > 0`.
4. Staff submits `POST /credit-payments/<pk>/collect/` with `amount`, `method`, and `reference`.
5. Backend locks `Sale` (`select_for_update()`), recomputes remaining balance, rejects overpayment, and creates a `CreditPayment` row.

---

## 4. Held / Saved Sales (`F9`) & Resume Workflow

1. Cashier presses `F9` (`Save Sale`) in POS screen → `static/js/pos-extras.js` sends `POST /api/held/save/` with cart items, bill discount, customer ID, and preview total.
2. Backend validates quantities/prices/product existence and saves JSON snapshot into `HeldSale`. **No invoice number is issued and no stock is modified.**
3. Later, staff clicks `Saved Sales` → `GET /api/held/` lists up to 50 held sales across all staff.
4. Clicking **Open** calls `POST /api/held/<pk>/resume/` inside `transaction.atomic()`, atomically deletes the `HeldSale` row (preventing two cashiers from opening it simultaneously), re-fetches **live** product prices/stock/promotions, flags any deactivated/deleted products in `skipped`, and restores the cart in `pos.js`.

---

## 5. Supplier Purchase & Stock-In Workflow

- **Starting Screen:** `/purchase/new/` (`purchase:create`, admin-only).

```mermaid
flowchart LR
    A["Admin fills supplier, date, rows (GET /purchase/new/)"] --> B["POST /purchase/new/ with client_token"]
    B --> C["parse_lines() validates qty, cost, discount, GST %, unique products"]
    C --> D["create_purchase() checks client_token idempotency"]
    D --> E["transaction.atomic(): Lock PurchaseCounter -> AF-P-YYYY-NNNN"]
    E --> F["Create Purchase (GST saved in igst) + PurchaseItem bulk_create"]
    F --> G["StockMovement.bulk_create(PURCHASE, +qty) -> queues WooSync"]
    G --> H{"pay_amount > 0?"}
    H -->|Yes| I["Create PurchasePayment"]
    H -->|No| J["Skip"]
    I & J --> K{"UPDATE_COST_ON_PURCHASE?"}
    K -->|Yes| L["Update Product.cost_price = taxable / qty"]
    K -->|No| M["Keep existing cost"]
    L & M --> N["Redirect to /purchase/<pk>/"]
```

- **Later Payment:** `POST /purchase/<pk>/payment/` calls `add_payment()`, locking `Purchase`, checking `amount <= outstanding_amount`, creating `PurchasePayment`, and incrementing `amount_paid`.
- **Cancel Purchase:** `POST /purchase/<pk>/cancel/` calls `cancel_purchase()`, inserting negative `PURCHASE_RETURN` movements and warning if stock goes negative or money was already paid.

---

## 6. Inventory Quick Stock Edit & Bulk CSV Import Workflow

### Quick Inline Stock Edit
- Admin edits stock or low-stock level on `/inventory/stock/` → `POST /inventory/stock/<pk>/quick-edit/` (JSON).
- Locks `Product`, calls `enable_mapped_stock_sync(product.pk)` (auto-flips `WooLink.sell_online = True` if mapped!), updates `track_stock`/`min_stock`, computes `delta = new_stock - current_stock`, and writes an `ADJUSTMENT` `StockMovement` row (which queues WooSync).

### Two-Stage Product CSV Import
1. **Stage 1 (Upload):** `POST /inventory/products/import/` with `action=upload` validates `.csv` ≤ 5 MB, decodes UTF-8-SIG, calls `parse_product_csv()` (max 10,000 rows, auto-maps aliases like `SKU` → `code`, `Group` → `category`), and stores parsed rows in `request.session["inventory_product_import"]` with a random `token`.
2. **Stage 2 (Confirm & Import):** Admin confirms column mappings and matching behavior (`update`/`skip`), submits `action=import` with `token`. `import_product_rows()` processes each row in its own `transaction.atomic()` savepoint so one bad row never rolls back valid rows, upserts `Product`/`Category`/`Brand`, writes `OPENING` or `ADJUSTMENT` stock movements, and displays counts + up to 20 row errors.

---

## 7. WooCommerce Outbound Stock Sync Workflow

```mermaid
flowchart TD
    A["POS Sale / Return / Purchase / Stock Edit"] --> B["StockMovement saved or bulk_create()"]
    B --> C["woosync/signals.py or StockMovementManager"]
    C --> D["transaction.on_commit() -> schedule_stock_sync()"]
    D --> E["enqueue_stock_sync_for_products()<br/>stock_qty = max(0, int(stock) - holdback)"]
    E --> F["Upsert coalesced ProductSyncJob<br/>(key = pos-stock:{product_id}, status=pending)"]
    F --> G{"WOO_INLINE_WORKER=1?"}
    G -->|Yes - dev only| H["Daemon thread runs run_worker_loop()"]
    G -->|No - prod default| I["Waits for CLI worker or POST /woo/worker/run/"]
    H & I --> J["Acquire DB lease (SyncState.stock_worker_token)"]
    J --> K["process_stock_jobs(): recover expired jobs, check pause/circuit/dry_run/quiet_hours"]
    K --> L["Group by simple vs variation parent -> _send_stock_group()"]
    L --> M["POST /products/batch or PUT /products/{id} (if batch_size==1)"]
    M --> N["Verify echoed id, manage_stock & stock_quantity"]
    N --> O["Update WooLink (last_pushed_qty, sync_status), log ProductSyncAttempt, adapt batch_size"]
    O -->|Error / Retryable| P["Backoff available_at (max 3600s); terminal failed after max attempts"]
    O -->|Success| Q["Mark job DONE & release DB lease"]
```

---

## 8. WooCommerce Inbound Order Sync & Reconciliation Workflow

1. Triggered by `sync_woo_orders`, `sync_woo`, `POST /woo/worker/run/` (`mode=orders|all`), or Admin `Sync` button on `/woo/`.
2. `poll_orders_if_due()` enforces `ORDER_POLL_INTERVAL = 10 minutes` (unless `force=True` / manual).
3. `import_orders()` calls `GET orders?orderby=modified&order=asc&per_page=20&modified_after=(cursor - 5min)&dates_are_gmt=true`.
4. For each order, `apply_order()` skips `checkout-draft`/`auto-draft` and orders created before `SyncState.orders_since`.
5. Upserts `WebOrder` + `WebOrderItem` rows (matching customer by `woo_customer_id`, then email).
6. Calls `reconcile_stock(order)`:
   - Matches unmatched `WebOrderItem`s by `woo_variation_id`, then `woo_product_id`, then SKU (`Product.code`).
   - Computes `want = quantity` if `status` in `("processing", "on-hold", "completed")` else `0`.
   - Computes `delta = want - item.applied_qty`.
   - Writes `WEB_ORDER` (out) or `WEB_ORDER_RETURN` (in) `StockMovement` with `source="woocommerce"` (so the outbound signal **ignores** it and prevents infinite ping-pong loops!).
   - Updates `item.applied_qty = want`.
7. Advances `SyncState.orders_cursor` only when all orders on the final page succeeded.

---

## 9. Private Report / Export Download Workflow

1. User clicks Export CSV / Download PDF / GSTR-1 Excel / GSTR-3B Excel.
2. View calls `core.downloads.serve_recorded_download(request, file_name, content_type, producer, ...)`.
3. Checks `requires_admin`, runs opportunistic `cleanup_expired_downloads(limit=25)`.
4. Creates `DownloadHistory(status="processing", progress=0)` and writes file to `PRIVATE_DOWNLOAD_ROOT/<YYYY>/<MM>/<uuid>_<name>`.
5. Updates `progress` every ≥10%. On success marks `completed` (100%) and streams `FileResponse(..., as_attachment=True)` with `X-Content-Type-Options: nosniff`. On failure deletes partial file and marks `failed`.
6. Meanwhile, `static/js/downloads.js` polls `GET /downloads/api/recent/` every 1.5s while any item is `processing`, updating the topbar download dropdown badge and letting users re-download files until expiry (`DOWNLOAD_EXPIRY_HOURS`, default 168h / 7 days).
