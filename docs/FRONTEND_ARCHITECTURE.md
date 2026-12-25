# Artyflakes POS — Frontend Architecture

> **Document Scope:** Section 7 (Template Structure, Inheritance, JavaScript, CSS, PWA & Screen-to-View Mapping)

---

## 1. Template Architecture

- **Total Templates:** **55** `.html` / `.js` files inside `templates/` (plus `templates/pwa/sw.js`).
- **Base Layout:** `templates/base.html` — provides:
  - Fixed collapsible left sidebar (`#sidebar`) with role-gated navigation groups (`Inventory`, `Sales`, `Purchase`, `Promotions`, `People`, `Expenses`, `Reports`, `Store Settings`, `Users`, `Website Integration`).
  - Top bar with mobile hamburger (`#sidebarToggle`), client-side menu feature search (`#topbarFeatureSearch`), quick link to POS (`store-chip`), conditional PWA Install button (`#pwaInstallBtn`), Downloads dropdown (`{% include "core/_download_dropdown.html" %}`), fullscreen toggle, settings gear (admin only), and user profile dropdown with POST logout form.
  - Flash messages banner (`{% for message in messages %}`).
  - Conditional `{% block auth_content %}` for unauthenticated pages (used by `accounts/login.html`).
- **Standalone Templates (do NOT extend `base.html`):**
  - `templates/pos/screen.html` — dedicated full-screen POS register layout for zero-distraction billing.
  - `templates/pos/receipt.html` — thermal receipt (58mm/80mm `@page` print CSS).
  - `templates/pos/invoice.html` — A4/A5 invoice print layout.
  - `templates/pwa/offline.html` — self-contained offline fallback page.
  - `templates/403.html`, `templates/404.html` — custom error pages.
- **Reusable Partials:**
  - `templates/core/_download_dropdown.html` (topbar download center widget, included in `base.html` and `pos/screen.html`).
  - `templates/pwa/_head_tags.html` and `templates/pwa/_ui.html` (manifest/meta tags & update/installed toast banners).
  - `templates/inventory/_category_tree.html` (recursive nested category sidebar tree).
  - `templates/inventory/_product_field.html` (form field wrapper, included 25 times in `inventory/form.html`).
  - `templates/dashboard/_panel_empty.html` (empty-state placeholder, included 6 times in `dashboard/home.html`).
  - `templates/inventory/form.html` and `templates/inventory/confirm_delete.html` — **shared generic CRUD form and delete confirmation templates** reused by `inventory`, `people`, and `promotions`.

---

## 2. JavaScript Architecture (Vanilla ES6+, Zero Build Step)

| File | Size / Lines | Loaded By | Responsibility |
|---|---|---|---|
| `static/js/app.js` | 6.1 KB / 152 lines | `base.html` | Mobile sidebar drawer toggle, Escape-to-close, fullscreen button, live topbar menu search combobox (indexes sidebar `<a>` links with keyboard navigation) |
| `static/js/downloads.js` | 6.1 KB / 190 lines | `base.html`, `pos/screen.html` | Download Center dropdown controller; fetches `GET /downloads/api/recent/`, polls every 1.5s during `processing`, clears completed history via CSRF `POST`, auto-refreshes after clicking export/PDF links |
| `static/js/pwa.js` | 7.2 KB / 228 lines | `base.html`, `pos/screen.html` | Registers `/sw.js`, captures `beforeinstallprompt`, updates install badge/instructions, handles `SKIP_WAITING` update banner & `visibilitychange` update checks (throttled to 5 min) |
| `static/js/pos.js` | 40.0 KB / 1,082 lines | `pos/screen.html` | Main POS register engine: keyboard shortcuts (`F2` Discount, `F3` Search, `F4` Qty, `F8` New Sale, `F9` Save Sale, `F10` Payment), barcode search, integer-paise `compute()` mirroring `pos/services.py`, promo refresh, payment dialog, credit toggle, checkout `fetch()`, customer search/create |
| `static/js/pos-done.js` | 7.8 KB / 202 lines | `pos/screen.html` | Post-checkout actions screen: renders receipt summary, opens print windows (`?print=1`), PDF download links, WhatsApp `wa.me` bill share formatter, inline bill note saver |
| `static/js/pos-extras.js` | 17.1 KB / 411 lines | `pos/screen.html` | Secondary POS dialogs: price override, hold/resume/delete saved sales, cash drawer kick log, cash in/out, refund bill lookup, screen lock/unlock, admin print settings modal |
| `static/js/inventory-responsive.js` | 1.7 KB / 45 lines | `catalog_list.html`, `product_list.html`, `stock_list.html` | Responsive table/drawer interactions on inventory pages |
| `static/js/pos_billing.js` | 22.3 KB / 640 lines | **UNUSED (zero references)** | Legacy POS client script left in repository |

