# Artyflakes POS — Detailed Backend Logic & Business Rules

> **Document Scope:** Section 4 (Detailed Backend Logic Explanation) and Section 11 (Important Business Logic)

---

## 1. Application-by-Application Backend Reference

### 1.1 `accounts` — Identity & Session Handling
- **Responsibility:** Custom `User` model (`role`: `admin`/`cashier`, `phone`, `is_admin_role`) and login/logout endpoints.
- **Views (`accounts/views.py`):**
  - `StaffLoginView` (lines 10–19): Subclasses Django `LoginView`. If `remember_me == "on"`, sets session expiry to 14 days (`1,209,600s`); otherwise `0` (expires on browser close).
  - `csrf_failure` (lines 22–34): Intercepts CSRF failures specifically on `POST /accounts/login/` and redirects back to login with `?csrf_retry=1` (preserving validated `next`), so stale login tabs refresh gracefully instead of showing Django's 403 debug page.

### 1.2 `core` — Shared Foundation, Private Downloads & PDF Engine
- **Abstract Model:** `TimeStampedModel` (`core/models.py:8`) provides `created_at` and `updated_at`.
- **Permission Mixin:** `AdminRequiredMixin` (`core/permissions.py:4`) verifies `user.is_authenticated and user.is_admin_role`.
- **Private Download Manager (`core/downloads.py`):**
  - Files are saved outside `MEDIA_ROOT` under `PRIVATE_DOWNLOAD_ROOT/<YYYY>/<MM>/<uuid>_<sanitized_name>`.
  - `resolve_private_path()` (lines 48–57) prevents path traversal via `candidate.relative_to(root)`.
  - `serve_recorded_download()` (lines 136–205) creates a `PROCESSING` record, streams bytes via `producer(fh, set_progress)`, updates progress in ≥10% increments, marks `COMPLETED` (or deletes file & marks `FAILED`), and streams back with `Content-Disposition: attachment` and `X-Content-Type-Options: nosniff`.
  - `write_csv_to_file()` (lines 208–224) streams CSV rows with `io.TextIOWrapper` without loading entire datasets into RAM.
- **PDF-1.4 Engine (`core/pdf.py`):** Pure Python, zero external dependencies. Normalizes Unicode symbols (`₹` → `Rs. `, em-dash → `-`, etc.) to `latin-1`, wraps text, computes byte offsets for the PDF `xref` table, and builds invoices/receipts (`build_bill_pdf`) and auto-landscape tables (`build_report_pdf` when `len(headers) > 6`).

### 1.3 `storeconfig` — Singleton Config & Staff Users
- **Singleton Pattern:** Both `StoreSettings` and `PrintSettings` force `self.pk = 1` in `save()` and raise `ValidationError` on `delete()`.
- **First-run defaults:** `StoreSettings.load()` seeds row 1 from `settings.STORE` and `settings.POS_CASHIER_MAX_DISCOUNT_PERCENT`. Subsequent edits persist in DB.
- **User CRUD (`storeconfig/views.py`):** Admins can create/edit/deactivate/delete users and reset passwords. Self-deactivation, self-deletion, and self-demotion (non-superuser removing own `admin` role) are blocked (`storeconfig/forms.py:194-199`, `storeconfig/views.py:102, 134`). Deleting users referenced by `PROTECT` FKs catches `ProtectedError` and advises deactivation.
- **Print Validation (`storeconfig/printing.py`):** Strict type/range sanitizer `clean_payload()` with zero Django imports. *(Note: line 83 always formats the integer range error as `"Decimal places must be between {low} and {high}."` even when validating `r_font_size`.)*

### 1.4 `people` — Unified Customer & Supplier Directory
- **Model:** `Contact` (`people/models.py`) uses `code = CS-{pk:05d}` auto-generated after first save (skipped for `is_system=True` Walk-in customer).
- **Validation:** Regex-validates Indian GSTIN (`^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$`) and phone numbers (`^[0-9+\-\s]{7,15}$`). At least one of `is_customer`/`is_supplier` must be checked. `ContactForm` enforces case-insensitive uniqueness on `code`, `phone`, and `email` (though DB only enforces `unique=True` on `code` and `woo_customer_id`).
- **Delete vs. Archive (`people/views.py:157-171`):** `_delete_or_archive_contact()` checks `sales.exists()` / `purchases.exists()` and catches `ProtectedError`; referenced contacts are archived (`is_active=False`) instead of deleted.
- **CSV Formula Injection Defense:** `_safe()` prefixes spreadsheet-dangerous leading characters (`=`, `+`, `-`, `@`) with `'`.

