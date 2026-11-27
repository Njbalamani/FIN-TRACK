# Installation

This guide covers local development with SQLite, local PostgreSQL/Redis/Celery, and the Docker Compose full stack.

## 1. Prerequisites

- Python 3.12 with `pip`
- Git (optional, for cloning)
- Windows PowerShell, macOS Terminal, or a Linux shell
- Optional: PostgreSQL 16, Redis 7
- Optional for containers: Docker Engine/Desktop with Compose v2
- Optional: GNU Make for the Makefile targets, `pre-commit` for git hooks

Verify Python:

```powershell
# Windows
py -3.12 --version
```

```bash
# Linux / macOS
python3.12 --version
```

## 2. Get the project

Use your existing checkout, or clone the owner-provided repository URL:

```bash
git clone <owner-provided-url> FinTrack-Pro
```

Then work from the `FinTrack-Pro` directory.

## 3. Create a virtual environment

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

If activation is blocked, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` and activate again. Do not change the machine-wide policy unless you intend to.

### Linux / macOS

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
```

## 4. Install dependencies

With the virtual environment active:

```bash
python -m pip install -r requirements.txt
```

If a wheel build fails, upgrade `pip` again and confirm `python --version` reports 3.12. `psycopg2-binary` is used for PostgreSQL, so a local PostgreSQL server installation is not required just to install packages. `drf-spectacular` is included and generates the API schema; no separate documentation service is needed.

With Make available, `make install` installs dependencies and `make env` prepares the environment file. Without Make, use the explicit commands in this guide.

## 5. Create and configure `.env`

```powershell
# Windows
Copy-Item .env.example .env
```

```bash
# Linux / macOS
cp .env.example .env
```

Generate a real secret key:

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Replace `SECRET_KEY` in `.env` with the generated value. For local development, `DB_ENGINE=sqlite` is enough and no database server is needed.

Key settings:

| Variable | Meaning |
| --- | --- |
| `SECRET_KEY` | Django signing secret; keep it private |
| `DEBUG` | `True` only for local development; use `False` in deployment |
| `ALLOWED_HOSTS` | Comma-separated hostnames Django may serve |
| `DB_ENGINE` | `sqlite` (default) or `postgresql` |
| `SQLITE_NAME` | SQLite filename relative to the project root (default `fintrack_pro.sqlite3`) |
| `DB_NAME` | PostgreSQL database name with `DB_ENGINE=postgresql` (default `fintrack_pro`) |
| `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | PostgreSQL connection settings |
| `DB_SSLMODE` | PostgreSQL SSL mode; default `prefer`, use `require` for remote production databases |
| `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Redis URLs for broker and results |
| `STRIPE_SECRET_KEY` | Must be `sk_test_...`; never use a live key |
| `PAYMENTS_ENABLED` | Must be `True` before test checkout sessions can be created |
| `DEFAULT_CURRENCY` | Display currency default (`USD` in the template) |
| `EMAIL_BACKEND` | Console backend by default; configure a real backend for deployed reminders |

Keep `.env` out of Git and Docker images. `.gitignore` and `.dockerignore` already exclude it. Documentation routes are public regardless of these settings; set `DEBUG=False` and correct `ALLOWED_HOSTS` before exposing the app. A generated OpenAPI schema is committed at `docs/openapi.yaml`.

## 6. Initialize the database and create an admin user

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open:

- App: `http://127.0.0.1:8000/`
- Login: `http://127.0.0.1:8000/accounts/login/`
- Password change: `http://127.0.0.1:8000/accounts/password/`
- Financial health page: `http://127.0.0.1:8000/financial-health/` (requires login; sidebar **Health**)
- Digest page: `http://127.0.0.1:8000/digest/` (requires login; sidebar **Digest**; `?period=week|month`, invalid values fall back to week)
- Spending anomalies page: `http://127.0.0.1:8000/spending-anomalies/` (requires login; sidebar **Anomalies**)
- Receipt vault page: `http://127.0.0.1:8000/receipts/` (requires login; sidebar **Receipts**)
- API access page: `http://127.0.0.1:8000/api-tokens/` (requires login; sidebar **API access**)
- Admin: `http://127.0.0.1:8000/admin/`
- API dashboard: `http://127.0.0.1:8000/api/dashboard/` (requires login or token)
- Receipts API: `http://127.0.0.1:8000/api/receipts/` (requires login or token)
- API v1 alias: `http://127.0.0.1:8000/api/v1/dashboard/` (same endpoints under `/api/`)
- Public API docs: `/api/docs/` (Swagger UI), `/api/redoc/` (ReDoc), `/api/schema/` (YAML)
- Public liveness: `http://127.0.0.1:8000/health/`
- Public readiness: `http://127.0.0.1:8000/health/ready/` (database check; HTTP 503 when unavailable)

The health views are also available in OpenAPI at `/api/health/`, `/api/health/ready/`, `/api/v1/health/`, and `/api/v1/health/ready/`. All responses include `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()`, and `X-Request-ID` (an incoming value or a generated one). Request logs record `method`, `path`, `status`, `duration_ms`, `request_id`, and `user_id`. DRF limits requests to 1000/day per user, with scoped limits of auth 20/min, import 30/hour (CSV imports, previews, and receipts), insights 20/hour, reports 30/hour, and export 30/hour; the public health endpoints are not throttled.

Receipt uploads are stored under `MEDIA_ROOT/receipts/<user_id>/<uuid>.<ext>` and managed through `/api/receipts/` or the `/receipts/` page; both use the shared `finance/receipts.py` service for validation, SHA-256 deduplication, sanitized filenames, and file cleanup, and upload/delete actions are audited.

If you bind to another host, for example `python manage.py runserver 0.0.0.0:8000`, add that hostname to `ALLOWED_HOSTS`.

## 7. Optional: use PostgreSQL locally

Create a role and database, for example in `psql`:

```sql
CREATE ROLE fintrack LOGIN PASSWORD 'change-me';
CREATE DATABASE fintrack_pro OWNER fintrack;
```

Update `.env`:

```dotenv
DB_ENGINE=postgresql
DB_NAME=fintrack_pro
DB_USER=fintrack
DB_PASSWORD=change-me
DB_HOST=127.0.0.1
DB_PORT=5432
```

Then rerun:

```bash
python manage.py migrate
python manage.py createsuperuser
```

Use a stronger password than the example. `DB_NAME` is the PostgreSQL database name; local SQLite uses `SQLITE_NAME` instead.

## 8. Optional: Redis and Celery locally

Start Redis, for example:

```bash
docker run --name fintrack-redis -d -p 6379:6379 redis:7
```

Or use a locally installed `redis-server`. Confirm the `.env` broker/result URLs point to it, then run these in separate terminals with the virtual environment active:

```bash
celery -A fintrack_pro worker -l info
celery -A fintrack_pro beat -l info
```

Beat runs recurring-payment reminders daily and budget alert checks every six hours. Asynchronous insight generation is triggered by `POST /api/insights/generate/?async=true`; it does not require a beat schedule entry.

The app works without Redis for basic CRUD and synchronous insights, but queued insights, reminders, and budget checks need the worker/beat services. For a one-off synchronous alternative, run `python manage.py run_daily_jobs`, which performs the recurring reminder and budget alert checks without Celery.

## 9. Docker Compose full stack

1. Create `.env` from `.env.example` and set a real `SECRET_KEY` and `DB_PASSWORD`.
2. Keep `DEBUG=False` for container runs; Compose explicitly sets `DEBUG=false` for app services.
3. Build and initialize:

```bash
docker compose build
docker compose up -d db redis
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py createsuperuser
docker compose up -d web celery_worker celery_beat
```

4. Open `http://127.0.0.1:8000/`.

Useful commands:

```bash
docker compose ps
docker compose logs -f web
docker compose logs -f celery_worker
docker compose restart web
docker compose down
docker compose down -v   # also removes the PostgreSQL volume; destructive
```

