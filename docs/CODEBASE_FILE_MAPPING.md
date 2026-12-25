# Artyflakes POS — Codebase Folder Structure & Feature-to-File Mapping

> **Document Scope:** Section 2 (Complete Project Folder Structure) and Section 3 (Feature-to-File Mapping)

---

## 1. Complete Project Folder Structure

```text
deployment_ready/
├── manage.py
├── passenger_wsgi.py
├── requirements.txt
├── .env                          # Excluded from documentation contents (secrets redacted)
├── README_DEPLOY.md
├── DEPLOYMENT_CHECKLIST.md
├── IMPLEMENTATION_REPORT.md
├── config/                       # Project configuration package
│   ├── __init__.py               # PyMySQL fallback shim for shared hosting
│   ├── settings.py               # All Django settings, DB switching, WOOSYNC config
│   ├── urls.py                   # Root URL router
│   ├── wsgi.py                   # Standard WSGI entry point
│   └── asgi.py                   # Standard ASGI entry point
├── accounts/                     # Custom User model & authentication views
├── core/                         # Base model, private downloads, PDF-1.4, PWA
│   └── management/commands/cleanup_downloads.py
├── dashboard/                    # Admin KPI dashboard & Chart.js statistics API
├── expenses/                     # Operating expenses & categories
├── inventory/                    # Products, categories, brands, units, stock ledger, barcodes
│   └── utils/barcode_generator.py
├── people/                       # Unified Customer & Supplier contacts
├── pos/                          # POS billing, receipts, invoices, returns, voids, credit, EOD
├── promotions/                   # Auto-discount promotion engine & CRUD
├── purchase/                     # Supplier purchases, payments, stock-in, reversals
├── reports/                      # 31 business reports, GSTR-1 & GSTR-3B Excel exports
│   └── assets/gstr1_template.xlsx
├── storeconfig/                  # Singleton StoreSettings, PrintSettings, staff users CRUD
├── woosync/                      # Two-way WooCommerce REST/webhook sync & job queue
│   └── management/commands/      # 6 bounded worker command modules
├── templates/                    # 55 HTML templates + sw.js (grouped by app + base/403/404)
├── static/
│   ├── css/                      # 11 CSS stylesheets
│   ├── js/                       # 8 JavaScript files (7 active, 1 unused)
│   └── pwa/                      # 4 PNG app icons (192, 512, maskable-512, apple-touch)
├── media/                        # Runtime uploaded product images, logos, barcode PNGs
├── private_downloads/            # Runtime private generated CSV/PDF/XLSX exports (outside MEDIA_ROOT)
└── docs/                         # Generated technical documentation (this folder)
```

---

## 2. Directory & File Responsibility Matrix

