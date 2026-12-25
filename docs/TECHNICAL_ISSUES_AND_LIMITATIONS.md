# Artyflakes POS — Known Issues, Bugs & Technical Limitations

> **Document Scope:** Section 14 (Evidence-Based Audit of Bugs, Security Gaps, Incomplete Features, Unused Code & Technical Debt)  
> **Note:** No source files were modified. Every finding below was directly verified from the codebase.

---

## 1. Security & Authorization Findings

| Severity | Finding | File & Line Reference | Impact |
|---|---|---|---|
| **High** | **Cashier can override unit price in checkout** | `pos/services.py:242-246, 305` | `create_sale()` accepts client-supplied `item["price"]` and computes `promo`/discounts/limits from that overridden price without checking `user.is_admin_role` or enforcing `min` price / `mrp`. A cashier (or crafted POST) could bill an item at `₹0.01` and pass the discount limit check. |
| **Medium** | **Product CSV export leaks `cost_price` to Cashiers** | `inventory/views.py:329-351` | `product_export()` has `requires_admin=False` and writes `p.cost_price` into `products.csv`, even though the dashboard and `purchase_export` deliberately restrict cost/profit figures to admins. |
| **Medium** | **Insecure default `SECRET_KEY` and `DEBUG=True`** | `config/settings.py:27-33` | If `.env` is missing or omits `DJANGO_SECRET_KEY`/`DJANGO_DEBUG`, Django starts with a hardcoded insecure key and `DEBUG=True`. |
| **Medium** | **Cross-user `HeldSale` and `CreditPayment` access** | `pos/views.py:810-915, 444-500` | Any cashier can view/resume/delete any other cashier's held bills and collect credit payments against any cashier's completed sales. *(Confirm whether intentional for shared counter terminals.)* |
| **Low** | **`pos_locked` session check missing on secondary endpoints** | `pos/views.py` | Lock state is checked in `checkout`, `held_save`, `held_resume`, `drawer_open`, `cash_move`, but not in `held_list`, `held_delete`, `customer_create`, `sale_note`, or `print_settings_save`. |
| **Low** | **CSRF exempt + no rate limit on `/woo/worker/run/`** | `woosync/views.py:698-747` | Token-protected via `hmac.compare_digest`, which is strong, but repeated invalid requests aren't rate-limited. |

---

## 2. Verified Business Logic & Data Bugs

| Severity | Finding | File & Line Reference | Evidence / Impact |
|---|---|---|---|
| **High** | **End-of-Day report counts payments from VOIDED sales** | `pos/views.py:521-536` | `end_of_day()` queries `Payment.objects.filter(created_at__gte=start, ...)` and `CreditPayment.objects.filter(...)` **without** filtering `sale__status=Sale.Status.COMPLETED`. Because `void_sale()` keeps `Payment` rows intact, voided cash/UPI sales inflate expected drawer cash! |
| **High** | **Bulk Purge breaks header-to-line financial integrity** | `inventory/views.py:276-325` | `bulk_purge_products()` permanently deletes `SaleItem`, `SaleReturnItem`, `PurchaseItem`, and `WebOrderItem` rows while leaving `Sale.total`, `Purchase.grand_total`, and `WebOrder.total` unchanged. Afterward, reports summing line items disagree with invoice headers. |
| **Medium** | **Product CSV Import assigns hierarchy to ROOT category** | `inventory/product_import.py:66-74, 212-215` | `import_category_from_string("A > B > C")` creates child categories `B` and `C`, **but returns `root` (`A`)** instead of `current_parent` (`C`). Products end up in the top-level category rather than the leaf subcategory. |
| **Medium** | **All Purchase GST saved as `igst` (even intra-state)** | `purchase/services.py:146` | Hardcodes `cgst=Decimal("0.00"), sgst=Decimal("0.00"), igst=gst_total`. Consequently, `reports/gstr3b.py:67` warns on every intra-state GST purchase that the tax type does not match the supplier's state. |
| **Medium** | **`Collected credit payments` report queries wrong model** | `reports/builders_sales.py:169-203` | Queries `Payment` (initial checkout payments) instead of `CreditPayment` (later credit collections) and displays an outdated note: *"The POS does not currently record credit balances or later credit collections."* |
| **Medium** | **POS screen ignores DB `cashier_max_discount_percent`** | `pos/views.py:50` | `screen()` reads `settings.POS_CASHIER_MAX_DISCOUNT_PERCENT` (static `10`), whereas `create_sale()` enforces `StoreSettings.load().cashier_max_discount_percent` (DB value edited on Store Settings). |
| **Low** | **Misleading error message in `PrintSettings` validation** | `storeconfig/printing.py:83` | `INTS` validation always raises `"Decimal places must be between {low} and {high}."` even when validating `r_font_size` (80–150). |
| **Low** | **URL typo: `/dashbord/`** | `config/urls.py:22` | Mounted at `path("dashbord/", include("dashboard.urls"))` (missing `a`). Reversing `dashboard:home` works, but typed URLs to `/dashboard/` return 404. |
| **Low** | **Typo in fallback `WOO_URL`** | `config/settings.py:232` | Default URL is `"https://hitesartcraft.com"` (missing `h`), while `ALLOWED_HOSTS` uses `hiteshartcraft.com`. |
| **Low** | **Duplicate `TIME_ZONE` & duplicate imports** | `config/settings.py:161, 198`; `pos/views.py:6,18,24,31,38` | Harmless redundancy left from edits. |

---

