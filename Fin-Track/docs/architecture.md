# Architecture

## System flow

```mermaid
flowchart LR
  subgraph Client["Client boundary (untrusted input)"]
    Browser["Browser<br/>Django templates + Chart.js / GSAP / React / Three.js"]
    APIClient["API client<br/>Token or session"]
  end

  subgraph App["Django application boundary (trusted)"]
    Django["Django page views<br/>LoginRequiredMixin"]
    Middleware["AuditContextMiddleware<br/>security headers, X-Request-ID, request logs"]
    DRF["DRF /api/ and /api/v1/<br/>serializers, permissions, pagination, throttling"]
    Health["Public health views<br/>/health/, /health/ready/, plus /api/ and /api/v1/ aliases"]
    Services["Services<br/>services.py, csvio.py (import + preview helpers), insights.py, exports.py, export_data.py, receipts.py<br/>+ periodic_digest, spending_anomalies, skip_recurring, copy_budget_from_previous_month"]
    ORM["Django ORM<br/>user-filtered querysets"]
    Audit["AuditLog and notifications"]
    CLI["Management commands<br/>seed_demo_data, run_daily_jobs, export_account_data, cleanup_old_data"]
  end

  subgraph Workers["Worker boundary (trusted)"]
    Celery["Celery worker + beat<br/>finance.tasks"]
  end

  subgraph DocsBound["Documentation boundary (public)"]
    Schema[("docs/openapi.yaml<br/>generated schema")]
    Docs["/api/schema/, /api/docs/, /api/redoc/<br/>YAML, Swagger UI, ReDoc"]
  end

  subgraph Tooling["Developer/CI boundary"]
    Make["Makefile<br/>check, test, lint, format, schema, collectstatic, cleanup-preview, cleanup"]
    Hooks["pre-commit + .coveragerc"]
    CI["GitHub Actions<br/>Python 3.12, PostgreSQL 16, Redis 7<br/>ruff, migrations, schema validation, coverage tests"]
  end

  subgraph Data["Data boundary"]
    DB[("PostgreSQL 16 via Docker<br/>SQLite local default")]
    Redis[("Redis 7<br/>broker + results")]
    Files[("MEDIA_ROOT/reports + receipts<br/>PDF / XLSX / CSV / JPEG / PNG")]
  end

  subgraph External["External boundaries"]
    Stripe["Stripe TEST-mode checkout"]
    CDN["Public CDNs for UI libraries"]
  end

  Browser --> Middleware
  APIClient --> Middleware
  Middleware --> Django
  Middleware --> DRF
  Middleware --> Health
  Health -->|"readiness SELECT 1"| DB
  Django --> Services
  DRF --> Services
  Services --> ORM
  ORM --> DB
   Services --> Files
   Services --> Audit
    DRF -->|"receipt upload/download/delete"| Files
    Django -->|"receipt page upload/delete via receipts.py"| Services
    DRF --> Audit
  DRF -->|"AutoSchema"| Schema
  Schema -.->|"describes"| Docs
  Docs -.->|"read-only documentation"| APIClient
  Make -->|"make schema"| Schema
  Make -->|"check, test, lint"| Django
  Hooks --> Make
  CI --> Make
  CLI --> Services
  DRF -->|"POST /api/insights/generate/?async=true"| Celery
  Celery --> Redis
  Celery --> Services
  Celery --> ORM
  DRF -->|"POST /api/payments/test-checkout/"| Stripe
  CDN -.-> Browser
```

## Request flow