In Compose, `db` maps `DB_NAME`/`DB_USER`/`DB_PASSWORD` to `POSTGRES_DB`/`POSTGRES_USER`/`POSTGRES_PASSWORD`. Web and Celery services force `DB_ENGINE=postgresql`, `DB_HOST=db`, and Redis URLs using the `redis` service name. The image runs `collectstatic` at build time and starts Gunicorn as a non-root user.

## 10. Checks, tests, and schema

```bash
python manage.py check
python manage.py test finance
python manage.py collectstatic --noinput
```

With Make installed, the equivalents are `make check`, `make test`, and `make collectstatic`. `make lint` and `make format` run ruff, `make schema` regenerates `docs/openapi.yaml`, and `make clean` removes generated artifacts. These commands run unchanged in PowerShell when Make is available; otherwise use the `python manage.py ...` forms shown above.

For local hooks and coverage (install the developer tools first):

```bash
python -m pip install pre-commit coverage ruff
pre-commit install
python -m coverage run manage.py test finance
python -m coverage report
```

CI (`.github/workflows/ci.yml`) uses Python 3.12 with PostgreSQL 16 and Redis 7 and runs migrations, ruff, spectacular schema validation, and coverage tests. The test suite includes 59 tests with 90.37% coverage, covering API documentation/schema, password changes, goal notifications, recurring expense recording, CSV previews, validated list filters, insight read/unread actions, receipt upload/list/download/delete, receipt validation, checksum deduplication, receipt file cleanup, per-user receipt isolation, management commands and data retention, API isolation, page rendering, health/readiness endpoints, security headers, financial health scoring, duplicate detection, account export, notification bulk actions, digests, anomaly detection, recurring pause/resume/skip, budget copy, token management, opt-in digest emails, the health page, the four new pages, digest period toggle, receipt page upload/delete, and API token page create/revoke.

## 11. Management commands

Seed synthetic demo records for a single existing account:

```bash
python manage.py seed_demo_data --user <username>
python manage.py seed_demo_data --user <username> --expenses path/to/expenses.csv --income path/to/income.csv
```

The command accepts only clearly synthetic CSV files and assigns every imported record to the specified user. Default files are the synthetic fixtures in `sample_data/`; do not use it with real transaction data.

Run recurring reminders and budget alert checks synchronously (useful without Celery):

```bash
python manage.py run_daily_jobs
```

Send opt-in email digests (only users with `FinancialProfile.email_reminders=True` and a non-empty email). Uses Django `send_mail` with `fail_silently=True`; `--dry-run` reports counts without sending:

```bash
python manage.py send_digests --period week
python manage.py send_digests --period month --dry-run
```

Export one account's own records as JSON. The API equivalent is `GET /api/account/export/`; neither output includes password hashes or tokens:

```bash
python manage.py export_account_data --user <username> --output export.json
python manage.py export_account_data --user <username> --output -
```

`--output -` is the default and prints JSON to stdout. These commands run unchanged in Windows PowerShell; store the exported file securely.

Remove old audit logs, old **read** notifications only, and old reports plus their files:

```bash
python manage.py cleanup_old_data --dry-run
python manage.py cleanup_old_data
python manage.py cleanup_old_data --audit-days 365 --notification-days 90 --report-days 365
```

The day options override the defaults shown. Unread notifications are kept, and the dry run reports what would be deleted without changing records. Receipt attachments are not removed by this command; receipts are managed through `/api/receipts/` or the `/receipts/` page. With Make available, `make cleanup-preview` runs the dry-run form and `make cleanup` performs the deletion; `make clean` remains the separate generated-artifact cleanup target. All commands work unchanged in Windows PowerShell.

## 12. Troubleshooting

