# Artyflakes POS — College Project Presentation & Viva Preparation

> **Document Scope:** Section 17 (Presentation Deck Guide, Live Demo Script, 50 Verified Viva Questions & Answers, Simple Module Explanations)

---

## 1. Presentation Structure (12–15 Slides)

1. **Title & Introduction:** Artyflakes POS — Integrated Retail Point of Sale, Inventory, GST Compliance & WooCommerce Synchronization Platform (built with Django, PostgreSQL/MySQL, Vanilla JS, PWA).
2. **Problem Statement:** Manual billing errors, overselling between physical store and online WooCommerce shop, un-auditable stock edits, time-consuming monthly GST filing, lack of cashier access controls.
3. **Project Objectives:** Fast barcode/keyboard checkout, exact paisa-level GST math, immutable stock ledger, real-time async website sync, role-based access control, automated GSTR-1 & GSTR-3B exports.
4. **Technology Stack:** Python/Django 6.1.3, PostgreSQL/MySQL dual DB, WhiteNoise + Passenger WSGI, Vanilla JS + Bootstrap 5 + Chart.js + JsBarcode + `html5-qrcode`, `openpyxl`, `python-barcode`, custom zero-dep PDF-1.4 writer, PWA Service Worker.
5. **System Architecture:** Modular monolith (12 custom apps) + Service Layer + DB-backed async job queue + WooCommerce REST API v3 *(show Mermaid diagram from [PROJECT_ARCHITECTURE.md](PROJECT_ARCHITECTURE.md))*.
6. **Database Design:** 43 custom models, normalized catalog/transactions, intentional snapshot fields for historical accuracy, append-only `StockMovement` ledger, year-scoped atomic counters, singleton settings *(show ER diagram from [DATABASE_SCHEMA_AND_ER_DIAGRAM.md](DATABASE_SCHEMA_AND_ER_DIAGRAM.md))*.
7. **Main Features:** POS billing, promotions, held sales, credit tracking, returns/voids, inventory & barcodes, supplier purchases, expenses, dashboard analytics, 31 reports, GSTR-1/3B, WooSync, private Download Center, PWA.
8. **Important Business Logic:** Integer-paise math & half-up rounding, GST-inclusive extraction (`total * gst_bp / (10000 + gst_bp)`), promo → line discount → proportional bill discount order, exact final-return remainder logic, holdback buffer.
9. **Security & Permissions:** Custom `User` model (`admin` vs `cashier`), `AdminRequiredMixin`, ownership checks, CSRF auto-recovery, HMAC-SHA256 webhooks, Bearer-token worker trigger, path-traversal protection on private downloads, CSV formula injection protection.
10. **Live Demonstration Flow:** *(see Section 2 below)*.
11. **Challenges Faced & Solutions:** Floating-point money drift → integer paise; shared hosting without Redis/Celery → SQL job queue + bounded HTTP worker; concurrent checkout deadlocks → ordered `select_for_update()`; WooCommerce downtime blocking sales → `transaction.on_commit()` + circuit breaker; PDF C-library failures on shared hosting → custom PDF-1.4 engine.
12. **Future Scope & Conclusion:** Multi-tenant SaaS isolation, automated CGST/SGST detection on purchases, offline IndexedDB billing queue, ESC/POS direct hardware printing, WhatsApp Business API & email receipts, payment gateway integration, comprehensive automated test suite.

---

## 2. Complete Live Demonstration Flow (5–7 Minutes)

1. **Login as Admin** (`/accounts/login/`) → show CSRF/remember-me & redirect to Dashboard (`/dashbord/`).
2. **Dashboard Overview:** Point out KPI cards, period comparison (`Today`/`Last 7 days`/`This month`), Chart.js revenue vs. expense graph, and 90-day sales heatmap.
3. **Create / Inspect a Product & Barcode** (`/inventory/products/`): Show auto-SKU (`ART-xxxxx`), CODE128 barcode preview, and immutable Stock Ledger (`/inventory/stock/movements/`).
4. **Configure a Promotion** (`/promotions/`): Briefly show an active % or ₹ discount rule.
5. **Switch to POS Screen (`/`):** Search/scan the product, show auto-applied promo, apply a bill discount, pick a named customer, split Cash + UPI payment, click **Payment (`F10`)** → **Complete Sale**.
6. **Post-Sale Screen:** Show Receipt print preview, A4 Invoice, custom **PDF download**, and **Download Center** dropdown in top bar.
7. **Sales Return / Void:** Open `/sales/`, open the invoice, perform a partial return (showing stock restored in `StockMovement`).
8. **Reports & GST:** Open `/reports/`, run Daily Sales or Profit & Loss, then open `/reports/gstr1/` and `/reports/gstr3b/` showing validation warnings and Excel download.
9. **WooCommerce Sync Console (`/woo/`):** Show queued `ProductSyncJob`, dry-run/pause toggles, holdback buffer, and request/hour monitor.
10. **Cashier RBAC Proof:** Log out, log in as Cashier → show automatic redirect to POS, denied access to `/reports/` (`403`), and inability to see other cashiers' bills.