| File / Folder | Responsibility | Important Logic | Connected Modules |
|---|---|---|---|
| `manage.py` | Django CLI entry point | Sets `DJANGO_SETTINGS_MODULE='config.settings'` | All apps |
| `passenger_wsgi.py` | GoDaddy cPanel Phusion Passenger WSGI entry | Optional `request_trace.txt` logging via `DJANGO_WSGI_TRACE=1` | `config.settings` |
| `requirements.txt` | Python package manifest | Pins Django `6.1.3`, `psycopg`, `mysqlclient`, `openpyxl`, `pillow`, `python-barcode`, `whitenoise`, `python-dotenv` | Environment setup |
| `config/__init__.py` | MySQL driver fallback | Installs `pymysql` as `MySQLdb` if `mysqlclient` is missing | `config.settings` |
| `config/settings.py` | Central configuration | Dual PostgreSQL/MySQL config, `AUTH_USER_MODEL`, WhiteNoise, HTTPS flags, `WOOSYNC` tuning dict | All apps |
| `config/urls.py` | Root URL dispatch | Mounts 12 custom apps + PWA routes + admin + optional media serving | All apps |
| `accounts/models.py` | Custom user model | `User(AbstractUser)` with `role` (`admin`/`cashier`), `phone`, `is_admin_role` property | All apps |
| `accounts/views.py` | Auth views | `StaffLoginView` (remember me 14d vs browser session), `csrf_failure` auto-retry redirect on login | `storeconfig`, `templates/accounts/login.html` |
| `accounts/urls.py` | Auth routing | `/accounts/login/`, `/accounts/logout/` | `config/urls.py` |
| `core/models.py` | Shared base & downloads | Abstract `TimeStampedModel`; `DownloadHistory` model with token, status, expiry | Inherited by 10 apps |
| `core/permissions.py` | Access control mixin | `AdminRequiredMixin` (`UserPassesTestMixin`) checking `user.is_admin_role` | `storeconfig`, `people`, `inventory`, `purchase`, `promotions`, `expenses`, `reports` |
| `core/dates.py` | Timezone date helpers | `local_day_start()`, `local_day_bounds()` for `Asia/Kolkata` aware range queries | `dashboard`, `pos`, `reports` |
| `core/downloads.py` | Private file export manager | `serve_recorded_download()`, path-traversal guard, streaming `write_csv_to_file()`, expiry cleanup | `people`, `inventory`, `purchase`, `expenses`, `pos`, `reports` |
| `core/pdf.py` | Dependency-free PDF writer | Custom PDF-1.4 `_Canvas`, `build_bill_pdf()`, `build_report_pdf()` | `pos`, `reports` |
| `core/views.py` | Downloads & PWA views | Download list/recent JSON/file/clear + `pwa_manifest`, `pwa_service_worker`, `pwa_offline` | `templates/core/`, `templates/pwa/` |
| `core/management/commands/cleanup_downloads.py` | Download cleanup CLI | Drains expired `DownloadHistory` rows & disk files | `core.downloads` |
| `dashboard/views.py` | Analytics dashboard | `home()`, `sales_statistics()` JSON, `inr()` formatter, `PROFIT_SOLD`/`PROFIT_BACK`, `_heatmap()` | `pos`, `purchase`, `expenses`, `inventory`, `people`, `reports` |
| `expenses/models.py` | Expense schema | `ExpenseCategory`, `ExpenseCounter`, `Expense` with SQL `CheckConstraint`s | `dashboard`, `reports` |
| `expenses/services.py` | Expense business logic | Auto-seeds default categories; `create_expense` (idempotent), `void_expense`, category CRUD | `expenses/views.py` |
| `expenses/views.py` | Expense views | List, create, detail, void, CSV export, category CRUD (all admin-only) | `expenses/services.py`, `core/downloads.py` |
| `inventory/models.py` | Catalog & stock ledger | `Category` (self-FK), `Brand`, `Unit`, `Product`, `StockMovement` (+ custom manager), `ProductImage`, `ProductTag` | `pos`, `purchase`, `promotions`, `woosync`, `reports` |
| `inventory/stock.py` | Stock query helpers | `with_stock()` annotation, `low_stock()`, `current_stock()`, `stock_status()`, `qty_fmt()` | `inventory`, `pos`, `purchase`, `dashboard`, `reports`, `woosync` |
| `inventory/search.py` | Product search ranking | Tokenized `AND` search across `name`, `code`, `barcode` with exact-match ranking | `inventory/views.py`, `pos/views.py`, `woosync/views.py` |
| `inventory/product_import.py` | CSV bulk importer | Header alias mapping, hierarchy parsing, row-level atomic upsert + opening/adjustment stock | `inventory/views.py` |
| `inventory/utils/barcode_generator.py` | CODE128 PNG generator | SHA-256 cached filenames in `media/barcodes/`, `generate_barcode()`, `validate_barcode()` | `inventory/views.py`, `inventory/forms.py` |
| `inventory/views.py` | Inventory views (1,131 lines) | Products CRUD, bulk delete/archive, **bulk purge**, CSV I/O, barcode APIs, categories/brands/units, stock list/quick-edit/entries/movements, price tags | `pos`, `purchase`, `woosync`, `core/downloads.py` |
| `people/models.py` | Contacts schema | `Contact` (`is_customer`, `is_supplier`, `is_system` Walk-in, `woo_customer_id`), `validate_gstin`, `phone_validator` | `pos`, `purchase`, `dashboard`, `reports`, `woosync`, `storeconfig` |
| `people/views.py` | Contact CRUD views | List, filter, export CSV, create, update, archive-on-delete, bulk delete (admin-only) | `people/forms.py`, `core/downloads.py` |
| `pos/models.py` | POS schema (11 models) | `InvoiceCounter`, `ReturnCounter`, `Sale`, `SaleItem`, `Payment`, `CreditPayment`, `SaleReturn`, `SaleReturnItem`, `HeldSale`, `DrawerEvent`, `CashMovement` | `dashboard`, `reports`, `inventory` |
| `pos/gst.py` | Tax split helper | `split_tax()` half-and-half CGST/SGST rounding | `reports/gstr1.py`, `reports/builders_sales.py` |
| `pos/services.py` | POS money & checkout engine | Integer-paise `compute_bill()`, `create_sale()`, `void_sale()`, `delete_sale()`, `create_return()`, `delete_return()` | `promotions/engine.py`, `inventory`, `people`, `storeconfig` |
| `pos/views.py` | POS views & APIs (1,036 lines) | Screen, search, checkout, receipt/invoice HTML+PDF, sales list/detail/void/return/delete, credit payments, EOD, held sales, drawer, cash move, lock/unlock, print settings | `pos/services.py`, `core/pdf.py`, `woosync.models`, `storeconfig.printing` |
| `promotions/models.py` | Promotion rules schema | `Promotion` (date/weekday window), `PromotionItem` (SQL CheckConstraint: exactly 1 target) | `promotions/engine.py` |
| `promotions/engine.py` | Discount matcher | `rules_for()`, `best_discount()` in integer basis points/paise (best rule wins, no stacking) | `pos/services.py`, `pos/views.py` |
| `promotions/services.py` | Promotion validation | `parse_items()`, `save_promotion()` | `promotions/views.py` |
| `purchase/models.py` | Purchase schema | `PurchaseCounter`, `Purchase`, `PurchaseItem`, `PurchasePayment` | `dashboard`, `reports`, `inventory` |
| `purchase/services.py` | Purchase engine | `create_purchase()` (idempotent, updates cost price, creates stock-in), `add_payment()`, `cancel_purchase()`, `delete_purchase()` | `inventory`, `people` |
| `purchase/views.py` | Purchase views | List, detail, create, add payment, cancel, delete, CSV export (all admin-only) | `purchase/services.py`, `core/downloads.py` |
| `reports/registry.py` | Report catalog | Defines 8 sections & 31 report slugs via `@register` decorator | `reports/views.py`, `builders_*.py` |
| `reports/helpers.py` | Report framework | `Params` filter parser, `Col`, `Report` renderer (HTML/CSV caps: 5k/50k), CSV formula sanitizer `safe()` | All `builders_*.py`, `reports/views.py` |
| `reports/builders_*.py` | 5 report builder modules | `customer` (3), `finance` (2), `purchase` (10), `sales` (10), `stock` (6) = 31 builders | `dashboard`, `pos`, `purchase`, `expenses`, `inventory` |
| `reports/gstr1.py` | GSTR-1 Excel generator | Pure-Python section builder (B2B, B2CS, CDNR, Exemp, HSN, Docs) + OpenPyXL template writer | `reports/assets/gstr1_template.xlsx`, `pos`, `storeconfig` |
| `reports/gstr3b.py` | GSTR-3B Excel generator | Pure-Python tables 3.1/3.2/4/5 builder + Excel formula workbook writer | `reports/gstr1.py`, `purchase` |
| `reports/views.py` | Report views | `ReportIndex`, `ReportView` (HTML/CSV/PDF), `Gstr1Page`/`Download`, `Gstr3bPage`/`Download` | `core/downloads.py`, `core/pdf.py` |
| `storeconfig/models.py` | Singleton settings | `StoreSettings(pk=1)` & `PrintSettings(pk=1)` | `pos`, `reports`, `context_processors.py` |
| `storeconfig/printing.py` | Print options validator | Pure-Python schema (`FONTS`, `DARKNESS`, `LABEL_DEFAULTS`, `clean_payload()`) | `storeconfig/models.py`, `pos/views.py` |
| `storeconfig/forms.py` | Settings & user forms | `StoreSettingsForm`, `StoreUserCreateForm`, `StoreUserUpdateForm` | `storeconfig/views.py` |
| `storeconfig/views.py` | Config & user management | Store settings edit + staff CRUD, password change, toggle active, protected delete | `accounts.User` |
| `storeconfig/context_processors.py` | Global template vars | Injects `store_name`, `store_logo_url` for authenticated users | `templates/base.html` |
| `woosync/models.py` | WooCommerce schema (11 models) | `SyncState`, `WooLink`, `ProductSyncJob`, `ProductSyncAttempt`, `WooRequestHour`, `ProductSyncConflict`, `WooVariableProduct`, `WooProductVariation`, `WebOrder`, `WebOrderItem`, `SyncRun` | `inventory`, `people`, `pos` |
| `woosync/client.py` | REST API v3 client | Stdlib `urllib`, Basic/Query auth, redaction, retries, throttling, circuit breaker, `WooRequestHour` | `woosync/sync.py`, `woosync/products.py`, `woosync/views.py` |
| `woosync/signals.py` | Model change listeners | Captures `Product`, `StockMovement`, `Category` changes; enqueues sync jobs on commit | `inventory.models` |
| `woosync/stock_sync.py` | Queue & worker loop | `schedule_stock_sync()`, coalescing `enqueue_stock_sync_for_products()`, DB lease `run_worker_loop()` | `inventory.models`, `woosync/management/commands/` |
| `woosync/sync.py` | Order sync & orchestrator | `apply_order()`, `reconcile_stock()`, `import_orders()`, `poll_orders_if_due()`, `run_sync()` | `inventory`, `people`, `woosync/products.py` |
| `woosync/products.py` | Catalog & batch sync (2,263 lines) | Category/tag/customer/product import, conflict detection, adaptive stock batching, CSV SKU mapper | `inventory`, `people` |
| `woosync/views.py` | Sync UI, webhook & HTTP worker | Admin dashboard, controls, manual map, CSV import, conflict resolution, staff WebOrder views, HMAC webhook, token-protected `/woo/worker/run/` | `inventory`, `people` |
| `woosync/management/commands/` | CLI workers (6 files) | `_worker_cmd.py`, `sync_woo`, `sync_woo_stock`, `sync_woo_orders`, `sync_woo_products`, `process_woo_jobs` | `woosync/stock_sync.py`, `woosync/sync.py` |
| `static/js/pos_billing.js` | **Unused legacy JS** | Old 640-line POS client script — referenced by **zero** templates | None |