## 3. Incomplete, Placeholder & Partially Implemented Features

| Feature | Current State | File Reference |
|---|---|---|
| **Multi-tenant SaaS Architecture** | **Not implemented.** `StoreSettings`, `PrintSettings`, `SyncState` are singletons (`pk=1`). | `storeconfig/models.py`, `woosync/models.py` |
| **POS `F7 Transfer` Button** | Disabled in UI (`title="Coming soon"`). | `templates/pos/screen.html:128` |
| **Post-Sale `Send email` Button** | Disabled in UI (`title="Coming soon"`). Email backend defaults to console. | `templates/pos/screen.html:534`, `config/settings.py:175` |
| **Dashboard `Purchase Return` KPI Card** | Hardcoded to `"—"` (*"Cancelled purchases are left out"*). | `dashboard/views.py:354-355` |
| **Purchase `Expiration date` Report** | Registered builder returns empty list `[]` (*"Expiration dates are not currently recorded"*). | `reports/builders_purchase.py:274-281` |
| **Stock Return Report** | Shows only `PURCHASE_RETURN` movements from purchase cancellations, not physical returns to suppliers. | `reports/builders_stock.py:143-146` |
| **Print Settings Toggles** | `receipt.html` ignores `r_tax_totals`, `r_item_gst`, `r_unit`, `r_summary`; `invoice.html` ignores `i_col_tax`, `i_col_discount`, `i_payments`. | `templates/pos/receipt.html`, `templates/pos/invoice.html` |
| **WooSync `match_view` (API catalog matching)** | Intentionally disabled; redirects to CSV upload mapper. | `woosync/sync.py:421`, `woosync/views.py:203` |
| **Custom `500.html` Error Template** | Missing (only `403.html` and `404.html` exist). | `templates/` |
| **Hardware ESC/POS Drawer Pulse & Printing** | Uses browser `window.print()` and DB log (`DrawerEvent`) only; no direct serial/USB printer commands. | `pos/views.py:926`, `templates/pos/receipt.html` |

---

## 4. Unused Files, Documentation Drift & Hardcoded Values

- **Unused JS File:** `static/js/pos_billing.js` (640 lines, 22.3 KB) is **not loaded by any template**.
- **Deployment Doc Drift:**
  - `DEPLOYMENT_CHECKLIST.md` claims `requirements.txt` targets **Django 5.2 LTS** and uses **PyMySQL**; actual `requirements.txt` pins **`Django==6.1.3`** and **`mysqlclient==2.3.2`** (does **not** list `PyMySQL`, even though `config/__init__.py` falls back to it).
  - `README_DEPLOY.md` and `DEPLOYMENT_CHECKLIST.md` list `woosync.0010` as the latest migration, while `woosync/migrations/0011_alter_syncstate_stock_worker_token.py` exists.
- **Hardcoded Branding:** `templates/pos/receipt.html` and `templates/pos/invoice.html` hardcode `"www.Artyflakes.com"`, `"Artyflakes Brand"`, and `"Manage By Hitesh Sales"` instead of reading `StoreSettings`.
- **Hardcoded Cost Update Flag:** `UPDATE_COST_ON_PURCHASE = True` in `purchase/services.py:18` is not exposed in `StoreSettings`.
- **Hardcoded Print Labels / Font Default:** `storeconfig/models.py:124` defaults receipt font to `"Arial Black"` and `r_darkness="extra"`, which may not exist on all Linux/Mac clients.
- **Sidebar Visibility Quirks:** `templates/base.html` displays `Dashboard` and `Purchase` links to Cashiers even though clicking them redirects back to the POS screen.

---

## 5. Architectural, Database & Performance Concerns

1. **No `LOGGING` config** in `config/settings.py` (relies on Django defaults; no rotating log files or error alerting).
2. **Missing Database Uniqueness on `Contact.phone` & `Contact.email`:** Enforced only in `ContactForm`, so CSV/WooSync/ORM inserts can create duplicates.
3. **`Product.unit` is a `CharField`, not a FK:** Renaming/changing codes is not enforced by DB referential integrity.
4. **Tight Coupling / Circular Dependency (`inventory` ↔ `woosync`):** `inventory/models.py` lazily imports `woosync.stock_sync`, and `inventory/views.py` directly imports `pos.models`, `purchase.models`, and `woosync.models`.
5. **Derived Stock Aggregation Cost:** `with_stock()` computes `SUM(movements__quantity)` across `StockMovement` on every product list, POS search, and dashboard query. As ledger rows grow into millions, this can become a performance bottleneck without periodic snapshots or a materialized balance column.
6. **External CDN Dependency:** Bootstrap, Chart.js, JsBarcode, and `html5-qrcode` load from public CDNs. If a counter loses internet, uncached assets fail to load.
7. **Limited Automated Test Coverage:** Only **43 test methods** exist across 6 apps (`core`: 10, `inventory`: 6, `people`: 5, `pos`: 4, `storeconfig`: 6, `woosync`: 12). Zero tests exist for `accounts`, `dashboard`, `expenses`, `promotions`, `purchase`, and `reports` (including GSTR-1/GSTR-3B).
8. **Session Storage for Product CSV Import:** `inventory/views.py:390` stores up to 10,000 parsed CSV rows directly inside `request.session` (DB-backed session table), which can bloat session rows on large imports.
9. **`config/settings.py` Size / Environment Safety:** Contains fallback literals for `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS`, and `WOOSYNC["URL"]` specific to one store domain.