---

## 3. Simple Explanations of the Most Complicated Modules

- **Integer-Paise Billing Engine (`pos/services.py`):** Instead of storing `₹19.99` as a computer decimal (which can produce `19.989999999`), the POS multiplies everything by 100 into whole paise (`1999`), does all math with whole integers, and divides by 100 at the end.
- **Event-Sourced Stock Ledger (`StockMovement`):** Like a bank statement! Instead of erasing your balance and writing a new number, every sale, purchase, damage, return, or website order adds a new `+` or `-` entry. Your real stock is always the sum of all entries—impossible to silently tamper with.
- **Coalescing WooSync Queue (`woosync/stock_sync.py`):** Think of a mailbox slot per product (`pos-stock:42`). If a cashier sells 1 unit three times in 10 seconds, we just update the single note inside slot #42 with the latest stock count instead of spamming the website with 3 separate API calls.
- **Circuit Breaker (`woosync/client.py`):** Like a household electrical fuse. If WooCommerce fails 3 times in a row (timeout / 429 / 503), the sync "trips open" for 5 minutes so we stop hammering a struggling server and let POS billing stay fast.

---

## 4. 25 General Technical Viva Questions & Answers

1. **Q: What architecture does Artyflakes POS follow?**  
   A: A Django Modular Monolith following the MVT pattern with a dedicated Service Layer (`services.py`, `engine.py`, `stock_sync.py`) across 12 custom apps.
2. **Q: Why is it called a modular monolith instead of microservices?**  
   A: All modules run in one deployable Django process sharing one database, avoiding microservice network overhead while keeping business domains cleanly separated by app.
3. **Q: How does the app prevent floating-point rounding bugs in billing?**  
   A: `pos/services.py` converts all prices to whole integer paise, percentages to basis points, and quantities to milli-units, using exact half-up integer division `div_round(a, b) = (2*a + b) // (2*b)`.
4. **Q: Why doesn't `Product` have a `stock` column?**  
   A: Stock is derived dynamically via `SUM(StockMovement.quantity)`. Every change creates an immutable audit record, preventing silent stock overwrites and race-condition drift.
5. **Q: How do you prevent double-charging if a cashier double-clicks "Complete Sale"?**  
   A: Every cart sends a unique `client_token` stored with `unique=True` on `Sale`. Duplicate requests or race conditions (`IntegrityError`) return the original invoice instead of creating a second bill.
6. **Q: How do you prevent race conditions between two cashiers checking out the same product?**  
   A: `create_sale()` wraps checkout in `transaction.atomic()` and locks `Product` rows via `select_for_update().order_by("pk")` (consistent ordering prevents deadlocks).
7. **Q: Why do `SaleItem` and `PurchaseItem` duplicate `product_name`, `hsn_code`, and `cost_price`?**  
   A: Historical immutability (intentional denormalization). If an admin later changes a product's name, price, or GST rate, past invoices and profit reports remain accurate.
8. **Q: How does the system generate PDFs without WeasyPrint or ReportLab?**  
   A: `core/pdf.py` implements a custom dependency-free PDF-1.4 writer generating raw PostScript drawing operators, Helvetica Type1 font objects, and the byte-offset `xref` table directly in Python.
9. **Q: How does the system run background WooCommerce sync without Celery or Redis?**  
   A: It uses a SQL-backed job queue (`ProductSyncJob`) with row-level leasing (`select_for_update`), triggered post-commit and drained by bounded CLI commands or a token-protected HTTPS endpoint (`/woo/worker/run/`).
10. **Q: What happens to a POS sale if WooCommerce is completely offline?**  
    A: Nothing breaks! Stock sync is enqueued inside `transaction.on_commit(..., robust=True)`. The POS sale commits immediately in milliseconds and WooCommerce catches up later.
11. **Q: What is the difference between Authentication and Authorization in your project?**  
    A: Authentication verifies *who* you are (Django sessions + PBKDF2 password hashing). Authorization checks *what* you can do (`User.is_admin_role`, `AdminRequiredMixin`, ownership checks).
12. **Q: How are WooCommerce webhooks secured?**  
    A: `POST /woo/webhook/products/` computes HMAC-SHA256 of the raw request body using `WOO_WEBHOOK_SECRET` and compares against `X-WC-Webhook-Signature` using constant-time `hmac.compare_digest()`.
13. **Q: Why is `hmac.compare_digest()` used instead of `==`?**  
    A: To prevent timing attacks where an attacker measures comparison duration to guess secrets byte-by-byte.