### External CDN Libraries

| Library | Version | CDN | Used In |
|---|---|---|---|
| Bootstrap CSS & JS | `5.3.3` | jsDelivr | `base.html`, `pos/screen.html` |
| Bootstrap Icons | `1.11.3` | jsDelivr | `base.html`, `pos/screen.html` |
| Chart.js | `4.4.1` | jsDelivr | `dashboard/home.html` |
| JsBarcode | `3.11.6` | jsDelivr | `inventory/price_tags.html` |
| html5-qrcode | `2.3.8` | unpkg | Lazy-loaded camera scanner (`inventory/form.html` & POS) |

*(Note: Because Bootstrap, Chart.js, JsBarcode, and html5-qrcode load from public CDNs, first-time loads and uncached devices require internet access.)*

---

## 3. CSS Architecture (`static/css/`)

| Stylesheet | Size | Loaded By | Purpose |
|---|---|---|---|
| `app.css` | 34.5 KB | `base.html`, `pos/screen.html` | Core design tokens, sidebar, topbar, login page, download dropdown, PWA toasts |
| `desktop-buttons.css` | 5.4 KB | `base.html`, `pos/screen.html` | Shared button sizing & hover styles |
| `pos.css` | 31.6 KB | `pos/screen.html` | Full-screen POS cart grid, keypad, dialogs, post-sale screen, lock overlay |
| `mobile-redesign.css` | 19.6 KB | `home.html`, `screen.html`, `stock_list.html` | Mobile/tablet responsive overrides |
| `bill.css` | 7.5 KB | `receipt.html`, `invoice.html` | Thermal receipt & A4/A5 invoice print rules, `@media print`, `.void-banner` |
| `dashboard.css` | 11.5 KB | `dashboard/home.html` | KPI cards, heatmap grid, chart cards |
| `inventory.css` | 26.6 KB | 24 templates across apps | Shared table, filter bar, badge (`st-ok`/`st-low`/`st-out`/`st-na`), and pagination styles |
| `inventory-responsive.css` | 19.9 KB | `catalog_list.html`, `product_list.html`, `stock_list.html` | Mobile card-table layouts for inventory |
| `products.css` | 40.5 KB | `product_list.html` | Product list split pane (category tree + catalog grid) |
| `purchase.css` | 3.6 KB | `purchase/*.html` | Purchase form & detail styles |
| `reports.css` | 10.6 KB | `reports/index.html`, `report.html` | Report sidebar, filter chips, printable report table |

---

## 4. Progressive Web App (PWA) Implementation

- **Manifest:** `GET /manifest.webmanifest` (`core/views.py:132`) returns `Artyflakes POS`, `display: standalone`, theme `#504041`, icons (`192`, `512`, `maskable-512`), and 4 shortcuts (`POS Billing`, `Sales List`, `Products`, `Dashboard`).
- **Service Worker:** `GET /sw.js` (`core/views.py:200`, `templates/pwa/sw.js`), served with `Cache-Control: no-cache, no-store` and `Service-Worker-Allowed: /`.
  - **Install:** Precaches `/offline/`, PWA icons, core CSS/JS.
  - **Navigation requests:** Network-first; serves `/offline/` only when offline. Explicitly bypasses `/downloads/`, `/woo/`, `/admin/`, `/media/`, `/pdf/`, `export`, and `?format=`.
  - **Static JS/CSS:** Network-first (ensures deploys take effect immediately).
  - **Static icons/images:** Stale-while-revalidate.
  - **Never caches:** HTML business pages, `/api/*` JSON responses, invoices, reports, or `/media/`.

---

## 5. Screen-to-Template-to-View Mapping