### 1.5 `inventory` — Catalog, Barcodes & Immutable Stock Ledger
- **Immutable Ledger:** `StockMovement` rows are never edited or deleted; current stock is always computed via `SUM(movements__quantity)` (`inventory/stock.py:16-24`).
- **Custom Manager (`inventory/models.py:165-179`):** `StockMovementManager.bulk_create()` wraps creation in `transaction.atomic()` and schedules WooCommerce stock sync for all non-WooCommerce product IDs.
- **Auto SKU (`inventory/models.py:158-162`):** Blank `Product.code` becomes `ART-{pk:05d}` after initial save.
- **Search (`inventory/search.py`):** Splits query into whitespace tokens (AND across tokens, OR across `name`/`code`/`barcode`). Exact SKU/barcode matches rank `0`, prefix matches rank `1`, substring matches rank `2`.
- **Barcode Generator (`inventory/utils/barcode_generator.py`):** Uses `python-barcode` `code128` + `ImageWriter` (300 DPI). Preferentially uses valid unused SKU; otherwise generates random 12-digit numeric code (up to 100 attempts). Files are saved deterministically to `barcodes/<sha256>.png`.
- **Bulk Purge (`inventory/views.py:276-325`):** Requires typing `PURGE` in `confirm_purge`. Permanently deletes `SaleReturnItem`, `SaleItem`, `PurchaseItem`, `WebOrderItem`, `StockMovement`, `ProductSyncJob`, `WooLink`, and `Product` inside `transaction.atomic()`. **Leaves invoice/purchase/order headers and totals intact!**

### 1.6 `promotions` — Automatic Discount Rules
- **No-Stacking Rule (`promotions/engine.py:14-31`):** Evaluates all active promotion rules applicable to a product (direct product, category, or brand). Picks the **single highest discount** in integer paise.
- **Evaluation Window (`promotions/engine.py:34-82`):** Checks `is_active=True`, `starts_at <= now <= ends_at` (null = unbounded), and local weekday membership (`weekday_set()`).

### 1.7 `purchase` — Supplier Purchases & Cost Updates
- **Idempotency (`purchase/services.py:114-121, 189-195`):** Uses unique `client_token` to return existing purchase on double-submit or concurrent race (`IntegrityError`).
- **Cost Price Update (`purchase/services.py:18, 178-184`):** When `UPDATE_COST_ON_PURCHASE = True` (hardcoded default), completing a purchase updates `Product.cost_price` to the latest **discounted taxable cost per unit** (`taxable / qty`, excluding GST).
- **Cancel vs. Delete:** `cancel_purchase()` reverses `PURCHASE` movements with negative `PURCHASE_RETURN` movements and flags negative stock warnings. `delete_purchase()` does the same reversal and then hard-deletes the `Purchase` (cascading items & payments).

### 1.8 `expenses` — Operating Expenses
- **Auto-Seeding:** `ensure_default_categories()` ensures 8 default categories exist.
- **DB Integrity:** SQL `CheckConstraint`s enforce `amount > 0` and require `voided_at`, `voided_by`, and non-empty `void_reason` **if and only if** `status == "voided"`.

### 1.9 `pos` — Billing, Returns, Voids, Credit & EOD
- See Section 2 (Key Functions Table) and Section 3 (Business Logic & Formulas) below.

### 1.10 `dashboard` — Admin KPI Analytics
- **Period Comparison (`dashboard/views.py:86-103`):** Supports `today`, `week` (7d), `days30`, `month` (MTD vs. same day-count last month), `year` (YTD vs. same dates last year), and explicit `?date=YYYY-MM-DD`.
- **Heatmap (`dashboard/views.py:292-312`):** 90-day lookback binned into 8 three-hour buckets × 7 weekdays using local `Asia/Kolkata` time, normalized alpha `0.15 + 0.85 * count / peak`.

