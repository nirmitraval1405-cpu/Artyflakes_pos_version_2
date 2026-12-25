# Artyflakes POS — Project Overview

> **Document Scope:** Section 1 (Project Overview)  
> **Project Root:** `d:\Artyflakes-pos_backup\deployment_ready`  
> **Documentation Generated From:** Actual source code inspection (read-only analysis; no source code or database modified).

---

## 1. Project Identity

| Attribute | Verified Value | Source Reference |
|---|---|---|
| **Project Name** | **Artyflakes POS** | `config/settings.py:209`, `core/views.py:139` |
| **Brand Tagline** | *Every Art Is Special* | `config/settings.py:210` |
| **Target Store / Domain** | Art & craft retail store (`pos.hiteshartcraft.com`) | `config/settings.py:42`, `templates/pos/screen.html:142` |
| **Application Type** | Web-based Point of Sale (POS), Inventory, Billing, GST Reporting & WooCommerce Sync application (Progressive Web App enabled) | `config/settings.py`, `core/views.py` |
| **Deployment Target** | GoDaddy cPanel shared hosting via Phusion Passenger WSGI (`passenger_wsgi.py`) with MySQL **or** local/cloud PostgreSQL | `passenger_wsgi.py`, `config/settings.py:109-137`, `README_DEPLOY.md` |
| **Timezone & Locale** | `Asia/Kolkata` (`USE_TZ = True`), `en-us`, Currency: Indian Rupee (₹ / INR) | `config/settings.py:159-165, 198` |

> **Note on "SaaS" Scope:** While this project is described as a POS SaaS application, the current codebase implements a **single-tenant** store model (`StoreSettings`, `PrintSettings`, and `SyncState` are all singleton database rows enforced with `self.pk = 1`). Multi-tenant store isolation (tenant IDs, subscription billing, or per-tenant schemas) is **not implemented** in the current codebase.

---

## 2. Project Purpose & Problem Statement

### Problem Statement
Small and mid-sized Indian retail businesses (such as art and craft supply stores) operating both a physical walk-in counter and an online WooCommerce storefront face several operational challenges:

1. **Slow and error-prone manual billing:** Paper/spreadsheet invoicing leads to arithmetic mistakes, inconsistent discount application, and missing GST breakdowns.
2. **Inventory desynchronization:** Selling an item in-store without immediately adjusting online WooCommerce stock causes overselling and cancelled web orders.
3. **Lack of stock auditability:** Directly overwriting a product's stock number destroys historical accountability for damages, counts, returns, and purchases.
4. **Complex Indian GST compliance:** Manually preparing monthly GSTR-1 and GSTR-3B worksheets from scattered sales bills and supplier purchases is time-consuming and error-prone.
5. **Uncontrolled cashier discounts & weak accountability:** Without role-based controls, cashiers can view profit margins, edit past invoices, or issue unauthorized discounts/refunds.

### Solution / Objectives
Artyflakes POS unifies physical retail operations and WooCommerce synchronization into one centralized Django web application:

- **Fast keyboard- and barcode-driven POS billing** with integer-paise arithmetic (eliminating floating-point rounding bugs).
- **Immutable append-only stock ledger (`StockMovement`)** where current stock is derived from the sum of all ledger movements.
- **Automated server-side promotions engine** (product, category, and brand-level discounts with date, weekday, and minimum-quantity rules).
- **Two-way WooCommerce synchronization** with an asynchronous database-backed job queue, circuit breaker, adaptive batching, dry-run mode, holdback buffer, and webhook receiver.
- **Indian GST compliance exports** producing official-format GSTR-1 Excel workbooks (using `reports/assets/gstr1_template.xlsx`) and GSTR-3B Excel worksheets.
- **Installable Progressive Web App (PWA)** for desktop/tablet counters without requiring native app installation.

---

## 3. Target Users