1. **Page request:** the browser requests a server-rendered page such as `/`, `/expenses/`, `/digest/`, `/spending-anomalies/`, `/receipts/`, or `/api-tokens/`. `LoginRequiredMixin` redirects unauthenticated users to `/accounts/login/`. The view calls `finance.services.dashboard_summary` or renders a page whose JavaScript reads `/api/` endpoints. `/accounts/password/` handles browser password changes.
2. **API request:** clients obtain a token from `POST /api/auth/token/` and send `Authorization: Token <token>`; browser requests use session authentication and CSRF protection. The same routes are exposed under `/api/` and `/api/v1/`. DRF applies `IsAuthenticated` to data endpoints, 50-item pagination on paginated lists (the receipt list returns owned receipts directly), search/ordering defaults, a global `1000/day` user throttle, and scoped limits: auth 20/min, import 30/hour (imports, previews, and receipts), insights 20/hour, reports 30/hour, and export 30/hour. Income and expense list filters are validated OpenAPI parameters: `date_from`, `date_to`, `min_amount`, and `max_amount` on both; `category` (category ID) and `payment_method` on expenses; `category`, `source`, and `is_recurring` on incomes. Invalid dates, negative or non-decimal amounts, reversed ranges, bad category IDs, unknown payment methods, and invalid recurring values return 400. Public health and documentation endpoints are outside the authenticated data path.
3. **API documentation:** `drf-spectacular` builds the OpenAPI schema from DRF views and serializers. `/api/schema/` serves YAML, `/api/docs/` serves Swagger UI, and `/api/redoc/` serves ReDoc; all three are public and expose API structure only. `make schema` regenerates the committed `docs/openapi.yaml`.
4. **User scoping:** every resource queryset is filtered by `request.user`. Hidden serializer `user` fields use `CurrentUserDefault`, and budget/category/goal/report actions re-check ownership before mutating or serving data. Expense category names are unique per user case-insensitively, so imports reuse categories instead of creating case variants.
5. **CSV import and preview:** the multipart `file` is parsed by pandas, headers are normalized, dates/amounts are validated, and import rows are created atomically. Expense categories are created for the requesting user when absent. One category suggester is trained and cached per import rather than per row; failures reject the entire file. `POST /api/expenses/import/preview/` and `POST /api/incomes/import/preview/` use the same validation and normalization through `csvio.py`, returning up to 50 normalized rows with `row_count`, `new_categories`, a `truncated` flag, and, for expenses, category suggestions. Previews write no records or categories and return 400 for invalid files.
6. **Insights:** `POST /api/insights/generate/` computes rules, TF-IDF/KNN category suggestions, and a linear-regression forecast synchronously, reusing a cached suggester for the run. With `?async=true`, a Celery task is queued through Redis and returns HTTP 202. Generated insights replace the user's previous insights and always carry the non-advice disclaimer. Owners can mark one insight unread or all insights read/unread, and delete only their read insights.
7. **Scheduled work:** Celery beat enqueues recurring-payment reminders daily and budget alert checks every six hours. The worker writes owned notifications and, when enabled, sends email through the configured Django backend (console by default). `python manage.py run_daily_jobs` runs both checks synchronously without Celery; `seed_demo_data` loads synthetic CSV fixtures for a single named user.
8. **Password change:** `POST /api/auth/password/` requires `old_password` and `new_password`, validates the new value with Django password validators, and calls `update_session_auth_hash` so the current session remains authenticated.
9. **Recurring and savings actions:** `POST /api/recurring/{id}/mark-paid/` advances the next due date and, with `record_expense: true`, creates a deduplicated expense for that payment, date, and amount. A contribution that reaches a savings goal's target marks the goal completed and creates a `goal` notification, plus email when reminders are enabled.
10. **Reports:** generation reads only the user's income and expense records for the selected period and optional category, writes a PDF/XLSX/CSV under `MEDIA_ROOT/reports/user_<id>/`, stores a `Report` row, and serves it only through the authenticated download action.
11. **Payments:** test checkout validates `PAYMENTS_ENABLED` and an `sk_test_...` key before calling Stripe. It creates a test session for a fixed test product and returns the URL; no webhook endpoint is mounted and no real transaction is possible through this path.
12. **Platform health:** `GET /health/` is a public liveness check. `GET /health/ready/` is a public readiness check that runs `SELECT 1` against the configured database and returns HTTP 503 with `database: unavailable` when the check fails. The same views are exposed at `/api/health/`, `/api/health/ready/`, `/api/v1/health/`, and `/api/v1/health/ready/` and appear in the OpenAPI schema; they bypass DRF throttling.
13. **Middleware and observability:** `AuditContextMiddleware` adds `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=()`, and `X-Request-ID` (incoming value or generated hex) to responses. It logs `method`, `path`, `status`, `duration_ms`, `request_id`, and `user_id` for completed requests, including anonymous requests.
14. **Financial health and duplicate review:** `GET /api/financial-health/` returns a transparent 0-100 score derived from the authenticated user's current-month income/expenses, budget, active goals, next-30-day recurring commitments, and recorded balance. The response includes weighted component scores/notes, rating, advice, period, `based_on_records`, and a not-financial-advice notice. The authenticated `/financial-health/` page (sidebar **Health**) renders the same score and possible duplicates. `GET /api/expenses/duplicates/` scans only the user's expenses from the last 90 days, grouping case-insensitive merchant, category, and identical amount within 3 days; it returns record IDs, dates, count, and `potential_savings` for manual review and does not delete anything.
15. **Account export:** `GET /api/account/export/` and `python manage.py export_account_data --user <username> [--output file.json]` use `finance.export_data.build_account_export` to serialize the selected user's own profile and finance records as JSON. Password hashes and tokens are excluded; the API path writes an `export` audit entry.
16. **Notification bulk actions:** `POST /api/notifications/read-all/` and `POST /api/notifications/unread-all/` flip `is_read` only on the authenticated user's notifications, while `DELETE /api/notifications/delete-read/` deletes only that user's read notifications.
17. **Insight actions:** `POST /api/insights/{id}/unread/` clears `is_read` for one owned insight; `POST /api/insights/read-all/` and `POST /api/insights/unread-all/` flip `is_read` only on the authenticated user's insights; `DELETE /api/insights/delete-read/` deletes only that user's read insights.
18. **Data retention:** `python manage.py cleanup_old_data [--audit-days 365] [--notification-days 90] [--report-days 365] [--dry-run]` deletes old `AuditLog` rows, old `Notification` rows with `is_read=True` only, and old `Report` rows plus their files. Unread notifications are kept. Receipt attachments are not cleaned up by this command; they are managed through `/api/receipts/` or the `/receipts/` page. `make cleanup-preview` runs the dry-run form and `make cleanup` performs the deletion.
19. **Digest, anomalies, recurring lifecycle, budget copy, and tokens:** `GET /api/digest/?period=week|month` and `GET /api/spending-anomalies/` are read-only analytics over the authenticated user's existing records; they return estimate-based summaries with the not-guaranteed-financial-advice disclaimer. Recurring pause/resume/skip are user-scoped lifecycle actions; skip advances `next_due_date` without creating an expense or changing `last_paid_date`. `POST /api/budgets/copy-previous/` clones the previous month's budget and category allocations into a target month transactionally and rejects missing source or existing target with 400. Personal API token endpoints are user-scoped and audited; token list responses expose only masked keys, while create returns the full key once. `send_digests` sends opt-in emails only to users with `FinancialProfile.email_reminders=True` and a non-empty email, uses Django `send_mail` with `fail_silently=True`, and supports `--dry-run`. Those additions reused existing models and required no model migrations; receipt attachments later added the first file-attachment model and migration `0004_receiptattachment.py`.
20. **Receipt attachments:** `ReceiptAttachment` reuses the user-scoping pattern: `GET/POST /api/receipts/` lists only the authenticated user's metadata (with an absolute `download_url`) or accepts a multipart `file` plus optional owned `expense`; `GET/DELETE /api/receipts/{id}/` downloads the file as an attachment with the stored content type and sanitized filename, or deletes only that user's receipt and file. JPEG, PNG, and PDF uploads up to 5 MB are allowed, SHA-256 checksums are deduplicated per user, and invalid type, oversized file, duplicate checksum, or foreign expense returns 400 while cross-user access returns 404. File bytes are stored under `MEDIA_ROOT/receipts/<user_id>/<uuid>.<ext>` separately from DB metadata, using a generated UUID with an extension derived from the validated content type and a sanitized `original_name` basename; uploads and deletes are audited and all four actions use the `import` throttle scope. The API and the `/receipts/` page share `finance/receipts.py` (`ReceiptUploadError`, `save_receipt`, `delete_receipt`), so validation, SHA-256 deduplication, sanitized filenames, and file cleanup stay consistent; page downloads link to `/api/receipts/{id}/`. No OCR or bank credential storage is involved.
21. **Professional pages and shared UI:** `finance/views.py` adds `DigestView`, `AnomaliesView`, `ReceiptsView`, and `ApiTokensView`. `/digest/` is a server-rendered digest with a `?period=week|month` toggle (invalid values fall back to week) over `periodic_digest`; `/spending-anomalies/` renders `spending_anomalies` in a table with an empty state and disclaimer; `/receipts/` provides multipart upload with optional owned expense, list, download links to `/api/receipts/{id}/`, and a delete form; `/api-tokens/` creates/rotates and revokes keys, lists masked keys only, and shows the full key once in a success message. The sidebar links these pages under Workspace, Intelligence, and Account; the topbar shows a private-workspace status pill; `.page-tabs`, `.metric-strip`, `.empty-state`, and `.token-key` styles include responsive rules; and `finance/static/finance/js/finance.js` maps active navigation for receipts, health, digest, anomalies, API tokens, and password change. This wave added no JavaScript framework, models, or migrations.

