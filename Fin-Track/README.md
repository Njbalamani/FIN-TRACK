# FinTrack Pro

Maintained by N J Bala Manikantan

**Documentation date:** 27/11/2026

FinTrack Pro is a self-hosted, user-scoped personal finance platform built with Django 6.1 and Django REST Framework. It combines account management, transaction tracking, budgeting, savings goals, recurring payments, explainable insights, report generation, receipt vaulting, notifications, audit trails, and a documented REST API in one secure workspace. The application is designed for personal tracking and estimation only; it does not connect to bank credentials, process real transactions, or provide guaranteed financial advice.

## Project Status

| Area | Status |
| --- | --- |
| Framework | Django 6.1 |
| API | Django REST Framework 3.18.3 |
| Automated tests | 59 tests passing |
| Coverage | 90.37% (`.coveragerc`) |
| Deployment | Docker Compose (web, PostgreSQL 16, Redis 7, Celery worker, Celery beat) |
| Background jobs | Celery/Redis with scheduled reminders and budget checks |
| API documentation | OpenAPI schema (`docs/openapi.yaml`) + Swagger UI + ReDoc |
| License | MIT |

## Feature Matrix

| Domain | Capabilities |
| --- | --- |
| Accounts & preferences | Custom user model, signup/login/logout, profile/settings, password change, currency/timezone/theme, monthly income target, insight/email reminder preferences, 10-character minimum password validation. |
| Dashboard | Monthly income, expenses, net balance, savings rate, budget utilization, category breakdown, six-month trends, upcoming recurring payments, and active savings goals. |
| Income & expenses | Per-user CRUD, validated filters, search/ordering, merchant/payment fields, strict CSV preview/import, case-insensitive category reuse, and atomic import behavior. |
| Budgets | Monthly budgets, category allocations, alert thresholds, utilization views, and copy-previous-month budget workflow. |
| Savings goals | Contributions, progress/remaining calculations, contribution history projections, goal completion notifications, and optional email reminders. |
| Recurring payments | Weekly/monthly/quarterly/yearly schedules, reminder windows, mark-paid, pause/resume/skip lifecycle, optional linked expense category, optional deduplicated expense recording. |
| Insights | User-scoped rule insights, TF-IDF/KNN category suggestions, linear-regression expense forecast, sync or queued generation, read/unread/bulk actions, and non-advice disclaimer. |
| Reports & exports | Monthly/annual/category-wise report records, authenticated PDF/XLSX/CSV downloads, account JSON export via API/command, and opt-in digest emails. |
| Receipts | User-scoped receipt attachments (JPEG/PNG/PDF up to 5 MB), SHA-256 dedupe per user, optional owned expense link, authenticated download/delete, and audited upload/delete actions. |
| Notifications & audit | Budget, recurring, and goal notifications; bulk read/unread/delete-read; audit log for key actions including imports, exports, deletes, receipts, and token actions. |
| Financial health | Transparent 0-100 score with weighted components, rating, advice, period, based-on-records count, and not-financial-advice notice; duplicate expense review for manual action only. |
| Digest & anomalies | 7/30-day periodic digest and spending anomaly detection based on the authenticated user's own records, with estimate disclaimers. |
| API tokens | Personal API token list/create/rotate/revoke, masked token listing, full key shown once on creation, and user-scoped revocation. |
| Health & observability | Public liveness/readiness endpoints, DB readiness check, security headers, request IDs, and structured request logging metadata. |
| API docs | Public OpenAPI YAML schema, Swagger UI, and ReDoc; `/api/` and `/api/v1/` route parity. |
| Premium UI | Server-rendered Django templates with Chart.js, GSAP, React-rendered insight cards, Three.js budget visual, responsive workspace pages, and no npm build step. |

## Tech Stack