### 1.11 `reports` — Modular Report Registry & GST Exports
- **Registry Pattern:** `@register(section, title, uses=(...))` populates `BUILDERS` and `USES` dicts in `reports/registry.py`. All 31 listed reports have registered builders (though `Purchase / Expiration date` returns `[]`).
- **Caps:** HTML page caps at `PAGE_CAP = 5,000` rows; CSV/PDF cap at `CSV_CAP = 50,000` rows (`reports/helpers.py:14-15`).
- **Excel Exports:** `gstr1.py` loads `reports/assets/gstr1_template.xlsx` and fills rows starting at row 5 preserving styles; sets `fullCalcOnLoad = True`. `gstr3b.py` builds a fresh workbook with 3 sheets (`GSTR-3B`, `Outward supplies`, `ITC purchases`) wired with live Excel `SUM`/`SUMIFS` formulas.

### 1.12 `woosync` — Two-Way WooCommerce Synchronization
- **Coalescing Stock Queue (`woosync/stock_sync.py:67-140`):** Every product uses a single idempotency key `pos-stock:{product.pk}`. Multiple rapid POS sales overwrite the same pending job with the latest stock quantity so WooCommerce only receives the final number.
- **Adaptive Batching (`woosync/products.py:1718-1732`):** Batch size stays between `1` and `10`. Halves on any error or request duration `> 8s`; increments by `1` after `10` consecutive clean requests.
- **Quiet Hours (`woosync/products.py:2076-2078`):** If `SyncState.quiet_hours_after` is set and current local time is earlier, stock sync pauses **only when > 100 pending jobs exist** (`pending[100:101].exists()`).
- **Order Stock Reconciliation (`woosync/sync.py:165-204`):** Tracks `WebOrderItem.applied_qty`. Calculates `delta = want - applied_qty` where `want = quantity` if order status ∈ `("processing", "on-hold", "completed")`, else `0`. Completely idempotent!

---

## 2. Key Function Reference Table