| User Role | Model Representation | Primary Responsibilities |
|---|---|---|
| **Admin / Store Owner** | `accounts.User` with `role="admin"` (or `is_superuser=True`) | Full access: analytics dashboard, profit/loss reports, GST exports, product/catalog/stock management, supplier purchases, expenses, promotions, user management, store & print settings, refunds, voids, deletions, WooCommerce sync controls. |
| **Cashier / Counter Staff** | `accounts.User` with `role="cashier"` | Restricted operational access: POS billing screen, barcode/product search, customer lookup & creation, cash in/out, drawer open logs, held sales, credit payment collection, viewing/printing own sales & receipts, viewing products/stock (read-only), viewing & marking website orders as handled. |
| **External Scheduler / WooCommerce** | Machine-to-machine HTTP client (HMAC-SHA256 / Bearer Token) | Pushing product webhooks (`/woo/webhook/products/`) and triggering bounded background worker runs (`/woo/worker/run/`) on shared hosting where cron/SSH may be unavailable. |

---

## 4. Main Functionalities

1. **POS Checkout & Billing (`pos`):** Barcode/SKU/name search, camera barcode scanning, cart management, line & bill discounts (percentage or fixed ₹), automatic promotions, multi-method split payments (Cash, UPI, Card, Cheque, Online), customer credit sales & later credit collections, held/saved bills (`F9`), cash drawer logging, cash in/out, POS screen lock/unlock, thermal receipt & A4/A5 invoice printing, custom dependency-free PDF downloads, and WhatsApp bill sharing links.
2. **Sales Management (`pos`):** Sales history, invoice detail view, customer reassignment, bill voiding (with stock reversal), partial/full sales returns (`AF-R-YYYY-NNNN`), return reversal/deletion, bulk deletion, and End-of-Day cash reconciliation.
3. **Inventory & Catalog Management (`inventory`):** Hierarchical categories (`parent` self-FK), brands, units (with `allow_fraction` flag), products (SKU auto-generation `ART-00001`), CODE128 barcode generation & preview (`python-barcode` + `Pillow`), bulk CSV product import with column mapping, CSV export, quick inline stock editing, stock adjustment / physical count / damage entries, immutable stock movement ledger, and printable price tag sheet generator (`JsBarcode`).
4. **Supplier Purchases (`purchase`):** Purchase entry (`AF-P-YYYY-NNNN`) with duplicate-submit token guard, multi-line GST/discount calculations, automatic stock-in ledger creation, optional automatic cost-price updates (`UPDATE_COST_ON_PURCHASE = True`), partial/later supplier payments, purchase cancellation with stock reversal, and CSV export.
5. **People / Contacts (`people`):** Unified Customer & Supplier directory (`CS-00001` auto-code), built-in protected `Walk-in customer` system record, GSTIN/phone validation, WooCommerce customer linkage, archive-on-delete for contacts with history, bulk delete/archive, and CSV export.
6. **Promotions Engine (`promotions`):** Time-bound, weekday-filtered discount rules targeting individual products, entire categories, or brands with minimum-quantity thresholds. Best single rule wins (no stacking).
7. **Expense Tracking (`expenses`):** Operating expense entries (`AF-E-YYYY-NNNN`) with default categories auto-seeding, DB check constraints enforcing positive amounts & void-field consistency, idempotency token, void workflow, and CSV export.
8. **Analytics Dashboard (`dashboard`):** Admin-only KPI overview (Sales, Sales Return, Purchases, Gross Profit, Net Profit, Expenses, Bills Made), comparison vs. previous period, hourly/daily/monthly Chart.js revenue vs. expense graph, top products/customers/categories, 90-day day×hour sales heatmap, and low-stock alerts.
9. **Reporting & GST Compliance (`reports`):** 31 registered business reports across 8 sections (Inventory, Customers, Sales, Purchase, Stock return, Loss and damage, Finance, Stock control) with CSV, PDF, and print views, plus GSTR-1 (`.xlsx` from official template) and GSTR-3B (`.xlsx` with Excel formulas).
10. **WooCommerce Two-Way Sync (`woosync`):** Queue-based outbound stock/product sync with adaptive batching, circuit breaker, dry-run mode, holdback buffer, quiet hours, webhook receiver (HMAC verified), CSV SKU-to-WooID mapper, order import with automatic stock reconciliation, variable-product remote storage, conflict tracking, and GoDaddy-safe HTTP worker trigger.
11. **Store & Print Configuration (`storeconfig`):** Singleton store profile (name, GSTIN, structured address, bank details, logo upload, cashier discount limit), singleton print settings (58mm/80mm thermal width, font, darkness, A4/A5, custom labels), and admin staff user management (CRUD, password reset, activate/deactivate, safe delete).
12. **Core Infrastructure (`core`):** Abstract `TimeStampedModel`, private download history & streaming manager (`private_downloads/` outside `MEDIA_ROOT`), dependency-free PDF-1.4 generator, PWA manifest/service worker/offline page, and expired download cleanup command.

