# Artyflakes POS — Team Developer Guide

> **Document Scope:** Section 15 (Onboarding, Setup, Debugging & Safe Feature Development Guide)  
> *No actual passwords, secret keys, or API credentials are included in this guide.*

---

## 1. Required Software

| Software | Requirement | Notes |
|---|---|---|
| **Python** | `3.11+` (`3.11.18` on GoDaddy per `DEPLOYMENT_CHECKLIST.md`) | Verify Django compatibility with `requirements.txt` (`Django==6.1.3` currently requires Python 3.12+ — check local venv version before upgrading!) |
| **Database** | **PostgreSQL 14+** (default) **or** **MySQL 8 / MariaDB** | Controlled by `DB_ENGINE` env var |
| **Git** | Latest | Version control |
| **Browser** | Chrome / Edge (recommended) | Needed to test PWA installation & camera barcode scanning |
| **Code Editor** | VS Code / PyCharm | Recommend Python, Django, and Mermaid extensions |

---

## 2. Environment Setup (Windows PowerShell)

```powershell
# 1. Navigate to the project root
cd d:\Artyflakes-pos_backup\deployment_ready

# 2. Create and activate a virtual environment
python -m venv venv
.\venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt
```

---

## 3. Environment Variables (`.env`)

Create or update `.env` in the project root (never commit `.env` to Git!). Required keys discovered from `config/settings.py` and `.env`:

| Variable | Example / Placeholder | Purpose |
|---|---|---|
| `DJANGO_DEBUG` | `1` (local) / `0` (prod) | Debug mode toggle |
| `DJANGO_SECRET_KEY` | `<50+ random chars>` | Cryptographic signing key |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Comma-separated allowed hostnames |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | `https://your-domain.com` | Comma-separated HTTPS origins |
| `DJANGO_HTTPS` | `0` (local) / `1` (prod SSL) | Enables SSL redirect, secure cookies, HSTS |
| `DJANGO_SERVE_MEDIA` | `1` | Serves `/media/` via Django view |
| `DB_ENGINE` | `postgresql` or `mysql` | Selects database backend in `config/settings.py` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | `<your-db-values>` | Database connection settings |
| `WOO_URL` | `https://your-store.com` | WooCommerce site URL (**must be HTTPS**) |
| `WOO_CONSUMER_KEY`, `WOO_CONSUMER_SECRET` | `<wc-read-write-keys>` | WooCommerce REST API v3 keys |
| `WOO_WEBHOOK_SECRET` | `<random-secret>` | HMAC-SHA256 verification for `/woo/webhook/products/` |
| `WOO_QUERY_AUTH` | `0` (or `1` if host strips headers) | Query-string auth fallback |
| `WOO_INLINE_WORKER` | `0` (prod) / `1` (optional local dev) | Inline background thread toggle |
| `WOO_WORKER_TOKEN` | `<long-random-secret>` | Token for `POST /woo/worker/run/` |
| `WOO_TIMEOUT`, `WOO_API_RETRIES`, `WOO_THROTTLE_SECONDS` | `10`, `2`, `0.5` | REST client tuning |
| `WOO_WORKER_BATCH_SIZE`, `WOO_WORKER_MAX_JOBS`, `WOO_WORKER_MAX_SECONDS` | `10`, `25`, `45.0` | Worker bounds |
| `WOO_JOB_RETRY_DELAY`, `WOO_JOB_LEASE_SECONDS` | `30`, `120` | Queue retry/lease timers |
| `WOO_CIRCUIT_FAILURE_THRESHOLD`, `WOO_CIRCUIT_OPEN_SECONDS` | `3`, `300` | Circuit breaker tuning |

*(Optional env vars referenced in `config/settings.py` & `passenger_wsgi.py`: `DJANGO_MEDIA_ROOT`, `DJANGO_DOWNLOAD_ROOT`, `DJANGO_DOWNLOAD_EXPIRY_HOURS`, `PWA_VERSION`, `DJANGO_EMAIL_BACKEND`, `DJANGO_WSGI_TRACE`.)*

---

## 4. Database Setup, Migrations & Superuser

```powershell
# 1. Create an empty database (PostgreSQL or MySQL) matching DB_NAME in .env
# 2. Check migration plan safely (read-only)
python manage.py showmigrations

# 3. Apply migrations (ONLY on your local dev DB; always back up prod first!)
python manage.py migrate

# 4. Create an admin/superuser account
python manage.py createsuperuser

# 5. (Optional) Collect static files for WhiteNoise testing
python manage.py collectstatic --noinput
```

---

## 5. Running the Development Server & Key URLs

```powershell
python manage.py runserver
```