## Security boundaries

- **Client:** can submit form/API data but cannot choose the record owner; user identity comes from the authenticated session or token.
- **Documentation:** schema and docs routes are deliberately public but describe endpoints only, never user records. Keep `/api/` and `/api/v1/` data routes authenticated.
- **Platform endpoints:** liveness/readiness are public by design and expose only service/database status, never user records. They bypass DRF throttling; readiness returns 503 rather than user data when the database is unavailable.
- **Application:** holds secrets from `.env`, enforces authentication/authorization, validates input (including password validators), applies DRF throttling, and writes audit entries for key actions. Keep `DEBUG=False`, configure `ALLOWED_HOSTS`, and terminate HTTPS at a reverse proxy in deployment.
- **Observability:** response headers carry security policy values and a request ID; request logs contain metadata only (`method`, `path`, `status`, `duration_ms`, `request_id`, `user_id`), not request bodies or credentials. Treat an incoming `X-Request-ID` as client-supplied data.
- **Exports:** account JSON is scoped to the selected user and excludes password hashes/tokens. The management command is an operator path, so restrict shell access and protect exported files.
- **Retention:** `cleanup_old_data` is also an operator path; restrict shell access. It keeps unread notifications, deletes old read notifications with their rows, and removes report files along with old `Report` rows. It does not delete receipt attachments; receipts are user-managed through `/api/receipts/` or the `/receipts/` page. The dry-run form makes no changes.
- **Developer/CI:** Make targets (including `cleanup-preview`, `cleanup`, and `digests`), ruff hooks, and `.coveragerc` run outside the request path; CI validates migrations, the spectacular schema, and 59 coverage tests at 90.37%. `finance/tests/test_workflow_tools.py` covers CSV previews, validated list filters, insight read/unread actions, and data retention; the suite now also covers digests, anomaly detection, recurring pause/resume/skip, budget copy, token management, opt-in digest emails, receipt upload/list/download/delete, validation, checksum deduplication, file cleanup, per-user isolation, the four new pages, digest period toggle, receipt page upload/delete, and API token page create/revoke. Never place live keys or real financial data in CI fixtures.
- **Database:** contains all user-scoped rows. Isolation is enforced by application queries and ownership checks; use `DB_SSLMODE=require` for remote PostgreSQL.
- **Workers and Redis:** trusted internal components. Do not expose Redis publicly; configure broker/result URLs to internal hostnames in Docker.
- **Reports:** generated files should not be served from a public media route. The download endpoint is the authorization boundary; production deployments should keep `MEDIA_ROOT` outside the web root.
- **Receipt files:** the first file-attachment model keeps bytes in `MEDIA_ROOT/receipts/` and only metadata in the database. The user-scoped download endpoint is the authorization boundary; cross-user receipt access returns 404.
- **Stripe:** external, TEST mode only. Never place live keys in `.env` or source control.
- **CDNs:** external static-asset providers. The UI has graceful fallbacks when scripts are unavailable; self-hosting plus SRI/CSP is recommended for hardened deployments.
- **Audit IP:** `X-Forwarded-For` is recorded when present; only trust that header behind a correctly configured proxy.