---

## 3. Feature-to-File Mapping

### Summary Table (All Implemented & Partial Features)

| Feature | Frontend File(s) | Backend File(s) | Model(s) | Primary URL(s) | Status |
|---|---|---|---|---|---|
| Staff Login / Logout & CSRF Recovery | `templates/accounts/login.html` | `accounts/views.py`, `accounts/urls.py` | `accounts.User` | `/accounts/login/`, `/accounts/logout/` | **Implemented** |
| Admin KPI Dashboard & Charts | `templates/dashboard/home.html`, `static/css/dashboard.css` | `dashboard/views.py` | `Sale`, `SaleReturn`, `Purchase`, `Expense`, `Product`, `Contact` | `/dashbord/`, `/dashbord/sales-statistics/` | **Implemented** *(Purchase Return card placeholder `—`)* |
| POS Billing & Checkout | `templates/pos/screen.html`, `static/js/pos.js`, `static/css/pos.css` | `pos/views.py`, `pos/services.py` | `Sale`, `SaleItem`, `Payment`, `InvoiceCounter`, `StockMovement`, `StoreSettings` | `/`, `/api/products/`, `/api/checkout/` | **Implemented** *(`F7 Transfer` disabled)* |
| Automatic Promotions on Checkout | `static/js/pos.js`, `templates/promotions/*.html` | `promotions/engine.py`, `promotions/services.py`, `promotions/views.py` | `Promotion`, `PromotionItem` | `/promotions/`, `/api/promotions/` | **Implemented** |
| Held / Saved Sales (`F9`) | `templates/pos/screen.html`, `static/js/pos-extras.js` | `pos/views.py` | `HeldSale` | `/api/held/*` | **Implemented** |
| Cash Drawer Log & Cash In/Out | `templates/pos/screen.html`, `static/js/pos-extras.js` | `pos/views.py` | `DrawerEvent`, `CashMovement` | `/api/drawer/`, `/api/cash-movements/` | **Implemented** |
| POS Screen Lock / Unlock | `templates/pos/screen.html`, `static/js/pos-extras.js` | `pos/views.py` | Session (`pos_locked`) + `User` | `/api/lock/`, `/api/unlock/` | **Implemented** |
| Receipt, Invoice, PDF & WhatsApp Share | `templates/pos/receipt.html`, `invoice.html`, `static/js/pos-done.js`, `static/css/bill.css` | `pos/views.py`, `core/pdf.py`, `core/downloads.py` | `Sale`, `SaleItem`, `Payment`, `PrintSettings`, `DownloadHistory` | `/receipt/<pk>/`, `/invoice/<pk>/`, `.../pdf/` | **Implemented** *(Email tile disabled; some print toggles unused in templates)* |
| Print Settings Dialog | `templates/pos/screen.html`, `static/js/pos-extras.js` | `pos/views.py`, `storeconfig/printing.py` | `PrintSettings` | `/api/print-settings/` | **Partially Implemented** *(some fields not rendered in HTML)* |
| Sales List, Detail, Note & Customer Edit | `templates/pos/sale_list.html`, `sale_detail.html` | `pos/views.py` | `Sale`, `Contact` | `/sales/`, `/sales/<pk>/`, `/sales/<pk>/customer/` | **Implemented** |
| Bill Void & Sales Returns | `templates/pos/sale_return.html`, `return_list.html` | `pos/views.py`, `pos/services.py` | `Sale`, `SaleReturn`, `SaleReturnItem`, `ReturnCounter`, `StockMovement` | `/sales/<pk>/void/`, `/sales/<pk>/return/`, `/returns/` | **Implemented** |
| Credit Sales & Collections | `templates/pos/credit_payments.html`, `static/js/pos.js` | `pos/views.py`, `pos/services.py` | `Sale`, `Payment`, `CreditPayment` | `/credit-payments/`, `/credit-payments/<pk>/collect/` | **Implemented** |
| End-of-Day Cash Reconciliation | `templates/pos/end_of_day.html` | `pos/views.py` | `Sale`, `SaleReturn`, `Payment`, `CreditPayment`, `CashMovement` | `/end-of-day/` | **Implemented** *(see voided-payment bug in Technical Issues)* |
| Product Catalog CRUD & Search | `templates/inventory/product_list.html`, `form.html`, `static/css/products.css` | `inventory/views.py`, `inventory/forms.py`, `inventory/search.py` | `Product`, `Category`, `Brand`, `Unit`, `ProductImage` | `/inventory/products/*` | **Implemented** |
| Bulk Delete / Archive & Bulk Purge | `templates/inventory/product_list.html` | `inventory/views.py` | `Product`, `SaleItem`, `PurchaseItem`, `StockMovement`, `WooLink` | `/inventory/products/bulk-delete/`, `bulk-purge/` | **Implemented** |
| Product CSV Import / Export | `templates/inventory/product_import.html` | `inventory/product_import.py`, `inventory/views.py` | `Product`, `Category`, `Brand`, `StockMovement` | `/inventory/products/import/`, `export/` | **Implemented** *(category hierarchy leaf bug)* |
| Barcode Generation & Price Tags | `templates/inventory/form.html`, `price_tags.html` | `inventory/utils/barcode_generator.py`, `inventory/views.py` | `Product` | `/inventory/products/barcode/*`, `price-tags/` | **Implemented** |
| Categories / Brands / Units CRUD | `templates/inventory/catalog_list.html`, `_category_tree.html` | `inventory/views.py`, `inventory/forms.py` | `Category`, `Brand`, `Unit` | `/inventory/categories/*`, `brands/*`, `units/*` | **Implemented** |
| Stock Management & Ledger | `templates/inventory/stock_list.html`, `movement_list.html` | `inventory/views.py`, `inventory/stock.py` | `Product`, `StockMovement` | `/inventory/stock/*` | **Implemented** |
| Supplier Purchases & Payments | `templates/purchase/list.html`, `form.html`, `detail.html` | `purchase/views.py`, `purchase/services.py` | `Purchase`, `PurchaseItem`, `PurchasePayment`, `PurchaseCounter`, `StockMovement` | `/purchase/*` | **Implemented** *(stores all GST in `igst`)* |
| Customers & Suppliers Directory | `templates/people/list.html`, `inventory/form.html` | `people/views.py`, `people/forms.py` | `Contact` | `/people/contacts/*` | **Implemented** |
| Operating Expenses & Categories | `templates/expenses/*.html` | `expenses/views.py`, `expenses/services.py` | `Expense`, `ExpenseCategory`, `ExpenseCounter` | `/expenses/*` | **Implemented** |
| Business Reports (31 Reports) | `templates/reports/index.html`, `report.html`, `static/css/reports.css` | `reports/views.py`, `registry.py`, `helpers.py`, `builders_*.py` | Cross-app read queries | `/reports/`, `/reports/view/<slug>/` | **Implemented** *(Expiration empty; Credit report bug)* |
| GSTR-1 & GSTR-3B Excel Exports | `templates/reports/gstr1.html`, `gstr3b.html` | `reports/gstr1.py`, `reports/gstr3b.py`, `reports/views.py` | `Sale`, `SaleReturn`, `Purchase`, `StoreSettings` | `/reports/gstr1/*`, `/reports/gstr3b/*` | **Implemented** |
| Store Settings & Staff Users | `templates/storeconfig/settings.html`, `users.html`, `user_form.html` | `storeconfig/views.py`, `storeconfig/forms.py` | `StoreSettings`, `accounts.User` | `/settings/store/`, `/settings/users/`, `/settings/store/users/*` | **Implemented** |
| Private Download Manager | `templates/core/downloads.html`, `_download_dropdown.html`, `static/js/downloads.js` | `core/views.py`, `core/downloads.py` | `DownloadHistory` | `/downloads/*` | **Implemented** |
| Progressive Web App (PWA) | `templates/pwa/*.html`, `templates/pwa/sw.js`, `static/js/pwa.js` | `core/views.py` | None | `/manifest.webmanifest`, `/sw.js`, `/offline/` | **Implemented** |
| WooCommerce Sync Console & Orders | `templates/woosync/*.html` | `woosync/views.py`, `sync.py`, `products.py`, `stock_sync.py`, `client.py`, `signals.py` | All 11 `woosync` models | `/woo/*`, `/woo/webhook/products/`, `/woo/worker/run/` | **Implemented** |