| Layer | Technology | Notes |
| --- | --- | --- |
| Language / Runtime | Python 3.12 | Project tooling and CI target Python 3.12. |
| Web framework | Django 6.1 | Server-rendered pages, auth, ORM, admin, middleware. |
| API | Django REST Framework 3.18.3 | Token/session auth, permissions, throttling, pagination, viewsets. |
| API schema/docs | drf-spectacular 0.30.0 | OpenAPI schema generation, Swagger UI, ReDoc. |
| Databases | SQLite / PostgreSQL 16 | SQLite default locally; PostgreSQL in Docker Compose. |
| Cache/broker | Redis 7 | Celery broker and result backend. |
| Async jobs | Celery 5.7.0 | Worker + beat for reminders, budget checks, async insights. |
| Analytics | pandas 2.3.3, NumPy 2.5.1, scikit-learn 1.9.1 | CSV processing, insights, TF-IDF/KNN suggestions, forecasting. |
| Reports | ReportLab 4.5.1, openpyxl >=3.1.5, stdlib `csv` | PDF, XLSX, and CSV report generation. |
| Web server/static | Gunicorn 23.0.0, WhiteNoise 6.12.0 | Container serving and static file handling. |
| Payments | stripe >=11.0.0 | TEST-mode checkout only; no real transactions. |
| Config | python-dotenv 1.2.4 | `.env` loading. |
| Frontend | Django templates, Chart.js 4, GSAP 3, React 18 UMD, Three.js r128 | CDN-loaded UI libraries; graceful fallback where applicable. |

## Repository Structure

```text
Fin-Track/
├── .github/
│   └── workflows/
│       └── ci.yml
├── accounts/
│   ├── migrations/
│   ├── admin.py
│   ├── apps.py
│   ├── forms.py
│   ├── models.py
│   ├── signals.py
│   ├── urls.py
│   └── views.py
├── docs/
│   ├── architecture.md
│   ├── er-diagram.md
│   └── openapi.yaml
├── finance/
│   ├── management/
│   │   └── commands/
│   │       ├── cleanup_old_data.py
│   │       ├── export_account_data.py
│   │       ├── run_daily_jobs.py
│   │       ├── seed_demo_data.py
│   │       └── send_digests.py
│   ├── migrations/
│   ├── static/
│   ├── templates/
│   ├── tests/
│   ├── admin.py
│   ├── api.py
│   ├── apps.py
│   ├── context_processors.py
│   ├── csvio.py
│   ├── export_data.py
│   ├── exports.py
│   ├── insights.py
│   ├── middleware.py
│   ├── models.py
│   ├── receipts.py
│   ├── serializers.py
│   ├── services.py
│   ├── signals.py
│   ├── tasks.py
│   ├── urls.py
│   └── views.py
├── fintrack_pro/
│   ├── asgi.py
│   ├── celery.py
│   ├── settings.py
│   ├── urls.py
│   └── wsgi.py
├── sample_data/
├── .env.example
├── docker-compose.yml
├── Dockerfile
├── INSTALLATION.md
├── LICENSE
├── Makefile
├── manage.py
├── README.md
└── requirements.txt
```

## Architecture

### High-Level System Flow

```mermaid
flowchart LR
    subgraph Clients["Client Boundary"]
        Browser["Browser\nDjango templates + Chart.js/GSAP/React/Three.js"]
        APIClient["API Client\nSession or Token auth"]
    end

    subgraph App["Django Application"]
        Middleware["AuditContextMiddleware\nsecurity headers, request ID, logging"]
        Pages["Authenticated Page Views"]
        API["DRF API /api/ and /api/v1/"]
        Health["Public Health + Docs\n/health, /health/ready, schema/docs/redoc"]
        Services["Domain Services\nservices.py, csvio.py, insights.py,\nexports.py, export_data.py, receipts.py"]
        ORM["Django ORM\nuser-filtered querysets"]
    end

    subgraph Workers["Async Boundary"]
        Celery["Celery Worker + Beat"]
    end

    subgraph Data["Data & Files"]
        DB[("SQLite local / PostgreSQL 16")]
        Redis[("Redis 7 broker/results")]
        Media[("MEDIA_ROOT\nreports + receipts")]
    end

    subgraph External["External"]
        Stripe["Stripe TEST mode only"]
        CDN["Public UI CDNs"]
    end

    Browser --> Middleware
    APIClient --> Middleware
    Middleware --> Pages
    Middleware --> API
    Middleware --> Health
    Pages --> Services
    API --> Services
    Health -->|"readiness DB check"| DB
    Services --> ORM
    ORM --> DB
    Services --> Media
    API -->|"async insights"| Celery
    Celery --> Redis
    Celery --> Services
    API -->|"test checkout"| Stripe
    CDN -.-> Browser
```