| Function Name | File Location | Input | Processing | Output | DB Operations | Dependencies |
|---|---|---|---|---|---|---|
| `compute_bill` | `pos/services.py:92` | `lines`, `bill_kind`, `bill_value` | Pure integer-paise calculation: promo → line discount → proportional bill discount (with remainder loop) → inclusive GST extraction | Dict with per-line & bill totals in paise | None (pure) | `div_round`, `_apply_discount` |
| `create_sale` | `pos/services.py:255` | `user`, `data` dict | Checks `client_token`, validates items/payments/prices, locks products (`order_by("pk")`), fetches active promos, validates `expected_total` (409), enforces cashier discount limit, creates `Sale`, `SaleItem`, `StockMovement`, `Payment` | Result dict for receipt & post-sale screen | Read/Lock `Product`, `StoreSettings`, `Contact`, `InvoiceCounter`; Insert `Sale`, `SaleItem`, `StockMovement`, `Payment` | `rules_for`, `best_discount`, `compute_bill`, `StockMovementManager.bulk_create` |
| `void_sale` | `pos/services.py:451` | `user`, `sale_id`, `reason` | Admin-only; blocks if already voided or has returns; reverses `SALE` movements with `SALE_RETURN`; marks `status="voided"` | Updated `Sale` | Lock `Sale`; insert `StockMovement` reversals; update `Sale` | `StockMovementManager.bulk_create` |
| `create_return` | `pos/services.py:517` | `user`, `sale_id`, `data` dict | Admin-only; `client_token` guard; locks `Sale`; checks remaining returnable qty; last partial return gets exact remainder (avoids rounding drift); restores stock only for tracked sold items | `(SaleReturn, duplicate_bool)` | Lock `Sale`; read `SaleReturnItem` sums; insert `SaleReturn`, `SaleReturnItem`, `StockMovement` | `ReturnCounter.next_return_no`, `div_round` |
| `delete_sale` | `pos/services.py:482` | `user`, `sale_id` | Admin-only; blocks if returns exist; reverses stock if `completed`; deletes `CreditPayment`s & `Sale` | `invoice_no` | Lock `Sale`; insert `StockMovement` reversals; delete `CreditPayment`, `Sale` | `StockMovementManager.bulk_create` |
| `rules_for` | `promotions/engine.py:34` | `product_ids`, `now` | Fetches active `PromotionItem`s matching product/category/brand within date & weekday window | `{product_id: [rule, ...]}` | Read `Product`, `PromotionItem`, `Promotion` | `timezone.localtime` |
| `best_discount` | `promotions/engine.py:14` | `rules`, `price`, `qty_milli` | Evaluates each eligible rule in integer paise; keeps single highest discount capped at `gross` | `(discount_paise, promo_name)` | None (pure) | `div_round` |
| `create_purchase` | `purchase/services.py:114` | `user`, `header`, `lines`, `pay_amount`, `pay_method`, `pay_reference`, `token` | Checks `client_token`; locks `PurchaseCounter`; sums GST into `igst`; bulk-creates items & stock-in; optionally updates `Product.cost_price` | `(purchase, duplicate_bool)` | Insert `Purchase`, `PurchaseItem`, `StockMovement`, `PurchasePayment`; update `Product.cost_price` | `PurchaseCounter.next_purchase_no` |
| `import_product_rows` | `inventory/product_import.py:155` | `rows`, `mapping`, `matching_behavior`, `user` | Per-row `transaction.atomic()`; matches by code/barcode; validates prices (`sale <= mrp`); creates category/brand; writes opening/adjustment `StockMovement` | Summary dict (`created`, `updated`, `skipped`, `failed`, `errors`) | Upsert `Product`, `Category`, `Brand`; insert `StockMovement` | `current_stock`, `import_category_from_string` |
| `serve_recorded_download` | `core/downloads.py:136` | `request`, `file_name`, `content_type`, `producer`, ... | Permission check; cleans expired downloads; creates `PROCESSING` row; writes file safely to `PRIVATE_DOWNLOAD_ROOT`; streams `FileResponse` | `FileResponse` | Insert/update `DownloadHistory`; delete expired rows | `cleanup_expired_downloads`, `resolve_private_path` |
| `build_sections` | `reports/gstr1.py:66` | `sales`, `returns`, `shop_gstin` | Pure Python GSTR-1 aggregator: separates B2B (4A), B2CS (7), CDNR (9B), Nil/Exempt (8), HSN (12), Docs Issued (13); collects warnings | `{"sheets", "summary", "warnings"}` | None (pure) | `pos.gst.split_tax` |
| `build_3b` | `reports/gstr3b.py:29` | `sales`, `returns`, `purchases`, `shop_gstin` | Pure Python GSTR-3B aggregator: outward tax net of returns, ITC eligibility only if supplier has valid GSTIN, state mismatch warnings | `{"outward", "purchases", ..., "totals", "warnings"}` | None (pure) | `gstr1.split_tax` |
| `enqueue_stock_sync_for_products` | `woosync/stock_sync.py:67` | `product_ids`, `dispatch` | Computes `max(0, int(stock) - holdback)`; upserts coalesced `pos-stock:{pk}` job; optionally dispatches inline thread | `queued_count` | Read `WooLink`, `Product` stock, `SyncState`; upsert `ProductSyncJob`; update `WooLink` | `with_stock`, `dispatch_stock_sync` |
| `_send_stock_group` | `woosync/products.py:1864` | `client`, `job_ids`, `batch_size`, `worker_id` | Locks jobs; skips unchanged stock; sends batch `POST /batch` or single `PUT`; verifies echoed ID/manage_stock/qty; adapts batch size | `{"processed", "failed"}` | Lock/update `ProductSyncJob`, `WooLink`, `SyncState`; insert `ProductSyncAttempt` | `WooClient`, `_adapt_stock_batch` |
| `apply_order` | `woosync/sync.py:207` | `payload`, `orders_since` | Filters `orders_since` & ignored statuses; upserts `WebOrder` & `WebOrderItem`; matches customer by `woo_customer_id`/email; calls `reconcile_stock()` | `"new"`, `"updated"`, or `None` | Lock/upsert `WebOrder`, `WebOrderItem`; insert `StockMovement` | `reconcile_stock` |
| `map_products_from_csv` | `woosync/products.py:2122` | `upload` file | Parses UTF-8 WooCommerce CSV; matches simple/variation SKUs uniquely to POS `Product.code`; saves `WooLink` without API calls | Stats dict | Read `Product`; upsert `WooLink` | `csv.DictReader` |

---

## 3. Important Business Logic & Formulas (With Worked Examples)