| Screen | URL | Template | Backend View |
|---|---|---|---|
| Login | `/accounts/login/` | `accounts/login.html` | `accounts.views.StaffLoginView` |
| Dashboard | `/dashbord/` | `dashboard/home.html` | `dashboard.views.home` |
| POS Register | `/` | `pos/screen.html` | `pos.views.screen` |
| Thermal Receipt | `/receipt/<pk>/` | `pos/receipt.html` | `pos.views.receipt` |
| Invoice (A4/A5) | `/invoice/<pk>/` | `pos/invoice.html` | `pos.views.invoice` |
| Sales List | `/sales/` | `pos/sale_list.html` | `pos.views.sale_list` |
| Sale Detail | `/sales/<pk>/` | `pos/sale_detail.html` | `pos.views.sale_detail` |
| Sale Return Form | `/sales/<pk>/return/` | `pos/sale_return.html` | `pos.views.sale_return` |
| Returns List | `/returns/` | `pos/return_list.html` | `pos.views.return_list` |
| Credit Payments | `/credit-payments/` | `pos/credit_payments.html` | `pos.views.credit_payments` |
| End of Day | `/end-of-day/` | `pos/end_of_day.html` | `pos.views.end_of_day` |
| Product List | `/inventory/products/` | `inventory/product_list.html` | `inventory.views.product_list` |
| Product Create / Edit | `/inventory/products/new/` | `inventory/form.html` | `inventory.views.ProductCreate` / `Update` |
| Product CSV Import | `/inventory/products/import/` | `inventory/product_import.html` | `inventory.views.product_import` |
| Price Tags Sheet | `/inventory/products/price-tags/` | `inventory/price_tags.html` | `inventory.views.price_tags` |
| Categories / Brands / Units | `/inventory/categories/` etc. | `inventory/catalog_list.html` | `inventory.views.CategoryList` / `BrandList` / `UnitList` |
| Stock Overview | `/inventory/stock/` | `inventory/stock_list.html` | `inventory.views.stock_list` |
| Stock Movements | `/inventory/stock/movements/` | `inventory/movement_list.html` | `inventory.views.movement_list` |
| Purchases List / Form / Detail | `/purchase/*` | `purchase/list.html`, `form.html`, `detail.html` | `purchase.views.*` |
| Contacts Directory | `/people/contacts/` | `people/list.html` | `people.views.ContactList` |
| Promotions List / Form | `/promotions/*` | `promotions/list.html`, `form.html` | `promotions.views.*` |
| Expenses List / Form / Detail / Categories | `/expenses/*` | `expenses/*.html` | `expenses.views.*` |
| Reports Hub / View | `/reports/*` | `reports/index.html`, `report.html` | `reports.views.ReportIndex`, `ReportView` |
| GSTR-1 / GSTR-3B | `/reports/gstr1/`, `gstr3b/` | `reports/gstr1.html`, `gstr3b.html` | `reports.views.Gstr1Page`, `Gstr3bPage` |
| Store Settings | `/settings/store/` | `storeconfig/settings.html` | `storeconfig.views.StoreSettingsView` |
| Staff Users | `/settings/users/` | `storeconfig/users.html`, `user_form.html` | `storeconfig.views.StoreUserListView` / `UpdateView` |
| Downloads History | `/downloads/` | `core/downloads.html` | `core.views.download_list` |
| WooSync Home / Products / Preview / Log / Orders | `/woo/*` | `woosync/*.html` | `woosync.views.*` |

---

## 6. Frontend-to-Backend Communication & Validation Errors

- **Standard HTML Forms:** Rendered with Django `{% csrf_token %}`; validation errors return HTTP 200 with field-level `form.errors` or `messages.error()` banners.
- **AJAX JSON Endpoints:** All `POST` fetch calls send `X-CSRFToken` (read from `data-csrf` or cookie via `@ensure_csrf_cookie`) and `Content-Type: application/json`. Errors return `{ "error": "<human message>" }` with proper HTTP codes (`400`, `403`, `404`, `409`, `423`, `429`, `500`), rendered inside dialog error banners (`.dlg-error`).
- **Print Settings Template Gap:** `templates/pos/receipt.html` and `templates/pos/invoice.html` ignore several `PrintSettings` flags (`r_tax_totals`, `r_item_gst`, `r_unit`, `r_summary`, `i_col_tax`, `i_col_discount`, `i_payments`) even though the admin Print Settings dialog saves them.