### Authenticated Request Sequence

```mermaid
sequenceDiagram
    autonumber
    participant U as Authenticated User
    participant M as AuditContextMiddleware
    participant V as Django/DRF View
    participant P as Permission & Throttle Checks
    participant S as Service/Serializer Layer
    participant D as Database / Media

    U->>M: HTTP request (session or Authorization: Token)
    M->>M: Assign/propagate X-Request-ID
    M->>V: Forward request
    V->>P: Authenticate, authorize, validate, throttle
    P-->>U: 401/403/400/429 on failure
    P->>S: Execute user-scoped operation
    S->>D: Query/mutate only request.user records
    D-->>S: Result / file / generated artifact
    S-->>V: Response payload or file response
    V-->>M: HTTP response
    M->>M: Add security headers + request log metadata
    M-->>U: Response with X-Request-ID
```

### Deployment Flow

```mermaid
flowchart TD
    Dev["Developer / Operator"] --> Env["Create .env from .env.example"]
    Env --> Choice{"Run mode"}
    Choice -->|"Local"| Local["Python 3.12 venv + SQLite\nmigrate + createsuperuser + runserver"]
    Choice -->|"Docker Compose"| Compose["docker compose build/up"]
    Compose --> DB["PostgreSQL 16 service"]
    Compose --> Redis["Redis 7 service"]
    Compose --> Web["Gunicorn web service"]
    Compose --> Worker["Celery worker"]
    Compose --> Beat["Celery beat"]
    Web --> DB
    Web --> Redis
    Worker --> DB
    Worker --> Redis
    Beat --> Redis
    Web --> Media["Persistent media/reports/receipts volume or mounted storage"]
    Local --> Checks["manage.py check / test / collectstatic"]
    Web --> Checks
```

## Workflow Tables

### Local Development

| Step | Action | Command / Notes |
| --- | --- | --- |
| 1 | Enter project | `cd Fin-Track` |
| 2 | Create virtual environment | Windows: `py -3.12 -m venv .venv`; Linux/macOS: `python3.12 -m venv .venv` |
| 3 | Activate and install | Install `requirements.txt` in the active venv |
| 4 | Configure environment | Copy `.env.example` to `.env`; keep `DB_ENGINE=sqlite` for simplest local run |
| 5 | Initialize DB | `python manage.py migrate` and `python manage.py createsuperuser` |
| 6 | Run app | `python manage.py runserver` then open `http://127.0.0.1:8000/` |

### Data Import & Insight Generation

| Workflow | Entry Point | Behavior |
| --- | --- | --- |
| CSV preview | `POST /api/incomes/import/preview/`, `POST /api/expenses/import/preview/` | Validates multipart `file`, returns normalized preview (up to 50 rows), no DB writes. |
| CSV import | `POST /api/incomes/import/`, `POST /api/expenses/import/` | Strict validation, atomic import, per-user category reuse/creation where applicable. |
| Demo data | `python manage.py seed_demo_data --user <username>` | Imports synthetic sample CSV fixtures for one existing user; optional `--expenses`/`--income`. |
| Insight generation | `POST /api/insights/generate/` or `?async=true` | Synchronous generation or queued Celery task; replaces stale user insights and includes disclaimer. |

