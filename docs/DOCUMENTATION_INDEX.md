# Artyflakes POS — Master Documentation Index & Final Summary

> **Document Scope:** Master Index linking all 14 technical documentation files + **Section 18: Final Project Documentation Summary**  
> **Codebase Analyzed:** `d:\Artyflakes-pos_backup\deployment_ready`  
> **Analysis Mode:** Read-only source code verification (zero application source files or database records modified).

---

## 1. Documentation Suite Navigation

| # | File | Covered Sections | Description |
|---|---|---|---|
| 1 | [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md) | Master Index & Section 18 | Navigation hub and complete verified codebase summary metrics |
| 2 | [PROJECT_OVERVIEW.md](PROJECT_OVERVIEW.md) | Section 1 | Project identity, purpose, problem statement, users, tech stack & architecture rationale |
| 3 | [PROJECT_ARCHITECTURE.md](PROJECT_ARCHITECTURE.md) | Sections 10, 12, 13 | Complete Mermaid system architecture diagram, cross-app dependencies, background jobs, signals, error handling & logging |
| 4 | [CODEBASE_FILE_MAPPING.md](CODEBASE_FILE_MAPPING.md) | Sections 2 & 3 | Full directory tree, file responsibility matrix & complete Feature-to-File mapping |
| 5 | [BACKEND_LOGIC_DOCUMENTATION.md](BACKEND_LOGIC_DOCUMENTATION.md) | Sections 4 & 11 | App-by-app backend logic, key function table & worked formulas (GST, paise math, profit, stock, returns) |
| 6 | [DATABASE_SCHEMA_AND_ER_DIAGRAM.md](DATABASE_SCHEMA_AND_ER_DIAGRAM.md) | Section 5 | Engine config, all 43 custom models, Mermaid ER diagram, DB workflows, integrity & 46 migrations |
| 7 | [FEATURE_WORKFLOWS.md](FEATURE_WORKFLOWS.md) | Section 6 | Step-by-step end-to-end workflows with Mermaid flowcharts (POS, returns, credit, held sales, purchase, CSV, WooSync, downloads) |
| 8 | [FRONTEND_ARCHITECTURE.md](FRONTEND_ARCHITECTURE.md) | Section 7 | 55 templates, inheritance, 8 JS files (7 active, 1 unused), 11 CSS files, CDNs, PWA & screen-to-view mapping |
| 9 | [API_AND_INTEGRATION_DOCUMENTATION.md](API_AND_INTEGRATION_DOCUMENTATION.md) | Section 9 | Internal JSON APIs, WooCommerce REST v3 client, webhooks, HTTP worker trigger, resilience & external services |
| 10 | [AUTHENTICATION_AND_PERMISSIONS.md](AUTHENTICATION_AND_PERMISSIONS.md) | Section 8 | Custom `User` model, login/logout/CSRF recovery, session lock, RBAC matrix & security rules |
| 11 | [TECHNICAL_ISSUES_AND_LIMITATIONS.md](TECHNICAL_ISSUES_AND_LIMITATIONS.md) | Section 14 | Verified bugs, security gaps, incomplete features, unused files, doc drift & performance concerns |
| 12 | [TEAM_DEVELOPER_GUIDE.md](TEAM_DEVELOPER_GUIDE.md) | Section 15 | Setup guide, `.env` variable names (redacted), migrations, commands, debugging & feature checklist |
| 13 | [TEAM_MODULE_RESPONSIBILITIES.md](TEAM_MODULE_RESPONSIBILITIES.md) | Section 16 | Suggested 5-member team split, ownership boundaries & coordination rules |
| 14 | [COLLEGE_PRESENTATION_AND_VIVA.md](COLLEGE_PRESENTATION_AND_VIVA.md) | Section 17 | 12-slide presentation plan, live demo script, plain-English explanations & 50 codebase-grounded viva Q&As |

---

## 2. Final Project Documentation Summary (Section 18)

### 2.1 Complete List of Django Applications (12 Custom Apps + `config`)
1. `accounts` — Custom User model & staff authentication
2. `core` — Abstract `TimeStampedModel`, `AdminRequiredMixin`, private download manager, PDF-1.4 writer, PWA endpoints
3. `dashboard` — Admin KPI dashboard, Chart.js stats API, 90-day heatmap
4. `expenses` — Operating expenses, categories, idempotent creation & voiding
5. `inventory` — Catalog, categories/brands/units, CODE128 barcodes, CSV import/export, immutable stock ledger
6. `people` — Unified customers & suppliers directory (`Walk-in customer` protected)
7. `pos` — Counter billing, receipts/invoices, returns, voids, credit collections, held sales, drawer, cash moves, EOD
8. `promotions` — Automatic non-stacking product/category/brand discount engine
9. `purchase` — Supplier purchases, payments, stock-in, cost price updates, cancellation reversals
10. `reports` — 31 registered business reports + GSTR-1 & GSTR-3B Excel exports
11. `storeconfig` — Singleton store/print settings & admin staff user management
12. `woosync` — Two-way WooCommerce REST/webhook sync, job queue, adaptive batching, circuit breaker & workers

### 2.2 Verified Codebase Metrics