---

## 5. Technology Stack

### Backend & Core Dependencies (`requirements.txt`)

| Layer | Technology / Package | Version (`requirements.txt`) | Purpose in Codebase |
|---|---|---|---|
| **Language** | Python | Target 3.11.18 (per `DEPLOYMENT_CHECKLIST.md`) | Core server-side programming language |
| **Web Framework** | Django | `6.1.3` *(Note: checklist doc says 5.2 LTS — see Technical Issues)* | MVC/MVT framework, ORM, Auth, CSRF, Templates, Migrations, Admin |
| **ASGI / WSGI Support** | `asgiref`, Phusion Passenger | `3.13.0` | WSGI/ASGI execution (`config/wsgi.py`, `passenger_wsgi.py`) |
| **Database Driver (PostgreSQL)** | `psycopg`, `psycopg-binary`, `psycopg2-binary` | `3.3.8` / `2.9.13` | Default DB engine when `DB_ENGINE != "mysql"` |
| **Database Driver (MySQL)** | `mysqlclient` *(plus PyMySQL fallback in `config/__init__.py`)* | `2.3.2` | Production DB engine when `DB_ENGINE == "mysql"` |
| **Static Files** | `whitenoise` | `6.12.0` | Serves collected static files directly through WSGI middleware |
| **Excel Generation** | `openpyxl`, `et_xmlfile` | `3.1.5` / `2.0.0` | Generates GSTR-1 (template-based) and GSTR-3B `.xlsx` workbooks |
| **Barcode Generation** | `python-barcode` | `0.16.1` | Generates CODE128 PNG barcodes (`inventory/utils/barcode_generator.py`) |
| **Image Handling** | `pillow` | `13.0.0` | Required by `ImageField` (`Product.image`, `StoreSettings.logo`) and `python-barcode` `ImageWriter` |
| **Environment Config** | `python-dotenv` | `1.2.4` | Loads `.env` variables in `config/settings.py:20` |
| **PDF Generation** | Custom in-house (`core/pdf.py`) | Zero external deps | Raw PDF-1.4 writer using Helvetica Type1 fonts |
| **HTTP Client (WooCommerce)** | Python stdlib `urllib.request` | Built-in | Zero-dependency REST client in `woosync/client.py` |

### Frontend Stack