### Recurring / Goal / Budget Notification Lifecycle

| Area | Trigger | Outcome |
| --- | --- | --- |
| Recurring reminders | Daily beat schedule or `run_daily_jobs` | Creates due-soon/overdue notifications; optional email when enabled. |
| Recurring mark-paid | `POST /api/recurring/{id}/mark-paid/` | Advances next due date; optional deduplicated expense record when `record_expense=true`. |
| Recurring pause/resume/skip | Lifecycle endpoints | Pause/resume toggles active state; skip advances due date without expense or `last_paid_date` change. |
| Budget alerts | 6-hour beat schedule or `run_daily_jobs` | Checks budget utilization and creates alerts/notifications as configured. |
| Goal completion | Contribution reaches target | Marks goal completed and creates notification; optional email reminder path. |

### API Documentation / Schema Generation

| Artifact | Command / Route | Notes |
| --- | --- | --- |
| Committed schema | `docs/openapi.yaml` | Generated OpenAPI document committed in repo. |
| Regenerate schema | `make schema` or `python manage.py spectacular --file docs/openapi.yaml --validate` | Validates and updates schema file. |
| Live schema | `GET /api/schema/` | Public YAML schema endpoint. |
| Interactive docs | `GET /api/docs/`, `GET /api/redoc/` | Public Swagger UI and ReDoc; describe API structure only. |

### Testing / Quality Gates

| Gate | Command | Expected/Notes |
| --- | --- | --- |
| Django checks | `python manage.py check` | System checks pass. |
| Migrations check | `python manage.py makemigrations --check --dry-run` | No missing migrations. |
| Tests | `python manage.py test finance` | 59 tests pass. |
| Coverage | `.coveragerc` with coverage tooling | 90.37% total coverage (verified). |
| Lint/format | `make lint`, `make format` | Ruff checks/formatting for project Python packages. |
| CI | `.github/workflows/ci.yml` | Python 3.12, PostgreSQL 16, Redis 7; migrations, ruff, schema validation, coverage tests. |

### Production / Container Deployment

| Step | Command / Action | Notes |
| --- | --- | --- |
| Prepare env | Copy `.env.example` to `.env`; set strong `SECRET_KEY`, `DB_PASSWORD`, `DEBUG=False`, `ALLOWED_HOSTS` | Never commit secrets. |
| Start infra | `docker compose up -d db redis` | PostgreSQL 16 and Redis 7. |
| Initialize app | `docker compose run --rm web python manage.py migrate` | Apply migrations. |
| Create admin | `docker compose run --rm web python manage.py createsuperuser` | Initial admin user. |
| Start services | `docker compose up -d web celery_worker celery_beat` | Gunicorn web + Celery worker/beat. |
| Verify | `docker compose ps`, logs, `/health/`, `/health/ready/` | Readiness returns 503 if DB unavailable. |

## Installation

Run commands from the repository root after cloning/entering the project:

```bash
cd Fin-Track
```

### Windows PowerShell

```powershell
cd Fin-Track
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

If activation is blocked:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### Linux / macOS

```bash
cd Fin-Track
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

### Docker Compose

```bash
cd Fin-Track
cp .env.example .env
# Windows PowerShell alternative: Copy-Item .env.example .env
# Set SECRET_KEY and DB_PASSWORD in .env before real use.
docker compose build
docker compose up -d db redis
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py createsuperuser
docker compose up -d web celery_worker celery_beat
```

Open `http://127.0.0.1:8000/` for the app. Public docs: `/api/docs/`, `/api/redoc/`, `/api/schema/`. Health: `/health/`, `/health/ready/`.

## Configuration