### 3.1 Integer-Paise Arithmetic & Half-Up Rounding (`pos/services.py:25-32`)
All POS money math converts rupees to **whole integer paise** (`₹1.00 = 100 paise`), percentages to **basis points** (`1% = 100 bp`), and quantities to **milli-units** (`1.000 = 1000`).

```python
def div_round(a, b):
    """a / b rounded half-up, for non-negative whole numbers."""
    return (2 * a + b) // (2 * b)
```
Why? Avoids IEEE-754 floating-point errors (`0.1 + 0.2 != 0.3`) and matches standard retail rounding exactly.

### 3.2 POS Billing, Discount Order & GST-Inclusive Extraction (`pos/services.py:92-141`)

**Step-by-step Formula (per line $i$):**
1. $\text{gross}_i = \text{div\_round}(\text{price}_i \times \text{qty\_milli}_i,\ 1000)$
2. $\text{promo}_i = \min(\text{promo\_discount}_i,\ \text{gross}_i)$ *(applied **first**)*
3. $\text{line\_disc}_i = \text{apply\_discount}(\text{gross}_i - \text{promo}_i,\ \text{disc\_kind}_i,\ \text{disc\_value}_i)$ *(cashier discount applied **after** promo)*
4. $\text{net}_i = \text{gross}_i - \text{promo}_i - \text{line\_disc}_i$
5. **Bill discount:** $\text{bill\_disc} = \text{apply\_discount}(\sum \text{net}_i,\ \text{bill\_kind},\ \text{bill\_value})$
6. **Proportional share:** $\text{share}_i = \lfloor \text{bill\_disc} \times \text{net}_i / \sum \text{net}_j \rfloor$, distributing leftover paise (+1 paisa per line in order) so $\sum \text{share}_i = \text{bill\_disc}$ exactly.
7. $\text{discount}_i = \text{promo}_i + \text{line\_disc}_i + \text{share}_i$
8. $\text{total}_i = \text{gross}_i - \text{discount}_i$
9. **GST included in price:**
   $$\text{tax}_i = \text{div\_round}(\text{total}_i \times \text{gst\_bp}_i,\ 10000 + \text{gst\_bp}_i)$$

**Worked Example:**
- Product price = ₹118.00 (11800 paise, GST 18% = 1800 bp), Qty = 2 (`2000` milli), Promo = 10% (`1000` bp), Cashier line discount = ₹10.00 (`1000` paise), no bill discount.
  1. `gross` = `11800 * 2000 / 1000` = `23600` (₹236.00)
  2. `promo` = `div_round(23600 * 1000, 10000)` = `2360` (₹23.60)
  3. `net_after_promo` = `23600 - 2360` = `21240` (₹212.40)
  4. `line_disc` = `1000` (₹10.00)
  5. `total` = `21240 - 1000` = `20240` (₹202.40)
  6. `tax` = `div_round(20240 * 1800, 11800)` = `3087` paise (**₹30.87** GST included inside ₹202.40; taxable value = **₹171.53**)

### 3.3 Cashier Discount Limit Enforcement (`pos/services.py:328-336`)
```python
manual = calc["discount_total"] - calc["promo_total"]
base = calc["subtotal"] - calc["promo_total"]
max_bp = int(cfg.cashier_max_discount_percent * 100)
if manual * 10000 > max_bp * base:
    raise CheckoutError(...)
```
- Owner-configured **promotions do not count** against the cashier's discount limit.
- Compares cross-multiplied integers (`manual * 10000 > max_bp * base`) to avoid division rounding errors.
- **Note:** Only `manual` discounts are checked — client-supplied `price` overrides are **not** checked against `is_admin_role` or `sale_price` (documented in [TECHNICAL_ISSUES_AND_LIMITATIONS.md](TECHNICAL_ISSUES_AND_LIMITATIONS.md)).

### 3.4 CGST / SGST vs. IGST Splitting (`pos/gst.py:6-9`, `reports/gstr1.py`, `reports/gstr3b.py`)
```python
def split_tax(tax):
    cgst = (tax / 2).quantize(TWO, rounding=ROUND_HALF_UP)
    return cgst, tax - cgst
```
- Ensures `CGST + SGST == total_tax` to the exact paisa (e.g., `₹0.05` splits to `CGST ₹0.03` + `SGST ₹0.02`).
- In **GSTR-1 & GSTR-3B**: Inter-state vs. intra-state is determined by comparing the first 2 digits (state code) of the customer/supplier GSTIN against `StoreSettings.gstin[:2]`. Walk-in/unregistered buyers are always treated as **intra-state**.
- In **Purchases (`purchase/services.py:146`)**: All GST is currently saved under `igst=gst_total` with `cgst=0.00, sgst=0.00`, regardless of the supplier's state!

