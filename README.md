# FIN-TRACK

**FinTrack Pro** is a self-hosted personal finance platform built with Django and Django REST Framework. It gives each user a private workspace for income and expenses, budgets, savings goals, recurring payments, explainable insights, reports, and receipt storage. Maintained by **N J Bala Manikantan**.

Repository: [Njbalamani/FIN-TRACK](https://github.com/Njbalamani/FIN-TRACK)

**Documentation date:** 27/11/2026

## Repository structure

```text
FIN-TRACK/
├── README.md                          # Repository overview (this file)
├── LICENSE                            # MIT License
└── Fin-Track/                         # Django application source
    ├── manage.py
    ├── requirements.txt
    ├── fintrack_pro/                  # Django project: settings, URLs, ASGI/WSGI, Celery app
    ├── accounts/                      # Custom User, profile, authentication and password flows
    ├── finance/                       # Core app: models, DRF API, views, services, tasks
    │   ├── api.py / views.py / models.py / services.py
    │   ├── templates/                 # Server-rendered Django pages
    │   ├── static/finance/            # CSS and vanilla JavaScript assets
    │   ├── tests/                     # API, security, calculation and workflow tests
    │   └── management/commands/       # Demo data, daily jobs, export, retention
    ├── docs/                          # Architecture, ER diagram, OpenAPI schema
    │   ├── architecture.md
    │   ├── er-diagram.md
    │   └── openapi.yaml
    ├── sample_data/                   # Synthetic CSV import fixtures
    ├── .github/workflows/ci.yml       # Lint, checks, migrations, schema, coverage
    ├── docker-compose.yml             # Web, PostgreSQL, Redis, Celery worker and beat
    ├── Dockerfile                     # Gunicorn image with a non-root user
    ├── Makefile                       # Common developer commands
    ├── INSTALLATION.md
    ├── README.md
    ├── .env.example
    ├── .coveragerc
    └── .pre-commit-config.yaml
```

## Features at a glance

- **Private workspace:** user-scoped income, expenses, categories, budgets, goals, recurring payments and notifications.
- **Insights:** rule-based analysis, TF-IDF/KNN category suggestions, expense forecasting, financial health score and duplicate review.
- **Reporting:** monthly, annual and category-wise PDF, XLSX or CSV reports with authenticated downloads.
- **Receipts:** user-scoped JPEG/PNG/PDF attachments up to 5 MB with SHA-256 deduplication.
- **API:** REST endpoints under `/api/` and `/api/v1/`, OpenAPI schema, Swagger UI and ReDoc via `drf-spectacular`.
- **Operations:** SQLite for local development; PostgreSQL, Redis and Celery for the Compose stack; liveness/readiness endpoints and structured request logs.
- **UI:** server-rendered Django templates with Chart.js, GSAP, React UMD insight cards and a Three.js budget visual.

## Tech stack

| Layer | Technology |
| --- | --- |
| Backend | Python 3.12, Django 6.1, Django REST Framework 3.18.3 |
| API documentation | drf-spectacular, OpenAPI YAML, Swagger UI, ReDoc |
| Data | SQLite (local default), PostgreSQL 16 (Compose/CI), Redis 7 |
| Background work | Celery worker and beat |
| Analytics | pandas, NumPy, scikit-learn |
| Reporting | ReportLab (PDF), openpyxl (XLSX), standard-library CSV |
| Web serving | Gunicorn, WhiteNoise |
| Payments | Stripe Python SDK, TEST-mode checkout only |
| UI assets | Django templates, Chart.js, GSAP, React UMD, Three.js |

## Data flow

```mermaid
flowchart LR
    Browser["Browser<br/>Django templates + UI assets"] --> Views["Django views<br/>authenticated pages"]
    Views --> APIs["DRF APIs<br/>/api/ and /api/v1/"]
    APIs --> Services["Finance services<br/>serializers, imports, insights, exports"]
    Services --> Models["Django models / ORM<br/>user-filtered querysets"]
    Models --> DB[("PostgreSQL 16 / SQLite")]
    APIs --> Redis[("Redis broker + results")]
    Redis --> Celery["Celery worker + beat"]
    Celery --> Services
    Services --> Files[("Report and receipt storage<br/>MEDIA_ROOT/reports + receipts")]
    APIs --> Files
```

## Installation

Copy `.env.example` to `.env` before the first run. The simplest local setup keeps `DB_ENGINE=sqlite`; the Docker Compose stack uses PostgreSQL and Redis.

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

If virtual environment activation is blocked, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` and activate again.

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

The local development server is available at `http://127.0.0.1:8000/`. See the [installation guide](Fin-Track/INSTALLATION.md) for full configuration details.

### Docker Compose

```bash
cd Fin-Track
cp .env.example .env
# Windows PowerShell: Copy-Item .env.example .env
# Set a unique SECRET_KEY and DB_PASSWORD before real use.
docker compose build
docker compose up -d db redis
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py createsuperuser
docker compose up -d web celery_worker celery_beat
```

Compose runs the web service with `DEBUG=false`, PostgreSQL 16, Redis 7, and Celery worker/beat services.

## Local development workflow

| Step | Command / action | Outcome |
| --- | --- | --- |
| 1 | `cd Fin-Track` | Enter the Django project directory. |
| 2 | Create `.venv` and install `requirements.txt` | Isolated Python 3.12 environment. |
| 3 | Copy `.env.example` to `.env` | Local configuration; keep `DB_ENGINE=sqlite` for the simplest run. |
| 4 | `python manage.py migrate` | Apply database migrations. |
| 5 | `python manage.py createsuperuser` | Create an administrator for `/admin/`. |
| 6 | `python manage.py runserver` | Serve the app on the local development host. |
| 7 | `python manage.py check` and `python manage.py test finance` | Run framework checks and the test suite. |
| 8 | `python manage.py spectacular --file docs/openapi.yaml --validate` | Regenerate and validate the committed API schema. |
| 9 | Optional: `pre-commit install`, `ruff check`, `ruff format` | Apply repository lint and formatting conventions. |

## Deployment / release workflow

| Step | Action | Notes |
| --- | --- | --- |
| 1 | Push to `main` or open a pull request | CI runs on Python 3.12 with PostgreSQL 16 and Redis 7. |
| 2 | CI lint and framework checks | `ruff`, `manage.py check`, migration-drift check. |
| 3 | CI schema and test validation | OpenAPI schema validation plus coverage tests. |
| 4 | Prepare deployment `.env` | Unique `SECRET_KEY`, `DEBUG=False`, correct `ALLOWED_HOSTS`; `DB_SSLMODE=require` for remote PostgreSQL. |
| 5 | Terminate HTTPS and protect media | Use a reverse proxy; serve reports/receipts through authenticated endpoints, not a public media path. |
| 6 | `docker compose build` | Build the Gunicorn image with a non-root user. |
| 7 | `docker compose up -d db redis`, then `docker compose run --rm web python manage.py migrate` | Initialize PostgreSQL and Redis before starting the app. |
| 8 | `docker compose up -d web celery_worker celery_beat` | Start the web service and background workers. |
| 9 | Verify `/health/` and `/health/ready/` | Confirm liveness and database readiness. |
| 10 | Tag the release and publish notes | Use the repository URL above; no live hosting URL is configured in the project. |

## Documentation index

- [Project overview](Fin-Track/README.md)
- [Installation guide](Fin-Track/INSTALLATION.md)
- [Architecture](Fin-Track/docs/architecture.md)
- [Entity relationship diagram](Fin-Track/docs/er-diagram.md)
- [OpenAPI schema](Fin-Track/docs/openapi.yaml)

**Verification:** 59 tests passing, 90.37% coverage.

## Security notes

- All data endpoints are filtered by the authenticated user; ownership checks protect budgets, categories, goals, reports and receipts. Cross-user receipt access returns `404`.
- Stripe support is **TEST-only**: `PAYMENTS_ENABLED=True` and an `sk_test_...` key are required, live keys are rejected, and no webhook or real money movement is implemented.
- The platform stores no bank credentials and has no bank-login flow.
- Keep `.env`, SQLite databases, logs, media, exported JSON and virtual environments out of source control.
- Use `DEBUG=False`, correct `ALLOWED_HOSTS`, HTTPS termination and a unique `SECRET_KEY` for any exposed deployment.
- Insights, forecasts, health scores and duplicate candidates are estimates from user-entered records and are not financial advice.

## License

MIT License. Copyright (c) 2026 **N J Bala Manikantan**. See [LICENSE](LICENSE).
