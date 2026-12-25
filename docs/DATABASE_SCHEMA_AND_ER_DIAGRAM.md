# Artyflakes POS — Database Schema, Models & ER Diagram

> **Document Scope:** Section 5 (Complete Database Architecture: Overview, Model Documentation, ER Diagram, Workflows, Integrity & Migration History)

---

## A. Database Overview

- **Supported Engines (`config/settings.py:109-137`):**
  - **PostgreSQL** (`django.db.backends.postgresql`) — default when `DB_ENGINE` is unset or not `"mysql"`. Drivers: `psycopg` 3.3.8 / `psycopg2-binary` 2.9.13.
  - **MySQL / MariaDB** (`django.db.backends.mysql`) — enabled when `DB_ENGINE=mysql`, using `utf8mb4` charset and `STRICT_TRANS_TABLES` SQL mode. Driver: `mysqlclient` 2.3.2 (with `PyMySQL` fallback shim in `config/__init__.py`).
- **Configuration Source:** `.env` variables `DB_ENGINE`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` *(values redacted)*.
- **Default Primary Key:** `AutoField` (`config/settings.py:21`).
- **Total Custom Models:** **43 concrete models** (+ 1 abstract `TimeStampedModel`) across 10 apps with models (`dashboard` and `reports` define no models).
- **Normalization & Denormalization Design:**
  - Normalized catalog (`Category`, `Brand`, `Unit`, `Product`), contacts (`Contact`), and transaction headers/lines (`Sale`/`SaleItem`, `Purchase`/`PurchaseItem`, `SaleReturn`/`SaleReturnItem`, `WebOrder`/`WebOrderItem`).
  - **Intentional historical snapshots (denormalization):** `SaleItem`, `PurchaseItem`, `SaleReturnItem`, and `Sale.store_info` copy product names, SKUs, HSN codes, units, MRPs, cost prices, GST rates, and store details at transaction time so future catalog/store edits never alter historical invoices or profit reports.
  - **Event-sourced stock:** `Product` has **no** `stock` column; live stock is computed by aggregating `StockMovement.quantity`.
  - **Singletons:** `StoreSettings`, `PrintSettings`, and `SyncState` enforce `pk=1`.

---

## B. Complete Model Documentation

> Common inherited fields from abstract `core.models.TimeStampedModel`: `created_at` (`DateTimeField`, `auto_now_add=True`), `updated_at` (`DateTimeField`, `auto_now=True`).

### 1. `accounts` App

#### `User` → table `accounts_user` (inherits `AbstractUser`)
Purpose: Store staff accounts with POS role differentiation.
| Field | Type | Constraint | Purpose |
|---|---|---|---|
| `id` | AutoField | PK | Primary key |
| *(AbstractUser fields)* | Various | `username` UNIQUE | Standard Django username, password hash, email, name, `is_active`, `is_staff`, `is_superuser`, dates |
| `role` | CharField(20) | Choices: `admin`, `cashier`; default `cashier` | Application RBAC role |
| `phone` | CharField(15) | blank | Optional staff phone |

Property: `is_admin_role` (`is_superuser or role == "admin"`). M2M tables: `accounts_user_groups`, `accounts_user_user_permissions`.

### 2. `core` App

#### `DownloadHistory` → table `core_downloadhistory` *(TimeStampedModel)*
Purpose: Tracks privately generated CSV/PDF/XLSX exports outside `MEDIA_ROOT`.
| Field | Type | Constraint | Purpose |
|---|---|---|---|
| `id` | AutoField | PK | Primary key |
| `user` | FK → `accounts.User` | `CASCADE` | Requesting user |
| `token` | CharField(64) | UNIQUE, default `token_urlsafe(24)` | Download URL token |
| `file_name` | CharField(255) | Required | Display filename |
| `file_type` | CharField(12) | `pdf`/`excel`/`csv`/`zip`/`other` | Icon & filtering category |
| `content_type` | CharField(120) | Default `application/octet-stream` | HTTP MIME type |
| `file_size` | BigIntegerField | Default `0` | Size in bytes |
| `file_path` | CharField(500) | blank | Relative path inside `PRIVATE_DOWNLOAD_ROOT` |
| `source_url` | CharField(500) | blank | Originating request URL |
| `requires_admin` | BooleanField | Default `False` | Restricts visibility/redownload to admins |
| `status` | CharField(20) | `processing`/`completed`/`failed` | Job state |
| `progress` | PositiveSmallIntegerField | Default `0` | 0–100% progress bar |
| `error_message` | CharField(255) | blank | Failure reason |
| `expires_at` | DateTimeField | null, blank | Cleanup cutoff (`DOWNLOAD_EXPIRY_HOURS`, default 168h) |

Indexes: `(user, created_at)`, `(expires_at)`, `(status, created_at)`.

### 3. `storeconfig` App

#### `StoreSettings` → table `storeconfig_storesettings` *(TimeStampedModel, Singleton `pk=1`)*
Fields: `name` (80), `tagline` (120), structured address fields (`street_name`, `building_number`, `additional_street_name`, `plot_identification`, `district`, `postal_code`, `city`, `state_province`, `country` default `"India"`, legacy `address`), `phone` (15, validated), `email`, `gstin` (15, GSTIN validated), `bank_account_number` (34), `bank_details`, `logo` (`ImageField` → `store/`), `receipt_footer` (200), `cashier_max_discount_percent` (`Decimal(5,2)`, 0–100, default `10`), `updated_by` (FK → `User`, `SET_NULL`).

#### `PrintSettings` → table `storeconfig_printsettings` *(TimeStampedModel, Singleton `pk=1`)*
Fields: Receipt options (`receipt_width_mm` default `80`, `r_font_size` default `100`, `r_darkness` default `"extra"`, `r_tax_totals`, `r_item_gst`, `r_summary`, `r_unit`, `r_short_no`, `r_order_no`, `r_decimals`, `r_cust_name`, `r_cust_code`, `r_cust_gstin`, `r_cust_address`), font (`font` default `"Arial Black"`), invoice options (`i_title`, `i_a5`, `i_col_tax`, `i_col_discount`, `i_cust_gstin`, `i_cust_code`, `i_cust_phone`, `i_cust_email`, `i_payments`, `i_footer`, `i_footer_align`), `labels` (`JSONField`), `updated_by` (FK → `User`, `SET_NULL`).

### 4. `people` App

#### `Contact` → table `people_contact` *(TimeStampedModel)*
| Field | Type | Constraint | Purpose |
|---|---|---|---|
| `code` | CharField(30) | UNIQUE, null, blank | Auto `CS-00001` |
| `name` | CharField(200) | Required | Full name / business name |
| `is_customer` / `is_supplier` | BooleanField | defaults `True`/`False` | Role flags (`clean()` requires at least one) |
| `gstin` | CharField(15) | blank, `validate_gstin` | Uppercased 15-char GSTIN |
| `address`, `shipping_address`, `city`, `country` | Text/Char | `country` default `"India"` | Billing & shipping address |
| `phone` | CharField(15) | blank, `db_index=True`, `phone_validator` | Searchable phone (no DB unique constraint!) |
| `email` | EmailField | blank | Email (uniqueness enforced in `ContactForm` only) |
| `notes` | TextField | blank | Free notes |
| `woo_customer_id` | PositiveBigIntegerField | UNIQUE, null, blank | WooCommerce customer mapping |
| `woo_data` | JSONField | default `{}` | Raw WC customer snapshot |
| `is_active` | BooleanField | default `True` | Soft archive flag |
| `is_system` | BooleanField | default `False`, `editable=False` | Protects built-in `Walk-in customer` |

### 5. `inventory` App

| Model | DB Table | Key Fields & Constraints |
|---|---|---|
| `Category` | `inventory_category` | `name` (100), `description`, `parent` (self-FK, `SET_NULL`), `woo_id` (UNIQUE, null), `woo_slug`, `is_active`. **Constraint:** `UniqueConstraint(Coalesce(parent, 0), Lower(name))` (`inventory_category_name_per_parent`). |
| `Brand` | `inventory_brand` | `name` (100, UNIQUE), `is_active`. |
| `Unit` | `inventory_unit` | `code` (10, UNIQUE), `name` (100, UNIQUE), `allow_fraction` (bool, default `True`), `is_active`. |
| `Product` | `inventory_product` | `code` (30, UNIQUE, null; auto `ART-00001`), `name` (200), `category` (FK `SET_NULL`), `brand` (FK `SET_NULL`), `barcode` (64, UNIQUE, null), `hsn_code` (10), `description`, `short_description`, `image` (`products/`), `weight`, `dimensions` (JSON), `attributes` (JSON), `woo_tax_class`, `woo_status`, `woo_tags` (JSON), `woo_images` (JSON), `unit` (10, default `"pcs"`), `track_stock` (bool), `cost_price`, `sale_price`, `mrp` (`Decimal(10,2)` ≥ 0), `gst_rate` (`Decimal(5,2)` 0–100), `min_stock` (PositiveInt), `is_active`. `clean()` enforces `sale_price <= mrp`. |
| `StockMovement` | `inventory_stockmovement` | `product` (FK `PROTECT`), `quantity` (`Decimal(12,3)`, +in / -out), `movement_type` (9 choices: `opening`, `adjustment`, `damage`, `purchase`, `purchase_return`, `sale`, `sale_return`, `web_order`, `web_order_return`), `source` (`pos`/`woocommerce`), `reference` (50), `note` (255), `created_by` (FK `User`, `SET_NULL`). **Index:** `(product, created_at)`. |
| `ProductImage` | `inventory_productimage` | `product` (FK `CASCADE`), `image` (`products/gallery/`), `alt_text`, `sort_order`, `woo_media_id` (UNIQUE, null). |
| `ProductTag` | `inventory_producttag` | `name` (100, UNIQUE), `woo_id` (UNIQUE, null), `description`, `products` (M2M → `Product`, join table `inventory_producttag_products`). |

### 6. `promotions` App

| Model | DB Table | Key Fields & Constraints |
|---|---|---|
| `Promotion` | `promotions_promotion` | `name` (120), `is_active`, `starts_at` (null), `ends_at` (null), `weekdays` (13, comma-separated `"0,2,4"`), `created_by` (FK `User`, `SET_NULL`). |
| `PromotionItem` | `promotions_promotionitem` | `promotion` (FK `CASCADE`), nullable FKs `product`/`category`/`brand` (`CASCADE`), `kind` (`percent`/`amount`), `value` (`Decimal(10,2)`), `min_qty` (`Decimal(12,3)`, null). **CheckConstraint:** `promotion_item_exactly_one_target` ensures exactly one target FK is non-null. |

### 7. `pos` App (11 Models)

| Model | DB Table | Key Fields & Constraints |
|---|---|---|
| `InvoiceCounter` | `pos_invoicecounter` | `year` (UNIQUE), `last_number`. Generates `AF-{year}-{n:04d}`. |
| `ReturnCounter` | `pos_returncounter` | `year` (UNIQUE), `last_number`. Generates `AF-R-{year}-{n:04d}`. |
| `Sale` | `pos_sale` | `invoice_no` (30, UNIQUE), `client_token` (40, UNIQUE, null), `source` (`pos`/`woocommerce`), `external_order_id` (null), `customer` (FK `Contact`, `PROTECT`), `cashier` (FK `User`, `PROTECT`), `status` (`completed`/`voided`), `subtotal`, `bill_discount`, `bill_discount_type`, `bill_discount_value`, `discount_total`, `tax_total`, `total`, `amount_paid`, `change_due` (`Decimal(12,2)`), `note` (255), `store_info` (JSON snapshot), `voided_at`, `voided_by` (FK `User`, `SET_NULL`), `void_reason`. **Index:** `(created_at)`. **Constraint:** `UniqueConstraint(source, external_order_id)`. |
| `SaleItem` | `pos_saleitem` | `sale` (FK `CASCADE`), `product` (FK `PROTECT`), snapshot fields (`product_name`, `product_code`, `hsn_code`, `unit`, `unit_price`, `mrp`, `cost_price`, `gst_rate`), `quantity` (`Decimal(12,3)`), `discount`, `discount_type`, `discount_value`, `bill_discount_share`, `tax_amount`, `line_total`, `promo_discount`, `promo_name`. |
| `Payment` | `pos_payment` | `sale` (FK `CASCADE`), `method` (`cash`/`upi`/`card`/`cheque`/`online`), `amount`, `reference` (60). |
| `CreditPayment` | `pos_creditpayment` | `sale` (FK `PROTECT`), `user` (FK `User`, `PROTECT`), `method`, `amount`, `reference` (60). |
| `SaleReturn` | `pos_salereturn` | `return_no` (30, UNIQUE), `sale` (FK `PROTECT`), `processed_by` (FK `User`, `PROTECT`), `refund_method`, `refund_total`, `tax_total`, `reason` (255), `client_token` (40, UNIQUE, null). |
| `SaleReturnItem` | `pos_salereturnitem` | `sale_return` (FK `CASCADE`), `sale_item` (FK `PROTECT`), `product` (FK `PROTECT`), `product_name`, `quantity`, `refund_amount`, `tax_amount`. |
| `HeldSale` | `pos_heldsale` | `user` (FK `User`, `CASCADE`), `customer` (FK `Contact`, `SET_NULL`), `data` (JSON cart snapshot), `item_count`, `total`. |
| `DrawerEvent` | `pos_drawerevent` | `user` (FK `User`, `PROTECT`), `reason` (120). |
| `CashMovement` | `pos_cashmovement` | `user` (FK `User`, `PROTECT`), `direction` (`in`/`out`), `amount`, `reason` (60), `note` (60). |

### 8. `purchase` App

| Model | DB Table | Key Fields & Constraints |
|---|---|---|
| `PurchaseCounter` | `purchase_purchasecounter` | `year` (UNIQUE), `last_number`. Generates `AF-P-{year}-{n:04d}`. |
| `Purchase` | `purchase_purchase` | `client_token` (40, UNIQUE, null), `purchase_no` (40, UNIQUE), `supplier` (FK `Contact`, `PROTECT`), `supplier_invoice_no` (80), `purchase_date`, `subtotal`, `discount_total`, `taxable_amount`, `cgst`, `sgst`, `igst`, `grand_total`, `amount_paid`, `outstanding_amount` (`Decimal(14,2)`), `status` (`draft`/`completed`/`cancelled`), `notes`, `created_by` (FK `User`, `PROTECT`), `cancelled_by` (FK `User`, `SET_NULL`), `cancel_reason`. **Index:** `(supplier, purchase_date)`. |
| `PurchaseItem` | `purchase_purchaseitem` | `purchase` (FK `CASCADE`), `product` (FK `PROTECT`), snapshot fields, `quantity`, `cost_price`, `discount`, `gst_rate`, `taxable_amount`, `gst_amount`, `total_amount`. |
| `PurchasePayment` | `purchase_purchasepayment` | `purchase` (FK `CASCADE`), `method` (`cash`/`upi`/`card`/`bank_transfer`), `amount`, `payment_date`, `reference`, `notes`, `recorded_by` (FK `User`, `PROTECT`), `created_at`. |

### 9. `expenses` App

| Model | DB Table | Key Fields & Constraints |
|---|---|---|
| `ExpenseCategory` | `expenses_expensecategory` | `name` (80, UNIQUE), `is_active`. |
| `ExpenseCounter` | `expenses_expensecounter` | `year` (UNIQUE), `last_number`. Generates `AF-E-{year}-{n:04d}`. |
| `Expense` | `expenses_expense` | `expense_no` (40, UNIQUE), `expense_date`, `category` (FK `PROTECT`), `amount` (`Decimal(14,2)`), `payment_method` (`cash`/`upi`/`card`/`bank_transfer`), `payee`, `reference`, `note`, `status` (`active`/`voided`), `voided_at`, `voided_by` (FK `User`, `PROTECT`), `void_reason`, `created_by` (FK `User`, `PROTECT`), `client_token` (40, UNIQUE, null). **CheckConstraints:** `expense_amount_positive`, `expense_void_fields_match_status`. |

### 10. `woosync` App (11 Models)

| Model | DB Table | Key Fields & Constraints |
|---|---|---|
| `SyncState` | `woosync_syncstate` | Singleton (`pk=1`): `is_enabled`, `holdback_units`, `orders_since`, `orders_cursor`, `orders_page`, `products_cursor`, `customers_cursor`, `running_since`, `last_run_at`, `last_ok_at`, `last_ok`, `last_message`, `circuit_open_until`, `circuit_reason`, `is_paused`, `dry_run`, `stock_batch_size`, `clean_stock_requests`, `stock_worker_lock_until`, `stock_worker_token`, `stock_last_success_at`, `stock_last_error`, `orders_last_polled_at`, `quiet_hours_after`. |
| `WooLink` | `woosync_woolink` | `product` (**OneToOne** → `Product`, `CASCADE`), `sell_online`, `woo_product_id`, `woo_variation_id` (UNIQUE, null), `woo_type`, `last_pushed_qty`, `last_pushed_at`, `last_synced_at`, `woo_modified`, `woo_stock_quantity`, `woo_stock_status`, `woo_current_price`, `stock_sync_origin`, `stock_sync_at`, `sync_status`, `sync_error`, `needs_review`, `woo_category_ids`, `woo_image_ids`, `last_synced_data`. **Constraint:** `UniqueConstraint(woo_product_id)` where `woo_variation_id IS NULL`. |
| `ProductSyncJob` | `woosync_productsyncjob` | `product` (FK `SET_NULL`), `woo_product_id`, `woo_variation_id`, `stock_quantity`, `direction` (`pos`/`woocommerce`), `event_type`, `idempotency_key` (100, UNIQUE), `payload` (JSON), `status` (`pending`/`processing`/`failed`/`done`/`review`), `attempts`, `available_at`, `locked_until`, `locked_by`, `last_error`, timestamps. **3 Indexes** on status/available/locked_until/direction/event_type. |
| `ProductSyncAttempt` | `woosync_productsyncattempt` | `job` (FK `CASCADE`), `attempt_number`, `attempted_at`, `succeeded`, `product_name`, `sku`, `woo_product_id`, `woo_variation_id`, `endpoint`, `http_status`, `requested_stock_quantity`, `dry_run`, `response_body`, `error`. |
| `WooRequestHour` | `woosync_woorequesthour` | `hour` (UNIQUE), `request_count`, `error_count`. |
| `ProductSyncConflict` | `woosync_productsyncconflict` | `product` (FK `CASCADE`), `field_name`, `pos_value` (JSON), `woo_value` (JSON), `detected_at`, `resolved_at`, `resolution`. |
| `WooVariableProduct` | `woosync_woovariableproduct` | `woo_id` (UNIQUE), `name`, `sku`, `status`, prices, stock, description, images, attributes, `raw_data`. |
| `WooProductVariation` | `woosync_wooproductvariation` | `parent` (FK `WooVariableProduct`, `CASCADE`), `woo_id` (UNIQUE), `sku`, `status`, prices, stock, `image`, `attributes`, `raw_data`, `is_active`. |
| `WebOrder` | `woosync_weborder` | `woo_id` (UNIQUE), `number`, `status`, `woo_created`, `woo_modified`, `customer_woo_id`, `customer` (FK `Contact`, `SET_NULL`), customer details, payment details, totals, `financial_data` (JSON), `woo_payload` (JSON), `customer_note`, `handled`, `handled_by` (FK `User`, `SET_NULL`), `handled_at`. **Index:** `(status)`. |
| `WebOrderItem` | `woosync_weborderitem` | `order` (FK `CASCADE`), `woo_line_id`, `woo_product_id`, `woo_variation_id`, `product` (FK `Product`, `PROTECT`), `name`, `sku`, `quantity`, `unit_price`, `subtotal`, `line_total`, `tax_total`, `woo_payload`, `applied_qty`. **Constraint:** `UniqueConstraint(order, woo_line_id)`. |
| `SyncRun` | `woosync_syncrun` | `trigger`, `sync_type`, `started_at`, `finished_at`, `ok`, order/stock/record counters, `summary`. |

---

## C. Entity-Relationship (ER) Diagram (Verified From Models)

```mermaid
erDiagram
    ACCOUNTS_USER ||--o{ CORE_DOWNLOADHISTORY : requests
    ACCOUNTS_USER ||--o{ STORECONFIG_STORESETTINGS : updates
    ACCOUNTS_USER ||--o{ STORECONFIG_PRINTSETTINGS : updates
    ACCOUNTS_USER ||--o{ POS_SALE : cashiers
    ACCOUNTS_USER ||--o{ POS_SALE : voids
    ACCOUNTS_USER ||--o{ POS_CREDITPAYMENT : collects
    ACCOUNTS_USER ||--o{ POS_SALERETURN : processes
    ACCOUNTS_USER ||--o{ POS_HELDSALE : saves
    ACCOUNTS_USER ||--o{ POS_DRAWEREVENT : opens
    ACCOUNTS_USER ||--o{ POS_CASHMOVEMENT : records
    ACCOUNTS_USER ||--o{ PURCHASE_PURCHASE : creates
    ACCOUNTS_USER ||--o{ PURCHASE_PURCHASEPAYMENT : records
    ACCOUNTS_USER ||--o{ EXPENSES_EXPENSE : creates
    ACCOUNTS_USER ||--o{ INVENTORY_STOCKMOVEMENT : creates
    ACCOUNTS_USER ||--o{ PROMOTIONS_PROMOTION : creates
    ACCOUNTS_USER ||--o{ WOOSYNC_WEBORDER : handles

    INVENTORY_CATEGORY ||--o{ INVENTORY_CATEGORY : parent_of
    INVENTORY_CATEGORY ||--o{ INVENTORY_PRODUCT : categorizes
    INVENTORY_BRAND ||--o{ INVENTORY_PRODUCT : brands
    INVENTORY_PRODUCT ||--o{ INVENTORY_STOCKMOVEMENT : tracks
    INVENTORY_PRODUCT ||--o{ INVENTORY_PRODUCTIMAGE : gallery
    INVENTORY_PRODUCT }o--o{ INVENTORY_PRODUCTTAG : tagged_with

    PEOPLE_CONTACT ||--o{ POS_SALE : buys
    PEOPLE_CONTACT ||--o{ POS_HELDSALE : held_for
    PEOPLE_CONTACT ||--o{ PURCHASE_PURCHASE : supplies
    PEOPLE_CONTACT ||--o{ WOOSYNC_WEBORDER : places

    POS_SALE ||--o{ POS_SALEITEM : contains
    POS_SALE ||--o{ POS_PAYMENT : paid_by
    POS_SALE ||--o{ POS_CREDITPAYMENT : credit_paid_by
    POS_SALE ||--o{ POS_SALERETURN : returned_by
    INVENTORY_PRODUCT ||--o{ POS_SALEITEM : sold_as
    POS_SALERETURN ||--o{ POS_SALERETURNITEM : contains
    POS_SALEITEM ||--o{ POS_SALERETURNITEM : returned_as
    INVENTORY_PRODUCT ||--o{ POS_SALERETURNITEM : returned_product

    PURCHASE_PURCHASE ||--o{ PURCHASE_PURCHASEITEM : contains
    PURCHASE_PURCHASE ||--o{ PURCHASE_PURCHASEPAYMENT : paid_by
    INVENTORY_PRODUCT ||--o{ PURCHASE_PURCHASEITEM : bought_as

    EXPENSES_EXPENSECATEGORY ||--o{ EXPENSES_EXPENSE : classifies

    PROMOTIONS_PROMOTION ||--o{ PROMOTIONS_PROMOTIONITEM : defines
    INVENTORY_PRODUCT ||--o{ PROMOTIONS_PROMOTIONITEM : targets
    INVENTORY_CATEGORY ||--o{ PROMOTIONS_PROMOTIONITEM : targets
    INVENTORY_BRAND ||--o{ PROMOTIONS_PROMOTIONITEM : targets

    INVENTORY_PRODUCT ||--o| WOOSYNC_WOOLINK : linked_to
    INVENTORY_PRODUCT ||--o{ WOOSYNC_PRODUCTSYNCJOB : queues
    INVENTORY_PRODUCT ||--o{ WOOSYNC_PRODUCTSYNCCONFLICT : conflicts
    INVENTORY_PRODUCT ||--o{ WOOSYNC_WEBORDERITEM : matches
    WOOSYNC_PRODUCTSYNCJOB ||--o{ WOOSYNC_PRODUCTSYNCATTEMPT : logs
    WOOSYNC_WOOVARIABLEPRODUCT ||--o{ WOOSYNC_WOOPRODUCTVARIATION : has_variations
    WOOSYNC_WEBORDER ||--o{ WOOSYNC_WEBORDERITEM : contains
```

*(Note: Standalone tables with no FKs: `pos_invoicecounter`, `pos_returncounter`, `purchase_purchasecounter`, `expenses_expensecounter`, `inventory_unit`, `woosync_syncstate`, `woosync_syncrun`, `woosync_woorequesthour`.)*

---

## D. Database Workflow Example (Actual POS Sale)

```text
Cashier clicks "Complete Sale" (static/js/pos.js)
  → POST /api/checkout/ (JSON payload with client_token & expected_total)
  → pos.views.checkout() validates session lock & JSON shape
  → pos.services.create_sale()
       ├─ SELECT pos_sale WHERE client_token = ... (idempotency check)
       ├─ BEGIN TRANSACTION (transaction.atomic())
       ├─ SELECT storeconfig_storesettings WHERE id = 1
       ├─ SELECT inventory_product ... ORDER BY id FOR UPDATE (deadlock-safe row lock)
       ├─ SELECT promotions_promotionitem JOIN promotions_promotion (active rules)
       ├─ SELECT inventory_unit WHERE allow_fraction = FALSE
       ├─ SELECT pos_invoicecounter WHERE year = 2026 FOR UPDATE → UPDATE last_number + 1
       ├─ INSERT INTO pos_sale
       ├─ BULK INSERT INTO pos_saleitem (snapshot prices/costs/GST)
       ├─ BULK INSERT INTO inventory_stockmovement (negative quantities)
       │    └─ StockMovementManager.bulk_create() registers transaction.on_commit() hook
       ├─ BULK INSERT INTO pos_payment (net cash after change)
       └─ COMMIT TRANSACTION
  → Post-commit callback triggers woosync.stock_sync.enqueue_stock_sync_for_products()
       └─ UPSERT woosync_productsyncjob (idempotency_key = "pos-stock:{product_id}")
  → HTTP 200 JSON receipt returned to browser → Post-sale screen displayed
```

---

## E. Database Integrity & Migration History

### Integrity Summary
- **Cascading Deletes (`CASCADE`):** Child line items (`SaleItem`, `Payment`, `SaleReturnItem`, `PurchaseItem`, `PurchasePayment`, `WebOrderItem`, `PromotionItem`, `ProductImage`, `ProductSyncAttempt`, `WooLink`, `HeldSale`, `DownloadHistory`, `WooProductVariation`).
- **Protected Deletes (`PROTECT`):** Prevent accidental orphan financial history on `Product` (referenced by `StockMovement`, `SaleItem`, `PurchaseItem`, `WebOrderItem`, `SaleReturnItem`), `Contact` (referenced by `Sale`, `Purchase`), `Sale` (referenced by `SaleReturn`, `CreditPayment`), `ExpenseCategory` (referenced by `Expense`), and `User` (referenced by `Sale`, `Purchase`, `Expense`, `CashMovement`, `DrawerEvent`, `CreditPayment`, `SaleReturn`).
  - *Exception:* `inventory/views.py:bulk_purge_products` intentionally deletes child line items first to bypass `PROTECT` and permanently purge products, leaving invoice/purchase headers and totals unchanged (**data consistency risk**).
- **Potential Duplicate / Consistency Risks:**
  - `Contact.phone` and `Contact.email` have **no DB-level unique constraints** (only form-level checks).
  - `Product.unit` is a `CharField(10)` rather than a ForeignKey to `Unit`, so deleting/renaming codes isn't FK-protected (guarded in `UnitDelete` view only).
  - `Sale` and `Purchase` store calculated totals alongside line items; `bulk_purge_products` can make `Sale.total != SUM(SaleItem.line_total)`.
  - `Expense.amount` has `MinValueValidator(0.01)` + SQL `CheckConstraint(amount__gt=0)` — strong.

### Migration History (46 Migration Files)
- `accounts`: `0001_initial` (User)
- `core`: `0001_initial` (DownloadHistory)
- `expenses`: `0001_initial` (ExpenseCategory, ExpenseCounter, Expense + CheckConstraints)
- `inventory`: `0001`–`0009` (initial Category/Product → `barcode_image` added then removed in `0003` when `StockMovement` & `track_stock` added → `Brand`/`Unit` + `RunPython` seed in `0005` → `web_order` movement types in `0006` → Woo fields, `ProductImage`, `ProductTag` in `0007`–`0008` → functional unique constraint on `Category` in `0009`)
- `people`: `0001`–`0003` (Contact → AutoField → `shipping_address`, `woo_customer_id`, `woo_data`)
- `pos`: `0001`–`0010` (Invoice/Sale/SaleItem/Payment → ReturnCounter/SaleReturn/void fields in `0002` → `store_info` snapshot in `0004` → `HeldSale`/`DrawerEvent` + extra payment methods in `0005` → promo snapshot fields in `0006` → `CashMovement` in `0007` → `CreditPayment` in `0008` → `source`/`external_order_id` unique constraint in `0009` → bill/item discount type & share fields in `0010`)
- `promotions`: `0001`–`0002` (Promotion/PromotionItem → category/brand targets + CheckConstraint)
- `purchase`: `0001`–`0002` (Purchase/Items/Payments/Counter → `client_token` idempotency)
- `storeconfig`: `0001`–`0006` (StoreSettings → structured address fields in `0002` → PrintSettings in `0003` → darkness/font size/default `RunPython` migrations in `0004`–`0006`)
- `woosync`: `0001`–`0011` (initial 5 models → `orders_failed` → financial snapshot → cursors/jobs/conflicts → variable products & variations → variation-to-POS mapping in `0006` → `ProductSyncAttempt` in `0007` → `WooRequestHour`, circuit breaker, dry-run, quiet hours in `0008` → worker token & job leases in `0009`–`0011`)
