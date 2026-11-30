# Deployment Package (`deployment_ready`)

## Contents
- Clean Django application source (`accounts`..`woosync`, `config`, `templates`, `static`)
- Updated database migrations (`woosync/migrations/0010_...`)
- Bounded management commands (`sync_woo_stock`, `sync_woo_products`, `sync_woo_orders`, `process_woo_jobs`, `sync_woo`)
- `passenger_wsgi.py` and Python 3.11.18 compatible `requirements.txt`
- `.env.example`, `DEPLOYMENT_CHECKLIST.md`, `IMPLEMENTATION_REPORT.md`

## Required Environment Variables (`.env`)
Copy `.env.example` to `.env` on the server and configure:
- `DJANGO_DEBUG=0`
- `DJANGO_SECRET_KEY=<50+ char random secret>`
- `DJANGO_ALLOWED_HOSTS=pos.hiteshartcraft.com,www.pos.hiteshartcraft.com`
- `DJANGO_CSRF_TRUSTED_ORIGINS=https://pos.hiteshartcraft.com,https://www.pos.hiteshartcraft.com`
- `DJANGO_HTTPS=1`
- `DJANGO_SERVE_MEDIA=1`
- `DB_ENGINE=mysql`, `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST=localhost`, `DB_PORT=3306`
- `WOO_URL`, `WOO_CONSUMER_KEY`, `WOO_CONSUMER_SECRET`, `WOO_WEBHOOK_SECRET`
- `WOO_INLINE_WORKER=0` (required on GoDaddy Passenger so web requests only enqueue jobs)
- `WOO_WORKER_TOKEN=<long-random-secret>` (needed if triggering `/woo/worker/run/` from an external scheduler)

## Migration Checklist
1. Back up the production MySQL database before deploying.
2. Apply `woosync.0010_productsyncjob_locked_by_productsyncjob_locked_until_and_more` (`python manage.py migrate`).
3. Run `python manage.py collectstatic --noinput`.
4. Restart the Python application in cPanel.

## Rollback Checklist
1. Switch WooSync OFF in `/woo/` if needed.
2. Restore the previous code files + `.env` and restart Passenger.
3. If rolling back migration `0010`, run `python manage.py migrate woosync 0009` or restore the pre-deploy SQL dump.
