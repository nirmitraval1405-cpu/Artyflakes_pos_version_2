# GoDaddy Deployment Checklist

## Before You Start
- [ ] Take a full MySQL database backup (`.sql`) via phpMyAdmin.
- [ ] Keep a backup archive of any currently deployed code on GoDaddy.
- [ ] Confirm Python version in cPanel **Setup Python App** is **`3.11.18`** (since `requirements.txt` targets Django 5.2 LTS for cPanel Python 3.11 compatibility).

---

## Step 1 — Upload & Extract Package
- [ ] Upload `deployment_ready.zip` via cPanel **File Manager** into your Python app folder (e.g. `/home/<cpaneluser>/artyflakes_pos/`).
- [ ] Extract `deployment_ready.zip` directly into that folder so `manage.py`, `passenger_wsgi.py`, and `requirements.txt` sit at the app root.

---

## Step 2 — Configure Production `.env`
- [ ] Copy `.env.example` to `.env` on the server (never upload your local `.env`).
- [ ] Set real production values in `.env`:
  - `DJANGO_DEBUG=0`
  - `DJANGO_SECRET_KEY=<new-50+-char-random-string>`
  - `DJANGO_ALLOWED_HOSTS=pos.hiteshartcraft.com,www.pos.hiteshartcraft.com`
  - `DJANGO_CSRF_TRUSTED_ORIGINS=https://pos.hiteshartcraft.com,https://www.pos.hiteshartcraft.com`
  - `DJANGO_HTTPS=1` (once SSL certificate is active)
  - `DJANGO_SERVE_MEDIA=1`
  - `DB_ENGINE=mysql`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST=localhost`, `DB_PORT=3306`
  - `WOO_URL`, `WOO_CONSUMER_KEY`, `WOO_CONSUMER_SECRET`, `WOO_WEBHOOK_SECRET`
  - `WOO_INLINE_WORKER=0` *(keep `0` so POS requests never spawn background threads)*
  - `WOO_WORKER_TOKEN=<long-random-secret>` *(if using external HTTP worker triggers)*

---

## Step 3 — cPanel Python App Setup
- [ ] Open cPanel **Setup Python App**:
  - **Python version:** `3.11.18`
  - **Application root:** your extracted folder path
  - **Application URL:** `pos.hiteshartcraft.com`
  - **Application startup file:** `passenger_wsgi.py`
  - **Application Entry point:** `application`
- [ ] Click **Run Pip Install** selecting `requirements.txt`. *(Uses `PyMySQL` so no C compiler headers are needed on shared hosting.)*

---

## Step 4 — Database Setup & Migrations
- [ ] In cPanel **MySQL Databases**, verify the DB, user, and **All Privileges** grant exist.
- [ ] If importing your local database dump (`artyflakes_pos.sql`), import it via cPanel **phpMyAdmin** (ensure `utf8mb4_0900_ai_ci` is replaced with `utf8mb4_unicode_ci` if cPanel uses MariaDB).
- [ ] Ensure migration `woosync.0010_productsyncjob_locked_by_productsyncjob_locked_until_and_more` is applied:
  - If deploying fresh or migrating an older DB, run `python manage.py migrate` (via cPanel **Execute Python Script** / terminal if available, or import the updated post-0010 local SQL dump).
- [ ] Run `python manage.py collectstatic --noinput` so `staticfiles/` is populated for WhiteNoise.

---

## Step 5 — Restart & Verify Live App
- [ ] Restart the app in cPanel **Setup Python App**.
- [ ] Log in to the POS and confirm:
  - [ ] Dashboard and `/woo/` load cleanly with CSS/JS styling.
  - [ ] Completing a quick test POS sale responds fast without delays or errors.
  - [ ] If WooSync is ON, check `/woo/` shows pending stock job queued cleanly without stalling POS checkout.
- [ ] Set up your external worker trigger:
  - **If Remote MySQL port 3306 works:** schedule `manage.py sync_woo_stock --once`, `sync_woo_orders --once`, `sync_woo_products --once` on an external machine.
  - **If port 3306 is blocked (typical GoDaddy shared hosting):** schedule external HTTPS `POST` requests to `https://pos.hiteshartcraft.com/woo/worker/run/` with header `X-WooSync-Token: <WOO_WORKER_TOKEN>`.

---

## Step 6 — Rollback Checklist (If Needed)
- [ ] Disable WooSync in `/woo/` (`toggle` OFF) if sync errors occur (POS keeps working offline).
- [ ] Restore previous code archive + `.env` in File Manager and restart Passenger.
- [ ] If rolling back DB schema from `woosync.0010` to `0009`, run `python manage.py migrate woosync 0009` or restore your pre-deploy `.sql` dump via phpMyAdmin.
