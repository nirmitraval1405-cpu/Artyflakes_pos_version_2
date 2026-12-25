# Artyflakes POS — Module-Wise Team Responsibilities

> **Document Scope:** Section 16 (Recommended Team Division & Conflict-Free Ownership Plan)

To help college teammates work in parallel without causing merge conflicts, modules are grouped by **low coupling** and clear interface boundaries.

---

## 1. Recommended 5-Member Team Split

| Member / Track | Module Name | Django App(s) | Main Responsibility | Key Files Owned | Key Models Owned |
|---|---|---|---|---|---|
| **Member 1 (Lead / Architect)** | Core, Auth & Config | `config`, `accounts`, `core`, `storeconfig` | Settings, routing, authentication, RBAC, private downloads, custom PDF-1.4 writer, PWA shell, store & print settings, staff user management | `config/settings.py`, `urls.py`, `accounts/*`, `core/*`, `storeconfig/*`, `templates/base.html`, `static/js/app.js`, `downloads.js`, `pwa.js` | `User`, `DownloadHistory`, `StoreSettings`, `PrintSettings` |
| **Member 2 (Checkout Specialist)** | POS Register & Sales Lifecycle | `pos`, `promotions` | Billing screen, keyboard shortcuts, integer-paise money engine, promotions matching, split/credit payments, returns, voids, held sales, cash drawer, EOD, receipt/invoice | `pos/*`, `promotions/*`, `templates/pos/*`, `templates/promotions/*`, `static/js/pos.js`, `pos-done.js`, `pos-extras.js`, `static/css/pos.css`, `bill.css` | `InvoiceCounter`, `ReturnCounter`, `Sale`, `SaleItem`, `Payment`, `CreditPayment`, `SaleReturn`, `SaleReturnItem`, `HeldSale`, `DrawerEvent`, `CashMovement`, `Promotion`, `PromotionItem` |
| **Member 3 (Supply Chain & Catalog)** | Inventory, Purchases & Contacts | `inventory`, `purchase`, `people` | Product/category/brand/unit CRUD, CODE128 barcodes, price tags, CSV import/export, immutable `StockMovement` ledger, supplier purchases & payments, customer/supplier directory | `inventory/*`, `purchase/*`, `people/*`, `templates/inventory/*`, `purchase/*`, `people/*` | `Category`, `Brand`, `Unit`, `Product`, `StockMovement`, `ProductImage`, `ProductTag`, `PurchaseCounter`, `Purchase`, `PurchaseItem`, `PurchasePayment`, `Contact` |
| **Member 4 (Analytics & Compliance)** | Dashboard, Expenses & GST Reports | `dashboard`, `expenses`, `reports` | Admin KPI dashboard, Chart.js analytics, 90-day heatmap, operating expenses, 31 report builders, GSTR-1 template & GSTR-3B formula Excel exports | `dashboard/*`, `expenses/*`, `reports/*`, `templates/dashboard/*`, `expenses/*`, `reports/*` | `ExpenseCategory`, `ExpenseCounter`, `Expense` |
| **Member 5 (Integration Engineer)** | WooCommerce Sync & Workers | `woosync` | REST API v3 client, circuit breaker, signals, coalescing job queue, adaptive batching, webhook receiver, CSV SKU mapper, order import & stock reconciliation, CLI workers | `woosync/*`, `templates/woosync/*` | `SyncState`, `WooLink`, `ProductSyncJob`, `ProductSyncAttempt`, `WooRequestHour`, `ProductSyncConflict`, `WooVariableProduct`, `WooProductVariation`, `WebOrder`, `WebOrderItem`, `SyncRun` |

---

## 2. Workflows, Dependencies & Skills Needed per Module

| Member | Main Workflows Owned | Dependencies on Other Modules | Recommended Knowledge |
|---|---|---|---|
| **Member 1** | Login/logout, CSRF recovery, user CRUD, store config, PDF/CSV download center, PWA install/updates | Root dependency — coordinate changes to `base.html`, `settings.py`, `User`, and `AdminRequiredMixin` with the whole team | Django auth/sessions, middleware, WSGI/Passenger, Service Workers, PDF-1.4 basics |
| **Member 2** | POS checkout, promo auto-apply, hold/resume, credit collection, void/return, EOD, receipt printing | Consumes `inventory.Product`/`StockMovement`, `people.Contact`, `storeconfig.StoreSettings`/`PrintSettings`, `core.pdf` | Integer arithmetic, `transaction.atomic()`, `select_for_update()`, Vanilla JS DOM & `fetch()` |
| **Member 3** | Product creation, barcode preview, CSV import, stock adjustments/counts, purchase creation & cancellation, contact archive | Must coordinate `StockMovement` schema with Member 5 (`woosync`) and `Product` fields with Member 2 (`pos`) | Django ORM annotations (`Coalesce`/`Sum`), forms/validation, CSV streaming, `python-barcode` |
| **Member 4** | Dashboard filtering, Chart.js stats API, expense logging/voiding, report generation, GSTR-1 & GSTR-3B export | Read-only consumer of `pos`, `purchase`, `inventory`, `people` — very safe to develop in parallel! | Django aggregations, `ExpressionWrapper`, Indian GST rules, `openpyxl`, Chart.js |
| **Member 5** | Outbound stock push, inbound order polling, webhook ingestion, conflict resolution, worker lease recovery | Hooks into `inventory.models` (`Product`, `Category`, `StockMovement`) via signals & `bulk_create()` | REST APIs, HMAC-SHA256, idempotency, distributed locks/leases, circuit breakers, Django management commands |

---

## 3. Coordination Rules to Avoid Merge Conflicts

1. **Migration Ownership:** Never have two teammates edit the same app's `models.py` simultaneously. Announce migrations before running `makemigrations`.
2. **Shared Template Freeze:** `templates/base.html`, `templates/inventory/form.html`, and `templates/inventory/confirm_delete.html` are shared across apps — Member 1 reviews edits to `base.html`.
3. **Contract First for `inventory.StockMovement`:** Any new `movement_type` choice must be communicated to Member 4 (reports) and Member 5 (`woosync` signals).
4. **High-Priority Bug Fix Assignments (Suggested):**
   - Member 2: Fix `pos/services.py` cashier `price` override check, `pos/views.py` `screen()` DB discount limit, and `end_of_day()` voided-sale payment filter.
   - Member 3: Fix `inventory/product_import.py` returning `root` instead of `current_parent`, `inventory/views.py` `product_export` admin gating, and `purchase/services.py` CGST/SGST vs IGST split.
   - Member 4: Fix `reports/builders_sales.py` `collected_credit_payments` to query `CreditPayment` instead of `Payment`.
   - Member 1: Clean up `config/urls.py` `/dashbord/` typo, add `LOGGING` dict in `config/settings.py`, add `500.html`, and align `DEPLOYMENT_CHECKLIST.md` with `requirements.txt`.
   - Member 5: Review `WooSync` docs & add tests for `worker_run` and webhook error paths.