---

## 4. Detailed Feature Cards (Key Modules)

### Feature: POS Checkout & Billing
1. **Purpose:** Fast counter billing with exact GST-inclusive integer math and atomic stock deduction.
2. **User-facing functionality:** Scan/search product → adjust qty/price/discount → auto-apply promotion → assign customer → split payment or credit → finalize bill → print/PDF/WhatsApp receipt.
3. **Frontend files:** `templates/pos/screen.html`, `static/js/pos.js`, `static/js/pos-done.js`, `static/css/pos.css`.
4. **Backend files:** `pos/views.py`, `pos/services.py`, `promotions/engine.py`, `storeconfig/models.py`.
5. **Key classes/functions:** `screen()`, `product_search()`, `checkout()`, `create_sale()`, `compute_bill()`, `best_discount()`, `rules_for()`.
6. **Database models:** `Sale`, `SaleItem`, `Payment`, `InvoiceCounter`, `Product`, `StockMovement`, `Contact`, `StoreSettings`, `Promotion`, `PromotionItem`, `Unit`.
7. **Database tables:** `pos_sale`, `pos_saleitem`, `pos_payment`, `pos_invoicecounter`, `inventory_product`, `inventory_stockmovement`, `people_contact`, `storeconfig_storesettings`, `promotions_promotion`, `promotions_promotionitem`, `inventory_unit`.
8. **URL patterns:** `/` (`pos:screen`), `/api/products/`, `/api/checkout/`, `/api/promotions/`, `/api/customers/`, `/api/customers/create/`.
9. **External dependencies:** `html5-qrcode` (camera scanner, CDN), `woosync` signal enqueueing on commit.
10. **Connected modules:** `inventory` (stock deduction), `promotions` (auto discount), `people` (customer), `storeconfig` (store info & discount limit), `woosync` (queues stock push), `dashboard`/`reports` (reads sales).