14. **Q: How are exported CSV/PDF/Excel files protected from unauthorized direct URL access?**  
    A: They are stored in `PRIVATE_DOWNLOAD_ROOT` (outside `MEDIA_ROOT`) and served through `core.views.download_file()` which verifies `can_access_download()` and defends against path traversal using `candidate.relative_to(root)`.
15. **Q: What is CSV formula injection and how does the project prevent it?**  
    A: Malicious strings starting with `=`, `+`, `-`, or `@` can execute formulas in Excel. Export views pass text through `_safe()` / `safe()` which prepends a single quote `'`.
16. **Q: What is a circuit breaker and how is it implemented in `woosync`?**  
    A: After `3` consecutive `429`/`503`/timeout/connection errors, `SyncState.circuit_open_until` is set 5 minutes ahead so requests fail fast and allow WooCommerce to recover.
17. **Q: How does adaptive batching work in `woosync`?**  
    A: Batch size starts at 10, halves on any API error or latency `> 8s` (down to 1), and increments by 1 after 10 clean requests.
18. **Q: What makes this app a Progressive Web App (PWA)?**  
    A: It serves `/manifest.webmanifest` (icons, standalone mode, shortcuts), `/sw.js` (network-first assets, offline fallback page), and `pwa.js` (install prompt & update toast).
19. **Q: Why does `sw.js` explicitly bypass `/woo/`, `/downloads/`, `/admin/`, and HTML caching?**  
    A: Caching authenticated POS pages, APIs, or webhooks in a service worker risks serving stale financial data or exposing data across user sessions.
20. **Q: How does the app support both PostgreSQL and MySQL?**  
    A: `config/settings.py` checks `DB_ENGINE`: `"mysql"` uses Django's MySQL backend with `utf8mb4` and `STRICT_TRANS_TABLES`; otherwise it uses PostgreSQL. `config/__init__.py` adds a PyMySQL fallback shim.
21. **Q: How do year-scoped counters prevent duplicate invoice numbers?**  
    A: `InvoiceCounter.next_invoice_no()` runs `select_for_update().get_or_create(year=year)` inside `transaction.atomic()`, serializing concurrent requests for `AF-YYYY-NNNN`.
22. **Q: What is the difference between `void_sale()` and `create_return()`?**  
    A: `void_sale()` cancels an entire bill (only if it has no returns) and marks `status="voided"`. `create_return()` handles partial or full item returns on a completed bill and records a `SaleReturn` (`AF-R-YYYY-NNNN`).
23. **Q: How does the project handle "stale CSRF token" errors on the login page?**  
    A: Custom `CSRF_FAILURE_VIEW = "accounts.views.csrf_failure"` redirects failed login POSTs back to `/accounts/login/?csrf_retry=1` with a fresh token instead of showing a 403 error.
24. **Q: Why isn't `Purchase` subtracted from `Net Profit` on the Dashboard?**  
    A: To avoid double-counting. Product cost is already deducted as Cost of Goods Sold (COGS) inside `Gross Profit` when each item is sold.
25. **Q: What are the biggest current limitations of the project?**  
    A: Single-tenant schema (not multi-tenant SaaS yet), `end_of_day` not filtering voided sale payments, client-supplied `price` override lacking admin check, purchase GST hardcoded to `igst`, and limited automated test coverage (43 tests).

---

## 5. 15 Django & Database Questions & Answers

1. **Q: What is `AUTH_USER_MODEL` set to and why?**  
   A: `"accounts.User"`, inheriting `AbstractUser`, to add `role` and `phone` cleanly from the initial migration.
2. **Q: What is `TimeStampedModel`?**  
   A: An abstract Django model (`class Meta: abstract = True`) in `core/models.py` adding `created_at` and `updated_at` with no database table of its own.
3. **Q: Explain `select_related` vs `prefetch_related` with an example from this codebase.**  
   A: `select_related("customer", "cashier")` uses SQL `JOIN` for FK/OneToOne (e.g. `sale_list`); `prefetch_related("payments", "items")` runs a second query for reverse/M2M sets to avoid N+1 queries.
4. **Q: Why does `StockMovementManager` override `bulk_create()`?**  
   A: Django does not fire `post_save` signals on `bulk_create()`, so the override manually triggers `schedule_stock_sync()` after commit.
5. **Q: What database constraint prevents duplicate sibling category names regardless of case?**  
   A: `UniqueConstraint(Coalesce("parent", Value(0)), Lower("name"), name="inventory_category_name_per_parent")` in `inventory/models.py:25-33`.
6. **Q: What `CheckConstraint`s exist in the database?**  
   A: `promotion_item_exactly_one_target` (`promotions_promotionitem`), `expense_amount_positive`, and `expense_void_fields_match_status` (`expenses_expense`).
7. **Q: Why is `on_delete=models.PROTECT` used on `Sale.customer` and `SaleItem.product`?**  
   A: To stop accidental deletion of customers or products that have legal/financial transaction history.
