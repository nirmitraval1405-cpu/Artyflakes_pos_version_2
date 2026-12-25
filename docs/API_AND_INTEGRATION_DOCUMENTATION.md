# Artyflakes POS — API & External Integration Documentation

> **Document Scope:** Section 9 (Internal JSON APIs, Webhooks & External WooCommerce REST Integration)

---

## 1. Internal AJAX / JSON API Endpoints

All internal endpoints use Django session cookie authentication (`@login_required`) and CSRF protection on `POST`.

### POS APIs (`pos/urls.py`)

| Endpoint | Method | Auth / Role | Request Body / Query | Response |
|---|---|---|---|---|
| `/api/products/` | `GET` | Any staff | `?q=<search>` | `{"results": [{id, name, code, barcode, price (paise), mrp (paise), gst, track, stock, unit, exact, promos}]}` |
| `/api/promotions/` | `GET` | Any staff | `?ids=1,2,3` (max 200) | `{"rules": {"<id>": [{name, kind, value, min}]}}` |
| `/api/customers/` | `GET` | Any staff | `?q=<name/phone>` | `{"results": [{id, name, phone}]}` *(GST/address hidden)* |
| `/api/customers/create/` | `POST` | Any staff | `{name, phone, email, address}` | `201 {"ok": true, "customer": {id, name, phone}}` |
| `/api/checkout/` | `POST` | Any staff *(423 if locked)* | `{client_token, items: [{product_id, quantity, discount, price}], bill_discount, payments: [{method, amount, reference}], allow_credit, customer_id, expected_total, note}` | `200 {ok, duplicate, sale_id, invoice_no, lines, payment_lines, total, paid, due, change, warnings, ...}` / `400` / `409` |
| `/api/sales/<pk>/note/` | `POST` | Admin or owning cashier | `{note}` (≤ 255 chars) | `{"ok": true}` |
| `/api/held/` | `GET` | Any staff | — | `{"results": [{id, customer, items, total, by, at}]}` |
| `/api/held/save/` | `POST` | Any staff *(423 if locked)* | `{items, bill, customer_id, total}` | `{"ok": true, "label": "#<id>"}` |
| `/api/held/<pk>/resume/` | `POST` | Any staff *(423 if locked)* | — | `{"ok": true, items, skipped, bill, customer}` |
| `/api/held/<pk>/delete/` | `POST` | Any staff | — | `{"ok": true}` |
| `/api/drawer/` | `POST` | Any staff *(423 if locked)* | `{reason}` | `{"ok": true}` |
| `/api/cash-movements/` | `POST` | Any staff *(423 if locked)* | `{direction: "in"|"out", amount, reason, note}` | `{"ok": true, movement_id, direction, amount}` |
| `/api/find-sale/` | `GET` | **Admin only** | `?q=<invoice_no or digits>` | `{"ok": true, invoice_no, url}` |
| `/api/lock/` | `POST` | Any staff | — | `{"ok": true}` (sets `session["pos_locked"]=True`) |
| `/api/unlock/` | `POST` | Any staff | `{password}` | `{"ok": true}` / `403` / `429` (after 5 wrong tries) |
| `/api/print-settings/` | `POST` | **Admin only** | `PrintSettings` JSON payload | `{"ok": true, "settings": {...}}` |

### Other Internal JSON Endpoints

| Endpoint | Method | Auth / Role | Purpose |
|---|---|---|---|
| `/dashbord/sales-statistics/?range=<key>` | `GET` | **Admin only** | Returns Chart.js `{labels, tooltips, revenue, expenses, period}` |
| `/inventory/products/barcode/generate/` | `POST` | **Admin only** | Generates unique CODE128 barcode + PNG, returns `{barcode, image_url}` |
| `/inventory/products/barcode/preview/` | `POST` | **Admin only** | Validates barcode & returns cached PNG URL |
| `/inventory/stock/<pk>/quick-edit/` | `POST` | **Admin only** | Updates `{stock, min_stock, track_stock}`, creates `ADJUSTMENT` movement |
| `/downloads/api/recent/` | `GET` | Any staff (scoped) | Returns up to 8 recent `DownloadHistory` items + `processing_count` |
| `/downloads/clear/` | `POST` | Any staff (scoped) | Clears non-processing downloads (returns JSON if `Accept: application/json`) |

---

## 2. External Integration: WooCommerce REST API v3

### Overview
- **Integration Name:** WooCommerce REST API v3 (`woosync/client.py`).
- **Base URL:** `{WOOSYNC["URL"]}/wp-json/wc/v3/` — **HTTPS strictly enforced** (`woosync/client.py:181-182`).
- **Authentication:** Two modes controlled by `WOO_QUERY_AUTH`:
  - Default (`0`): HTTP Basic Auth header (`Authorization: Basic <base64(key:secret)>`).
  - Shared-host fallback (`1`): Query parameters `consumer_key` and `consumer_secret` (credentials redacted from all error strings).
- **Credentials Location:** `.env` only (`WOO_CONSUMER_KEY`, `WOO_CONSUMER_SECRET`) — never hardcoded.

### Outbound API Calls Made by `WooClient`