| Metric | Count | Verification Basis |
|---|---|---|
| Custom Django Apps | **12** | `config/settings.py:55-72` |
| Concrete Custom Models | **43** (+ 1 abstract `TimeStampedModel`) | All `*/models.py` files |
| Migration Files | **46** | `*/migrations/0*.py` |
| URL Patterns | **147** (142 across 12 app `urls.py` + 5 direct/admin/media in `config/urls.py`) | All `urls.py` files |
| Registered Reports | **31** across 8 sections (+ GSTR-1 & GSTR-3B Excel exports) | `reports/registry.py` + `builders_*.py` |
| Templates (`.html` + `sw.js`) | **55** | `templates/` directory |
| JavaScript Files | **8** (**7 active**, **1 unused**: `static/js/pos_billing.js`) | `static/js/` vs template refs |
| CSS Stylesheets | **11** | `static/css/` |
| Management Commands | **6** (`cleanup_downloads`, `sync_woo`, `sync_woo_stock`, `sync_woo_orders`, `sync_woo_products`, `process_woo_jobs`) | `*/management/commands/` |
| Test Methods | **43** across 6 apps (`core`:10, `inventory`:6, `people`:5, `pos`:4, `storeconfig`:6, `woosync`:12) | `*/tests.py` |

### 2.3 Complete List of Custom Database Tables (43 Tables)
- **`accounts` (1):** `accounts_user` *(+ Django M2M `accounts_user_groups`, `accounts_user_user_permissions`)*
- **`core` (1):** `core_downloadhistory`
- **`expenses` (3):** `expenses_expensecategory`, `expenses_expensecounter`, `expenses_expense`
- **`inventory` (7):** `inventory_category`, `inventory_brand`, `inventory_unit`, `inventory_product`, `inventory_stockmovement`, `inventory_productimage`, `inventory_producttag` *(+ M2M `inventory_producttag_products`)*
- **`people` (1):** `people_contact`
- **`pos` (11):** `pos_invoicecounter`, `pos_returncounter`, `pos_sale`, `pos_saleitem`, `pos_payment`, `pos_creditpayment`, `pos_salereturn`, `pos_salereturnitem`, `pos_heldsale`, `pos_drawerevent`, `pos_cashmovement`
- **`promotions` (2):** `promotions_promotion`, `promotions_promotionitem`
- **`purchase` (4):** `purchase_purchasecounter`, `purchase_purchase`, `purchase_purchaseitem`, `purchase_purchasepayment`
- **`storeconfig` (2):** `storeconfig_storesettings`, `storeconfig_printsettings`
- **`woosync` (11):** `woosync_syncstate`, `woosync_woolink`, `woosync_productsyncjob`, `woosync_productsyncattempt`, `woosync_woorequesthour`, `woosync_productsyncconflict`, `woosync_woovariableproduct`, `woosync_wooproductvariation`, `woosync_weborder`, `woosync_weborderitem`, `woosync_syncrun`

### 2.4 External Integrations & Background Processes
- **External Integrations:** WooCommerce REST API v3 (outbound), WooCommerce Product Webhooks (inbound HMAC-SHA256), External Worker HTTPS Trigger (`POST /woo/worker/run/`), WhatsApp Click-to-Chat (`wa.me` client link), CDN frontend libs (Bootstrap, Bootstrap Icons, Chart.js, JsBarcode, `html5-qrcode`).
- **Background Processes:** SQL job queue (`ProductSyncJob`) fed by `woosync/signals.py` + `StockMovementManager.bulk_create()`, drained by 5 WooSync CLI commands, `POST /woo/worker/run/`, or optional dev-only inline daemon thread (`WOO_INLINE_WORKER=1`). Plus `cleanup_downloads` CLI command and opportunistic cleanup on `/downloads/`.

### 2.5 Incomplete / Disabled / Placeholder Features
- Multi-tenant SaaS architecture (currently single-tenant singletons)
- POS `F7 Transfer` button (disabled, "Coming soon")
- POS post-sale `Send email` tile (disabled; console email backend only)
- Dashboard `Purchase Return` card (placeholder `—`)
- `Purchase / Expiration date` report (returns empty list `[]`)
- Physical supplier stock returns (only purchase cancellation reversals exist)
- Several `PrintSettings` toggles not wired into `receipt.html` / `invoice.html`
- Direct ESC/POS printer/cash drawer hardware control
- Automated test coverage for `accounts`, `dashboard`, `expenses`, `promotions`, `purchase`, and `reports`

### 2.6 Top 10 Files Every Developer Should Understand First
1. `config/settings.py` — Database switching, auth model, HTTPS flags, `WOOSYNC` tuning
2. `config/urls.py` — Root routing (including `/dashbord/` typo)
3. `accounts/models.py` — `User.role` and `is_admin_role`
4. `core/downloads.py` — Private export streaming & expiry pipeline
5. `inventory/models.py` — `Product` & append-only `StockMovement` ledger + custom manager
6. `pos/models.py` — `Sale`, `SaleItem`, `Payment`, `CreditPayment`, `SaleReturn`, counters
7. `pos/services.py` — Integer-paise `compute_bill()`, `create_sale()`, `void_sale()`, `create_return()`
8. `static/js/pos.js` — Counter cart state, shortcuts, promo refresh & checkout payload
9. `woosync/stock_sync.py` & `woosync/signals.py` — Coalescing stock queue & worker lease
10. `reports/gstr1.py` & `reports/gstr3b.py` — Monthly GST compliance workbooks

### 2.7 Scope & Areas Requiring Manual Confirmation
- **Live Database State:** Not queried/connected (read-only code inspection only); actual applied migration state, table row counts, and DB engine in production need manual confirmation.
- **Environment Secrets (`.env`):** Only key names were inspected; actual values were intentionally never read into docs or exposed.
- **Internal Helpers in `woosync/products.py`:** File is 2,263 lines; function index, queueing, webhooks, job recovery, adaptive batching, and CSV SKU mapping were inspected directly. Low-level variation payload formatting lines (lines 750–1500) were indexed by signature rather than line-by-line audited.
- **Automated Tests:** Test method counts were scanned statically; tests were **not** executed so no database writes occurred.
- **External GoDaddy Hosting Configuration:** Scheduler setup, SSL status, and Remote MySQL port accessibility cannot be verified from source code alone.