8. **Q: What is a singleton model in this codebase?**  
   A: `StoreSettings`, `PrintSettings`, and `SyncState` force `self.pk = 1` in `save()` and raise `ValidationError` in `delete()`.
9. **Q: How does `transaction.on_commit()` work?**  
   A: It defers a callback (like enqueueing a WooCommerce sync job) until after the enclosing SQL transaction successfully commits, ensuring rolled-back transactions never trigger side effects.
10. **Q: What is a context processor in Django? Which custom one exists here?**  
    A: A function adding variables to every template context. `storeconfig.context_processors.store` injects `store_name` and `store_logo_url` for authenticated users.
11. **Q: What is the difference between `auto_now_add=True` and `auto_now=True`?**  
    A: `auto_now_add` sets timestamp once on creation (`created_at`); `auto_now` updates it on every `.save()` (`updated_at`).
12. **Q: What middleware serves static files in production?**  
    A: `whitenoise.middleware.WhiteNoiseMiddleware`, loaded conditionally in `config/settings.py:77` right after `SecurityMiddleware`.
13. **Q: Why does `pos/migrations/` have 10 migrations and `woosync/migrations/` have 11?**  
    A: Because features evolved iteratively (e.g. `pos` added returns, held sales, drawer events, promos, cash movements, credit payments, WooCommerce source fields, and discount shares over time).
14. **Q: What happens when you delete a `Contact` that has sales?**  
    A: `people/views.py` detects `contact.sales.exists()` (or catches `ProtectedError`) and archives it (`is_active=False`) instead of deleting the row.
15. **Q: How does `core/views.py` avoid `QuerySet` pagination bugs?**  
    A: It copies `request.GET`, pops `"page"`, and passes `querystring` so filter parameters persist across page links.

---

## 6. 10 Project-Specific Workflow Questions & Answers

1. **Q: How does the POS screen know the cashier's discount limit and how does checkout enforce it?**  
   A: Checkout reads `StoreSettings.load().cashier_max_discount_percent` and checks `manual * 10000 > max_bp * base` (excluding automatic promos). *(Note: UI `screen()` currently reads static `settings.POS_CASHIER_MAX_DISCOUNT_PERCENT` — a documented bug.)*
2. **Q: What happens if a promotion starts or expires while items are already sitting in the cashier's cart?**  
   A: `pos.js` sends `expected_total` to `/api/checkout/`. The server re-evaluates `rules_for()`, detects the mismatch, and returns HTTP `409` prompting the cashier to review the refreshed total.
3. **Q: How does partial return rounding stay exact across 3 separate returns of 1 line item?**  
   A: On the final remaining quantity (`r_milli == left_milli`), `create_return()` refunds `line_paise - paid_back` and `tax_paise - tax_back` verbatim instead of rounding again.
4. **Q: How does `woosync` avoid an infinite loop when a website order reduces POS stock?**  
   A: `reconcile_stock()` tags its `StockMovement` with `source="woocommerce"`. Both `signals.py` and `StockMovementManager.bulk_create()` explicitly ignore movements with `source == "woocommerce"`.
5. **Q: How does `holdback_units` work?**  
   A: If real POS stock is `10` and `holdback_units` is `2`, WooCommerce is pushed `max(0, 10 - 2) = 8`, reserving a safety buffer for walk-in customers.
6. **Q: How can WooCommerce sync run on GoDaddy shared hosting without Cron or Redis?**  
   A: `WOO_INLINE_WORKER=0` keeps web requests fast; an external scheduler triggers `POST /woo/worker/run/` authenticated with `WOO_WORKER_TOKEN`.
7. **Q: How does GSTR-1 distinguish B2B from B2CS and calculate inter-state vs intra-state?**  
   A: Valid customer GSTIN → B2B (`4A` / `9B`); otherwise → B2CS (`7`). Comparing `party_gstin[:2]` vs `shop_gstin[:2]` determines inter-state (`IGST`) vs intra-state (`CGST+SGST`).
8. **Q: What happens if someone tries to delete a `Sale` that has a `SaleReturn`?**  
   A: Both `void_sale()` and `delete_sale()` reject the operation (`CheckoutError`) because returns exist, preserving audit integrity.
9. **Q: How does a Credit Sale get paid later?**  
   A: Checkout allows `tendered < total` when `allow_credit=True` and a named customer is selected. Later payments are recorded as `CreditPayment` rows via `/credit-payments/<pk>/collect/`.
10. **Q: What happens if two cashiers click "Resume" on the same Held Sale simultaneously?**  
    A: `held_resume()` runs `HeldSale.objects.filter(pk=pk).delete()[0]` inside `transaction.atomic()`. Only one request deletes 1 row and receives the cart; the second sees `0` and receives HTTP `404`.