| Technology | Source / Version | Purpose |
|---|---|---|
| **Django Templates** | Built-in (55 `.html` templates) | Server-side HTML rendering with template inheritance |
| **Vanilla JavaScript (ES6+)** | `static/js/*.js` | Interactive POS cart, shortcuts, AJAX APIs, download polling, PWA |
| **Bootstrap** | `5.3.3` (jsDelivr CDN) | Responsive grid, forms, modals, collapse, dropdowns |
| **Bootstrap Icons** | `1.11.3` (jsDelivr CDN) | UI iconography across sidebar, topbar, POS, and cards |
| **Chart.js** | `4.4.1` (jsDelivr CDN, `dashboard/home.html`) | Revenue vs. expense & category charts |
| **JsBarcode** | `3.11.6` (jsDelivr CDN, `inventory/price_tags.html`) | Client-side SVG barcode rendering on printable price tag sheets |
| **html5-qrcode** | `2.3.8` (unpkg CDN, lazy-loaded in `inventory/form.html` / POS) | Camera-based barcode scanning |
| **Service Worker & Web Manifest** | `templates/pwa/sw.js`, `core/views.py:132` | Desktop/mobile PWA installation & offline shell |

---

## 6. Overall Project Architecture

Artyflakes POS uses a **Modular Monolith** architecture following Django's **MVT (Model-View-Template)** pattern, augmented with a dedicated **Service Layer** in core business apps:

- **Presentation Layer:** Django templates + vanilla JS + custom CSS. Uses standard form POSTs for CRUD screens and JSON `fetch()` endpoints for high-speed POS operations.
- **Routing & Middleware Layer:** `config/urls.py` delegates to 12 custom Django app `urls.py` modules behind Django's security, WhiteNoise, session, CSRF, auth, messages, and clickjacking middleware.
- **View / Controller Layer:** Function-based views (`pos`, `dashboard`, `inventory`, `woosync`, `core`) and Class-Based Views (`AdminRequiredMixin` + `CreateView`/`UpdateView`/`DeleteView`/`TemplateView`).
- **Business Logic / Service Layer:** Complex financial and stock operations are isolated in dedicated modules (`pos/services.py`, `pos/gst.py`, `purchase/services.py`, `expenses/services.py`, `promotions/engine.py`, `inventory/stock.py`, `inventory/product_import.py`, `core/downloads.py`, `core/pdf.py`, `woosync/sync.py`, `woosync/stock_sync.py`, `woosync/products.py`).
- **Data Access Layer:** Django ORM communicating with PostgreSQL (default) or MySQL (`DB_ENGINE=mysql`).
- **Integration & Async Layer:** Database-backed job queue (`ProductSyncJob`) triggered via Django signals (`woosync/signals.py`) and `transaction.on_commit()`, drained by bounded CLI management commands or the token-protected HTTP worker endpoint.

*(See [PROJECT_ARCHITECTURE.md](PROJECT_ARCHITECTURE.md) for the full Mermaid system architecture diagram.)*

---

## 7. Why This Technology Stack Was Chosen

1. **Django (Batteries-Included):** Provides built-in ORM migrations, CSRF protection, password hashing, session management, and admin panel out of the box—ideal for rapid, reliable development of transactional business software.
2. **PostgreSQL / MySQL Dual Support:** Allows developers to work with PostgreSQL locally while deploying directly to MySQL/MariaDB on cost-effective shared hosting (GoDaddy cPanel) simply by setting `DB_ENGINE=mysql`.
3. **WhiteNoise + Passenger WSGI:** Eliminates the need for separate Nginx static-file configuration or heavyweight ASGI servers on shared hosting.
4. **Minimal External Dependencies (`urllib`, custom `core/pdf.py`):** Avoids fragile C-extension installs (like WeasyPrint/Cairo or Celery/Redis) that frequently fail on shared hosting platforms.
5. **Database-Backed Job Queue (`ProductSyncJob`):** Replaces Redis/Celery with standard SQL tables + row-level locking (`select_for_update`), making background WooCommerce sync possible even on single-process shared hosting.
6. **Vanilla JS + Integer-Paise Math:** Keeps the POS billing screen extremely responsive with zero build step (no Node.js/Webpack/Vite needed) and guarantees exact paisa-level consistency between browser preview and server checkout.
7. **OpenPyXL:** Directly populates the official GSTN GSTR-1 Excel template (`reports/assets/gstr1_template.xlsx`) and generates live Excel formula sheets for GSTR-3B.