### 3.5 Purchase Calculation & Cost Price Update (`purchase/services.py:68-74, 178-184`)
Unlike POS (GST-inclusive), **purchases are GST-exclusive**:
- $\text{gross} = \text{ROUND\_HALF\_UP}(\text{qty} \times \text{cost\_price}, 2)$
- $\text{taxable} = \text{gross} - \text{discount}$
- $\text{gst\_amount} = \text{ROUND\_HALF\_UP}(\text{taxable} \times \text{gst\_rate} / 100, 2)$
- $\text{line\_total} = \text{taxable} + \text{gst\_amount}$
- When `UPDATE_COST_ON_PURCHASE = True`, `Product.cost_price` is updated to `taxable / qty`.

### 3.6 Gross Profit & Net Profit (`dashboard/views.py:27-32, 344-348`, `reports/builders_finance.py:118-149`)
- $\text{PROFIT\_SOLD} = (\text{line\_total} - \text{tax\_amount}) - (\text{cost\_price} \times \text{quantity})$
- $\text{PROFIT\_BACK} = (\text{refund\_amount} - \text{tax\_amount}) - (\text{sale\_item.cost\_price} \times \text{quantity})$
- $\text{Gross Profit} = \sum \text{PROFIT\_SOLD} - \sum \text{PROFIT\_BACK}$
- $\text{Net Profit} = \text{Gross Profit} - \sum \text{Active Expenses}$
- Purchases are **intentionally excluded** from Net Profit because product cost is already recognized at sale time via COGS (`SaleItem.cost_price`).

### 3.7 Stock Valuation & Holdback Formula (`inventory/stock.py`, `woosync/stock_sync.py:92-97`)
- **Current POS stock:** $\sum \text{StockMovement.quantity}$ (derived dynamically, never stored as a mutable column).
- **Low stock condition:** `track_stock == True AND is_active == True AND (stock <= 0 OR (min_stock > 0 AND stock <= min_stock))`.
- **WooCommerce pushed quantity:**
  $$\text{woo\_qty} = \begin{cases} \text{None (unmanaged)} & \text{if } \neg \text{track\_stock} \\ 0 & \text{if } \neg \text{is\_active} \\ \max(0, \lfloor \text{stock} \rfloor - \text{holdback\_units}) & \text{otherwise} \end{cases}$$

### 3.8 Partial Return Exactness (`pos/services.py:581-589`)
When returning the final remaining quantity of a `SaleItem` (`r_milli == left_milli`), the system refunds the **exact remaining rupee balance** (`line_paise - paid_back`) and tax balance (`tax_paise - tax_back`) instead of multiplying proportionally, guaranteeing repeated partial returns never refund even 1 paisa more than what the customer paid.

### 3.9 End-of-Day Net Cash (`pos/views.py:521-557`)
- `net_cash = cash_received - cash_refunded + cash_in - cash_out`
- Where `cash_received` = sum of `Payment(method="cash")` + `CreditPayment(method="cash")` for the day.
- *(See [TECHNICAL_ISSUES_AND_LIMITATIONS.md](TECHNICAL_ISSUES_AND_LIMITATIONS.md): voided sales' `Payment` rows are not filtered out in `end_of_day`.)*

### 3.10 Sequential Document Numbering
All document numbers use year-scoped atomic counter tables locked via `select_for_update()`:
- Sale Invoice: `AF-{YEAR}-{NNNN}` (`InvoiceCounter`)
- Sale Return: `AF-R-{YEAR}-{NNNN}` (`ReturnCounter`)
- Purchase: `AF-P-{YEAR}-{NNNN}` (`PurchaseCounter`)
- Expense: `AF-E-{YEAR}-{NNNN}` (`ExpenseCounter`)
- Product Code: `ART-{PK:05d}` (auto-generated on `Product.save()`)
- Contact Code: `CS-{PK:05d}` (auto-generated on `Contact.save()`)