| Variable | Purpose | Default / Example | Notes |
| --- | --- | --- | --- |
| `SECRET_KEY` | Django signing secret | `replace-with-a-long-random-secret-key` | Required; set a strong unique value outside local dev. |
| `DEBUG` | Debug mode | `True` | Use `False` in deployment. |
| `ALLOWED_HOSTS` | Allowed hostnames | `localhost,127.0.0.1` | Comma-separated. |
| `SECURE_SSL_REDIRECT` | Force HTTPS redirects outside DEBUG | `True` | Automatically disabled under `manage.py test`; set `False` only for controlled HTTP environments. |
| `DB_ENGINE` | Database backend selector | `sqlite` | `sqlite` locally; `postgresql`/`postgres` for PostgreSQL. |
| `SQLITE_NAME` | SQLite filename | `fintrack_pro.sqlite3` | Relative to project base dir when SQLite is used. |
| `DB_NAME` | PostgreSQL database name | `fintrack_pro` | Used when `DB_ENGINE=postgresql`; Compose maps to `POSTGRES_DB`. |
| `DB_USER` | PostgreSQL user | `fintrack` | Compose maps to `POSTGRES_USER`. |
| `DB_PASSWORD` | PostgreSQL password | `change-me` | Set a strong value; Compose maps to `POSTGRES_PASSWORD`. |
| `DB_HOST` | PostgreSQL host | `127.0.0.1` | `db` in Docker Compose. |
| `DB_PORT` | PostgreSQL port | `5432` | Standard PostgreSQL port. |
| `DB_SSLMODE` | PostgreSQL SSL mode | `prefer` | Use `require` for remote managed PostgreSQL. |
| `CELERY_BROKER_URL` | Celery broker | `redis://127.0.0.1:6379/0` | Redis service URL in Compose. |
| `CELERY_RESULT_BACKEND` | Celery result backend | `redis://127.0.0.1:6379/1` | Redis service URL in Compose. |
| `STRIPE_SECRET_KEY` | Stripe key | `sk_test_replace_me` | TEST mode only; must be `sk_test_...` when payments enabled. |
| `STRIPE_WEBHOOK_SECRET` | Stripe webhook secret | `whsec_replace_me` | Configuration only; no webhook endpoint mounted. |
| `PAYMENTS_ENABLED` | Enable test checkout endpoint | `False` | Keep false unless intentionally testing Stripe test checkout. |
| `DEFAULT_CURRENCY` | Default display currency | `USD` | User/profile display default. |
| `EMAIL_BACKEND` | Django email backend | `django.core.mail.backends.console.EmailBackend` | Configure real backend for deployed email reminders/digests. |

## API Surface

All authenticated data routes are available under `/api/` and mirrored under `/api/v1/`. Public health and docs endpoints expose service/schema information only.

| Group | Key Endpoints | Auth | Notes |
| --- | --- | --- | --- |
| Auth / password / tokens | `POST /api/auth/token/`, `POST /api/auth/password/`, `GET,POST /api/auth/tokens/`, `DELETE /api/auth/tokens/revoke/` | Token create public by credential; others authenticated | Password change validates Django rules and preserves active session; token list is masked, create returns full key once. |
| Profile / account | `GET,PATCH,PUT /api/profile/`, `GET /api/account/export/` | Authenticated | Export returns user-owned JSON; excludes password hashes/tokens. |
| Dashboard / core records | `/api/dashboard/`, `/api/incomes/`, `/api/expenses/`, `/api/categories/`, `/api/budgets/`, `/api/budget-categories/`, `/api/goals/`, `/api/contributions/`, `/api/recurring/` | Authenticated | User-scoped CRUD/list endpoints with validated filters and ownership checks. |
| Imports / categorization | `/api/incomes/import/preview/`, `/api/incomes/import/`, `/api/expenses/import/preview/`, `/api/expenses/import/`, `/api/categorize/suggest/` | Authenticated | CSV previews write nothing; imports are strict/atomic; import throttle scope applies. |
| Insights / reports / exports | `/api/insights/*`, `/api/reports/`, `/api/reports/create/`, `/api/reports/{id}/download/` | Authenticated | Insights include non-advice disclaimer; reports/downloads are owner-only. |
| Digest / anomalies / health / duplicates | `/api/financial-health/`, `/api/digest/?period=week\|month`, `/api/spending-anomalies/`, `/api/expenses/duplicates/` | Authenticated | Read-only estimates/summaries; duplicates are manual review only. |
| Receipts | `GET,POST /api/receipts/`, `GET,DELETE /api/receipts/{id}/` | Authenticated | JPEG/PNG/PDF up to 5 MB, SHA-256 dedupe per user, owned expense link, 404 on cross-user access. |
| Notifications / audit | `/api/notifications/`, `/api/notifications/read-all/`, `/api/notifications/unread-all/`, `/api/notifications/delete-read/`, `/api/audit-logs/` | Authenticated | Bulk actions affect only current user's records; audit trail is read-only. |
| System health | `/health/`, `/health/ready/` and `/api/health/`, `/api/health/ready/`, `/api/v1/health/`, `/api/v1/health/ready/` | Public | Readiness performs DB check and returns 503 on DB unavailability. |
| API docs/schema | `/api/schema/`, `/api/docs/`, `/api/redoc/` | Public | Schema/docs describe API structure only, not user data. |