| Symptom | Check |
| --- | --- |
| `python` or `py -3.12` not found | Install Python 3.12 and reopen the terminal |
| PowerShell activation denied | Run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`, then activate `.venv` again |
| `ModuleNotFoundError` after install | Confirm the virtual environment is active and rerun `python -m pip install -r requirements.txt` |
| PostgreSQL connection refused | Confirm `DB_ENGINE=postgresql`, `DB_HOST`, `DB_PORT`, role, database, and that PostgreSQL is running |
| `password authentication failed` | Verify `DB_PASSWORD` matches the PostgreSQL role; Compose uses it for `POSTGRES_PASSWORD` |
| Static files missing with `DEBUG=False` | Run `python manage.py collectstatic --noinput` locally, or rebuild the Docker image |
| CSRF 403 on forms | Confirm the browser uses a host listed in `ALLOWED_HOSTS` and the form includes `{% csrf_token %}` |
| API 401/403 | Obtain a token at `/api/auth/token/` and send `Authorization: Token <token>`; browser pages need login |
| `/api/docs/`, `/api/redoc/`, or `/api/schema/` unavailable | Confirm `drf_spectacular` is installed and in `INSTALLED_APPS`; these routes are public and need no token. Regenerate the committed schema with `make schema` if needed |
| `/api/v1/` returns 404 | Check the full path: `/api/v1/` mirrors `/api/` routes, for example `/api/v1/dashboard/` |
| `/health/ready/` returns 503 | The database check failed; confirm database settings and that the database is reachable. `/health/` only checks liveness |
| CSV preview or list filter returns 400 | Check required columns, valid dates, non-negative decimal filters (positive CSV amounts), integer expense category IDs, known payment methods, and valid `is_recurring` values; previews do not write records |
| Receipt upload returns 400 | Use JPEG, PNG, or PDF up to 5 MB, an `expense` owned by the authenticated user if provided, and a file whose SHA-256 checksum has not already been uploaded for that user |
| API returns 429 | A DRF throttle limit was reached: 1000/day per user, or auth 20/min, insights 20/hour, import (including previews and receipts)/reports/export 30/hour where scoped |
| Password change rejected | `old_password` must match the current password and `new_password` must pass Django validators (minimum 10 characters); use `/accounts/password/` in the browser or `POST /api/auth/password/` |
| `seed_demo_data` rejected a file | Only clearly synthetic CSV paths are accepted; use the fixtures in `sample_data/` and specify the target user with `--user` |
| `make` not recognized | On Windows, run the equivalent `python manage.py ...`, `docker compose ...`, or ruff commands in PowerShell, or install Make |
| Celery tasks never run | Confirm Redis is reachable at `CELERY_BROKER_URL`, and both worker and beat processes are running; `python manage.py run_daily_jobs` runs reminders and budget checks synchronously |
| Test checkout returns 503 | Set `PAYMENTS_ENABLED=True` and a valid `sk_test_...` key; live keys are rejected |
| Charts look unstyled or missing | The UI loads CDN assets; check network access or self-host the libraries |
| Port 8000 already in use | Stop the other service or map a different host port in Compose |

## 13. Import demo data

After login, import the synthetic fixtures from `sample_data/`:

```bash
# API examples using a DRF token
curl -H "Authorization: Token <token>" -F "file=@sample_data/sample_transactions.csv" http://127.0.0.1:8000/api/expenses/import/preview/
curl -H "Authorization: Token <token>" -F "file=@sample_data/sample_income.csv" http://127.0.0.1:8000/api/incomes/import/preview/
curl -H "Authorization: Token <token>" -F "file=@sample_data/sample_transactions.csv" http://127.0.0.1:8000/api/expenses/import/
curl -H "Authorization: Token <token>" -F "file=@sample_data/sample_income.csv" http://127.0.0.1:8000/api/incomes/import/
```

The preview endpoints validate the same `file`, return up to 50 normalized rows with `row_count`, `new_categories`, `truncated`, and, for expenses, category suggestions, and write no records. Invalid files return 400; both previews and imports use the import throttle scope (30/hour). The equivalents under `/api/v1/` work the same way.

For shell-based loading into one account, use `python manage.py seed_demo_data --user <username>` (or pass `--expenses`/`--income` paths). See section 11 for details.

These CSVs are synthetic demo records only and are not real financial data. See `sample_data/README.md`.