| Endpoint | HTTP Method | Purpose | File Reference |
|---|---|---|---|
| `products?per_page=1&_fields=id` | `GET` | Connection test | `woosync/client.py:345` |
| `orders` | `GET` | Incremental order polling (`orderby=modified`, `modified_after`, `per_page=20`) | `woosync/sync.py:338` |
| `products` | `GET` | Paginated catalog pull (`per_page=100`, `max_pages=200`) | `woosync/products.py:2215` |
| `products/categories` | `GET` / `POST` | Pull/create categories | `woosync/products.py:197, 982` |
| `products/tags` | `GET` / `POST` | Pull/create tags | `woosync/products.py:629, 1007` |
| `customers` | `GET` | Pull WooCommerce customers into `people.Contact` | `woosync/products.py:575` |
| `products/batch` | `POST` | Batch stock update (`{"update": [{id, manage_stock, stock_quantity}]}`) | `woosync/products.py:1970` |
| `products/{id}` | `PUT` | Single simple product metadata/stock update | `woosync/products.py:1954` |
| `products/{id}/variations/batch` | `POST` | Batch variation stock update | `woosync/products.py:1970` |
| `products/{id}/variations/{vid}` | `PUT` | Single variation stock update | `woosync/products.py:1954` |

### Resilience, Rate Limiting & Circuit Breaker
| Setting (`.env`) | Default | Behavior |
|---|---|---|
| `WOO_TIMEOUT` | `10` s | Socket timeout per HTTP call |
| `WOO_API_RETRIES` | `2` | Retries `GET`/`PUT` on `429, 500, 502, 503, 504`, timeout, or connection error with backoff `min(2.0, 0.4 * 2**attempt)`. `POST` is retried via the job queue instead. |
| `WOO_THROTTLE_SECONDS` | `0.5` s | Minimum sleep gap between sequential requests |
| `WOO_WORKER_BATCH_SIZE` | `10` | Max items per batch (halves on error or `> 8s` latency; grows +1 after 10 clean calls) |
| `WOO_JOB_RETRY_DELAY` | `30` s | Base exponential backoff for failed `ProductSyncJob`s (capped at 3600s; max 10 attempts) |
| `WOO_JOB_LEASE_SECONDS` | `120` s | Lease duration before a crashed job/worker lock is automatically reclaimed |
| `WOO_CIRCUIT_FAILURE_THRESHOLD` | `3` | Consecutive `429`/`503`/timeout/connection failures to trip circuit breaker |
| `WOO_CIRCUIT_OPEN_SECONDS` | `300` s | Duration requests fail fast while circuit is open |

All API calls increment hourly counters in `WooRequestHour` (auto-pruned after 2 days).

---

## 3. Inbound External Webhooks & Machine-to-Machine Endpoints

### 3.1 WooCommerce Product Webhook
- **Endpoint:** `POST /woo/webhook/products/` (`woosync/views.py:669`, `@csrf_exempt`)
- **Authentication:** HMAC-SHA256 signature verified via `hmac.compare_digest()` against `X-WC-Webhook-Signature` using `WOO_WEBHOOK_SECRET` (returns `503` if unset, `401` if invalid).
- **Supported Topics (`X-WC-Webhook-Topic`):** `product.created`, `product.updated`, `product.deleted`.
- **Idempotency:** Uses `X-WC-Webhook-Delivery-ID` (or SHA-256 of canonical JSON payload if absent) as `ProductSyncJob.idempotency_key`.
- **Response:** `202 Accepted` `{"accepted": true, "duplicate": <bool>}` (never runs heavy sync synchronously inside the webhook request).

### 3.2 External Worker Trigger Endpoint
- **Endpoint:** `POST /woo/worker/run/` (`woosync/views.py:698`, `@csrf_exempt`)
- **Authentication:** `Authorization: Bearer <WOO_WORKER_TOKEN>` or `X-WooSync-Token: <WOO_WORKER_TOKEN>` verified with `hmac.compare_digest()` (`503` if unset, `401` if invalid).
- **Request JSON (optional):**
  ```json
  { "mode": "stock", "max_jobs": 10, "max_seconds": 20.0 }
  ```
  - `mode`: `"stock"` (default), `"products"`, `"orders"`, or `"all"`.
  - Safety caps: `1 <= max_jobs <= 25`, `1.0 <= max_seconds <= 25.0`.
- **Response:** `200 {"ok": true, "mode": "...", "jobs": {...}, "orders": {...}}`, `409` if busy/off, `502` on WooCommerce API error.

---

## 4. Other External Services
- **WhatsApp Click-to-Chat (`static/js/pos-done.js:129`):** Pure client-side redirect opening `https://wa.me/<phone>?text=<encoded bill>`. No WhatsApp Business API integration exists.
- **Email:** Configured via `DJANGO_EMAIL_BACKEND` defaulting to `django.core.mail.backends.console.EmailBackend`. No active email-sending flow exists (the "Send email" tile on the POS post-sale screen is disabled).
- **Payment Gateways:** None. UPI, Card, Cheque, and Online are recorded manually by cashiers with optional transaction reference strings.
- **Hardware Printers / Cash Drawers:** Browser `window.print()` with `@page` thermal/A4/A5 CSS. Cash drawer button logs `DrawerEvent` in DB only (no ESC/POS hardware pulse is sent from Django).