| Screen | Local URL |
|---|---|
| Login | `http://127.0.0.1:8000/accounts/login/` |
| POS Billing Screen | `http://127.0.0.1:8000/` |
| Admin Dashboard | `http://127.0.0.1:8000/dashbord/` *(note spelling!)* |
| Inventory / Products | `http://127.0.0.1:8000/inventory/products/` |
| Stock Overview | `http://127.0.0.1:8000/inventory/stock/` |
| Purchases | `http://127.0.0.1:8000/purchase/` |
| Expenses | `http://127.0.0.1:8000/expenses/` |
| Contacts | `http://127.0.0.1:8000/people/contacts/` |
| Promotions | `http://127.0.0.1:8000/promotions/` |
| Reports & GST | `http://127.0.0.1:8000/reports/` |
| Store Settings & Users | `http://127.0.0.1:8000/settings/store/` |
| WooCommerce Sync | `http://127.0.0.1:8000/woo/` |
| Downloads History | `http://127.0.0.1:8000/downloads/` |
| Django Admin | `http://127.0.0.1:8000/admin/` |

### Running WooSync Workers Manually (Safe One-Shot)
```powershell
python manage.py sync_woo_stock --once
python manage.py sync_woo_orders --once --force
python manage.py cleanup_downloads
```

### Running Existing Tests
```powershell
python manage.py test core inventory people pos storeconfig woosync
```

---

## 6. How to Understand the Codebase Quickly (Recommended Reading Order)

1. `config/settings.py` & `config/urls.py` (5 min) — see all apps, DB engines, and URL prefixes.
2. `accounts/models.py` & `core/permissions.py` (2 min) — understand `User.is_admin_role`.
3. `inventory/models.py` & `inventory/stock.py` (10 min) — understand the append-only `StockMovement` ledger.
4. `pos/models.py` & `pos/services.py` (15 min) — understand integer-paise math, `compute_bill()`, and `create_sale()`.
5. `woosync/models.py`, `signals.py`, and `stock_sync.py` (15 min) — understand how sales trigger async stock updates.

---

## 7. Common Errors & Debugging Tips

| Symptom | Likely Cause | Fix / Where to Check |
|---|---|---|
| `404` at `/dashboard/` | URL typo in `config/urls.py:22` | Use `/dashbord/` (or reverse `dashboard:home`). |
| `OperationalError` / DB connection refused | Wrong `DB_ENGINE`, `DB_NAME`, or DB service stopped | Verify DB server is running and `.env` matches credentials. |
| `MySQLdb` import error on Windows/cPanel | Missing C headers for `mysqlclient` | `config/__init__.py` auto-falls back to `PyMySQL` if installed (`pip install pymysql`). |
| WooSync says "connection is not set up" | Missing `WOO_URL`/`WOO_CONSUMER_KEY`/`WOO_CONSUMER_SECRET` or plain `http://` | Ensure `WOO_URL` starts with `https://` (`woosync/client.py:181`). |
| WooSync jobs stay `pending` forever | `WOO_INLINE_WORKER=0` and no worker ran | Run `python manage.py sync_woo_stock --once` or trigger `POST /woo/worker/run/`. |
| Cashier sees old discount limit on POS | `pos/views.py:50` reads static `settings.POS_CASHIER_MAX_DISCOUNT_PERCENT` | Known bug — backend `create_sale()` still enforces DB value! |
| GSTR-1/3B says "Add your GSTIN first" | `StoreSettings.gstin` is blank | Go to `/settings/store/` and enter a valid 15-char GSTIN. |
| Changes to CSS/JS don't appear | Browser cache or Service Worker | Hard refresh (`Ctrl+Shift+R`) or bump `PWA_VERSION` in `.env` and `?v=` query strings. |
| `403 Forbidden` on admin pages | Logged in as `cashier` | Log in with an `admin` or superuser account. |

---

## 8. How to Safely Implement a New Feature

1. **Put business logic in `services.py`**, not directly inside views or templates.
2. **Wrap multi-table writes in `transaction.atomic()`** and lock counters/stocks with `select_for_update()`.
3. **Never mutate `StockMovement` rows** — always append a compensating row (`ADJUSTMENT`, `SALE_RETURN`, etc.).
4. **Never mutate money with `float`** — use `Decimal` (or whole integer paise like `pos/services.py`).
5. **Protect every view:** Use `AdminRequiredMixin` or `@login_required` + explicit `is_admin_role` check.
6. **Add a `client_token` idempotency field** on any new financial creation form/API.
7. **Always use `core.downloads.serve_recorded_download()`** for CSV/PDF/Excel exports (so they get history tracking, path safety, and expiry cleanup).
8. **Run `python manage.py makemigrations --check --dry-run`** before committing model changes.
9. **Add unit tests** in `<app>/tests.py` covering both happy paths and permission/validation failures.