## Management Commands

| Command | Purpose | Key Options |
| --- | --- | --- |
| `python manage.py seed_demo_data --user <username>` | Import synthetic demo CSV records for one existing user. | `--expenses <path>`, `--income <path>`; defaults to `sample_data/` fixtures. |
| `python manage.py run_daily_jobs` | Run recurring reminders and budget alert checks synchronously. | Useful when Celery worker/beat are not running. |
| `python manage.py send_digests` | Send opt-in periodic digest emails. | `--period week|month`, `--dry-run`; only users with `email_reminders` and non-empty email. |
| `python manage.py export_account_data --user <username>` | Export one user's own records as JSON. | `--output <file.json>` or `--output -` for stdout. |
| `python manage.py cleanup_old_data` | Remove old audit logs, old read notifications, and old reports/files. | `--audit-days`, `--notification-days`, `--report-days`, `--dry-run`; unread notifications kept; receipts not auto-deleted. |

## Verification & Testing

Run from `Fin-Track` root:

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test finance
```

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test finance
```

Additional quality commands:

```bash
python manage.py collectstatic --noinput
make lint
make schema
```

Exact verified result:

```text
59 tests / 90.37% coverage
```

## Security & Compliance

- **Per-user scoping**: Querysets, mutations, downloads, exports, receipts, tokens, notifications, and audit views are scoped to the authenticated user; cross-user receipt access returns 404.
- **No bank credentials**: The application does not collect, store, or integrate with bank login credentials.
- **No real transactions**: Stripe integration is TEST mode only and guarded by `PAYMENTS_ENABLED` and `sk_test_...` key checks.
- **Receipt validation**: Uploads accept JPEG/PNG/PDF only, max 5 MB, SHA-256 dedupe per user, sanitized filenames, owned-expense checks, and audited upload/delete actions.
- **Generated report access**: Reports are stored under media and downloaded through authenticated owner-only endpoints.
- **Estimates disclaimer**: Insights, forecasts, projections, suggestions, digest/anomaly summaries, and financial health scores are estimates based on user-entered records and are not financial advice.
- **Operational controls**: CSRF protection for session-auth pages, DRF throttling, security headers, request IDs, and metadata-only request logging.

## Documentation

- [INSTALLATION.md](INSTALLATION.md) - Detailed local, PostgreSQL/Redis/Celery, Docker, troubleshooting, and operational setup.
- [docs/architecture.md](docs/architecture.md) - Architecture flow, request lifecycle, and security boundaries.
- [docs/er-diagram.md](docs/er-diagram.md) - Entity relationship diagram.
- [docs/openapi.yaml](docs/openapi.yaml) - Generated OpenAPI schema.

## License

MIT License. Copyright (c) 2026 N J Bala Manikantan. See [LICENSE](LICENSE).