### Feature: WooCommerce Two-Way Stock & Order Sync
1. **Purpose:** Prevent overselling by keeping POS and WooCommerce inventory synchronized asynchronously without blocking checkout.
2. **User-facing functionality:** Admin ON/OFF toggle, pause/resume, dry-run mode, holdback buffer, quiet hours, CSV SKU mapper, manual ID mapping, conflict resolution, sync history log, staff WebOrder checklist.
3. **Frontend files:** `templates/woosync/home.html`, `products.html`, `preview.html`, `log.html`, `orders.html`, `order_detail.html`.
4. **Backend files:** `woosync/views.py`, `client.py`, `signals.py`, `stock_sync.py`, `sync.py`, `products.py`, `management/commands/*.py`.
5. **Key classes/functions:** `WooClient`, `run_worker_loop()`, `process_stock_jobs()`, `_send_stock_group()`, `apply_order()`, `reconcile_stock()`, `map_products_from_csv()`, `product_webhook()`, `worker_run()`.
6. **Database models:** `SyncState`, `WooLink`, `ProductSyncJob`, `ProductSyncAttempt`, `WooRequestHour`, `ProductSyncConflict`, `WooVariableProduct`, `WooProductVariation`, `WebOrder`, `WebOrderItem`, `SyncRun`.
7. **URL patterns:** `/woo/`, `/woo/webhook/products/`, `/woo/worker/run/`, `/woo/products/`, `/woo/orders/`, `/woo/sync/`, `/woo/log/`, `/woo/preview/`, etc.
8. **External dependencies:** WooCommerce REST API v3 (`/wp-json/wc/v3/*`), HMAC-SHA256 webhooks, external scheduler calling `/woo/worker/run/`.
9. **Connected modules:** `inventory` (`Product`, `Category`, `StockMovement`), `people` (`Contact`), `pos` (`screen` unread order badge).

### Feature: GSTR-1 & GSTR-3B Monthly Compliance Exports
1. **Purpose:** Generate monthly Indian GST filing worksheets directly from POS sales, returns, and supplier purchases.
2. **User-facing functionality:** Month picker (`YYYY-MM`), live web summary table with validation warnings (missing HSN, gaps in invoice sequence, missing supplier GSTIN), one-click `.xlsx` download tracked in Download History.
3. **Frontend files:** `templates/reports/gstr1.html`, `templates/reports/gstr3b.html`.
4. **Backend files:** `reports/views.py`, `reports/gstr1.py`, `reports/gstr3b.py`, `pos/gst.py`, `core/downloads.py`.
5. **Key classes/functions:** `Gstr1Page`, `Gstr1Download`, `Gstr3bPage`, `Gstr3bDownload`, `collect()`, `build_sections()`, `build_workbook()`, `collect_purchases()`, `build_3b()`.
6. **Database models:** `Sale`, `SaleItem`, `SaleReturn`, `SaleReturnItem`, `Purchase`, `PurchaseItem`, `StoreSettings`, `Contact`, `DownloadHistory`.
7. **URL patterns:** `/reports/gstr1/`, `/reports/gstr1/download/`, `/reports/gstr3b/`, `/reports/gstr3b/download/`.
8. **External dependencies:** `openpyxl`, template `reports/assets/gstr1_template.xlsx`.
9. **Connected modules:** `pos`, `purchase`, `storeconfig`, `core`.
