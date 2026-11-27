# Entity relationship diagram

```mermaid
erDiagram
  USER ||--|| FINANCIAL_PROFILE : "has"
  USER ||--o{ EXPENSE_CATEGORY : "owns"
  USER ||--o{ INCOME_RECORD : "records"
  USER ||--o{ EXPENSE_RECORD : "records"
  USER ||--o{ BUDGET : "owns"
  USER ||--o{ SAVINGS_GOAL : "owns"
  USER ||--o{ SAVINGS_CONTRIBUTION : "records"
  USER ||--o{ RECURRING_PAYMENT : "owns"
  USER ||--o{ FINANCIAL_INSIGHT : "receives"
  USER ||--o{ REPORT : "generates"
  USER ||--o{ RECEIPT_ATTACHMENT : "uploads"
  USER ||--o{ NOTIFICATION : "receives"
  USER |o--o{ AUDIT_LOG : "optional actor"

  EXPENSE_CATEGORY ||--o{ EXPENSE_RECORD : "classifies"
  EXPENSE_CATEGORY ||--o{ BUDGET_CATEGORY : "allocated in"
  EXPENSE_CATEGORY |o--o{ RECURRING_PAYMENT : "optional category"
  EXPENSE_RECORD |o--o{ RECEIPT_ATTACHMENT : "optional receipt"
  BUDGET ||--o{ BUDGET_CATEGORY : "contains"
  SAVINGS_GOAL ||--o{ SAVINGS_CONTRIBUTION : "receives"

  USER {
    bigint id PK
    string username UK
    string email UK
    string full_name
    boolean is_active
    boolean is_staff
    datetime date_joined
  }

  FINANCIAL_PROFILE {
    bigint id PK
    bigint user_id FK
    string currency
    string timezone
    string theme
    decimal monthly_income_target "nullable"
    boolean insights_enabled
    boolean email_reminders
    json preferences
    datetime updated_at
  }

  EXPENSE_CATEGORY {
    bigint id PK
    bigint user_id FK
    string name "unique per user, case-insensitive"
    string icon
    string color
    boolean is_active
    datetime created_at
  }

  INCOME_RECORD {
    bigint id PK
    bigint user_id FK
    string source
    string category "choice: salary/freelance/business/investment/gift/other"
    decimal amount "positive, 2 decimals"
    date date
    string description
    boolean is_recurring
    datetime updated_at
  }

  EXPENSE_RECORD {
    bigint id PK
    bigint user_id FK
    bigint category_id FK
    string merchant
    decimal amount "positive, 2 decimals"
    date date
    string description
    string payment_method "card/cash/bank/upi/other"
    string suggested_category
    datetime updated_at
  }

  BUDGET {
    bigint id PK
    bigint user_id FK
    string name
    date month "normalized to first day, unique per user"
    decimal total_limit
    decimal alert_threshold
    string notes
    datetime updated_at
  }

  BUDGET_CATEGORY {
    bigint id PK
    bigint budget_id FK
    bigint category_id FK
    decimal limit
  }

  SAVINGS_GOAL {
    bigint id PK
    bigint user_id FK
    string name
    decimal target_amount
    decimal starting_amount
    date target_date "nullable"
    string status "active/completed/paused"
    string icon
    string color
    datetime updated_at
  }

  SAVINGS_CONTRIBUTION {
    bigint id PK
    bigint user_id FK
    bigint goal_id FK
    decimal amount
    date date
    string note
    datetime created_at
  }

  RECURRING_PAYMENT {
    bigint id PK
    bigint user_id FK
    bigint category_id FK "nullable, SET_NULL"
    string name
    decimal amount
    string frequency "weekly/monthly/quarterly/yearly"
    date next_due_date
    integer reminder_days
    string status "active/paused/cancelled"
    date last_paid_date "nullable"
    datetime updated_at
  }

  FINANCIAL_INSIGHT {
    bigint id PK
    bigint user_id FK
    string insight_type
    string title
    string description "includes disclaimer"
    string recommendation
    float confidence
    json evidence
    date period_start "nullable"
    date period_end "nullable"
    boolean is_read
    datetime generated_at
  }

  REPORT {
    bigint id PK
    bigint user_id FK
    string report_type "monthly/annual/category"
    string file_format "pdf/xlsx/csv"
    date period_start
    date period_end
    string file "MEDIA_ROOT/reports/user_id/"
    json parameters
    datetime generated_at
  }

  RECEIPT_ATTACHMENT {
    bigint id PK
    bigint user_id FK
    bigint expense_id FK "nullable"
    string file "MEDIA_ROOT/receipts/user_id/uuid.ext"
    string original_name "sanitized basename"
    string content_type "image/jpeg/image/png/application/pdf"
    integer size "max 5 MB"
    string checksum "SHA-256, deduped per user by API and receipt page"
    datetime uploaded_at
  }

  NOTIFICATION {
    bigint id PK
    bigint user_id FK
    string notification_type "budget/recurring/goal/insight/system"
    string title
    string message
    date due_date "nullable"
    json related_data
    boolean is_read
    datetime created_at
  }

  AUDIT_LOG {
    bigint id PK
    bigint user_id FK "nullable, SET_NULL"
    string action
    string model_name
    string object_id
    json details
    string ip_address "nullable"
    string user_agent
    datetime created_at
  }
```

## Relationship notes

- `accounts.User` is the custom user model (`AUTH_USER_MODEL`). Deleting a user cascades to their finance records; `AuditLog.user` is nullable and uses `SET_NULL`.
- `FinancialProfile` is a one-to-one extension of `User`, created on demand for profile and preference screens.
- `ExpenseCategory.name` has a case-insensitive uniqueness constraint per user (`Lower(name), user`), in addition to the direct `(user, name)` uniqueness constraint. CSV imports match existing categories case-insensitively and reuse them instead of creating case variants.
- `ExpenseRecord.category` is protected from deletion at the database level; the API also refuses to delete categories referenced by expenses or budget allocations.
- `BudgetCategory` links a monthly `Budget` to an `ExpenseCategory` with a per-category limit; the pair is unique.
- `RecurringPayment.category` is optional and set to null if the category is deleted.
- `SavingsGoal.saved_amount`, `progress_percentage`, and `remaining_amount` are derived from `starting_amount` plus related contributions rather than stored totals. When a contribution brings the saved amount to `target_amount`, the goal's `status` becomes `completed` and a `NOTIFICATION` of type `goal` is created with the goal id in `related_data`; email is also sent when `FinancialProfile.email_reminders` is enabled and the user has an address.
- `IncomeRecord.category` is a choice string, not a relation to `ExpenseCategory`.
- `FinancialInsight` rows are regenerated per user; `Report` files are written under a user-specific media directory and served through the authenticated download endpoint.
- `ReceiptAttachment` is the first file-attachment model: it reuses user scoping, keeps file bytes separate from DB metadata, and has no OCR or bank credential storage. Files are stored under `receipts/<user_id>/<uuid>.<ext>` with a generated UUID and extension derived from the validated content type; duplicate SHA-256 checksums for the same user are rejected by both the API and the `/receipts/` page.

## Derived views and operational endpoints

These features use the existing tables above; they do not add models or columns. The digest/anomaly, recurring pause/resume/skip, budget copy, personal API token, and professional page additions also reused existing models only and added no model migrations; the receipt page reuses `RECEIPT_ATTACHMENT`. Receipt attachments are the exception: they add `RECEIPT_ATTACHMENT` and migration `finance/migrations/0004_receiptattachment.py`.

- **Financial health:** `GET /api/financial-health/` derives a transparent 0-100 score from the authenticated user's current-month `INCOME_RECORD` and `EXPENSE_RECORD` totals, `BUDGET`, active `SAVINGS_GOAL` rows, upcoming `RECURRING_PAYMENT` obligations, and recorded balance. It returns five weighted components (`savings`, `budget`, `goals`, `recurring`, `liquidity`), a rating, advice, `period_start`/`period_end`, `based_on_records`, and a not-financial-advice notice. The authenticated `/financial-health/` page (sidebar **Health**) renders the same derived data.
- **Duplicate candidates:** `GET /api/expenses/duplicates/` scans the user's `EXPENSE_RECORD` rows from the last 90 days for the same case-insensitive merchant, category, and amount within 3 days. Groups return `record_ids`, `dates`, `count`, and `potential_savings` only for manual review; no records are changed or deleted.
- **CSV preview:** `POST /api/expenses/import/preview/` and `POST /api/incomes/import/preview/` apply import validation and normalization to the uploaded CSV and return up to 50 normalized rows with `row_count`, `new_categories`, `truncated`, and, for expenses, category suggestions. They add no `EXPENSE_RECORD`, `INCOME_RECORD`, or `EXPENSE_CATEGORY` rows; invalid files return 400 and both endpoints use the import throttle scope (30/hour).
- **Validated list filters:** `GET /api/expenses/` and `GET /api/incomes/` expose `date_from`, `date_to`, `min_amount`, and `max_amount` as OpenAPI query parameters; expenses also accept `category` (category ID) and `payment_method`, while incomes also accept `category`, `source`, and `is_recurring`. Invalid dates, negative or non-decimal amounts, reversed ranges, bad category IDs, unknown payment methods, and invalid recurring values return 400.
- **Account export:** `GET /api/account/export/` and `python manage.py export_account_data --user <username> [--output file.json]` serialize the selected user's profile and related rows from the tables above, plus `AUDIT_LOG` entries, as JSON. Password hashes and tokens are never included.
- **Notification bulk actions:** `POST /api/notifications/read-all/` and `POST /api/notifications/unread-all/` update `is_read` only for `NOTIFICATION` rows owned by the authenticated user; `DELETE /api/notifications/delete-read/` deletes only that user's read notifications.
- **Insight actions:** `POST /api/insights/{id}/unread/` clears `is_read` for one owned `FINANCIAL_INSIGHT`; `POST /api/insights/read-all/` and `POST /api/insights/unread-all/` flip `is_read` only for that user's insights; `DELETE /api/insights/delete-read/` deletes only that user's read insights.
- **Data retention:** `python manage.py cleanup_old_data [--audit-days 365] [--notification-days 90] [--report-days 365] [--dry-run]` removes old `AUDIT_LOG` rows, old `NOTIFICATION` rows with `is_read=True` only, and old `REPORT` rows plus their files. Unread notifications are kept; `RECEIPT_ATTACHMENT` rows are not removed by this command and receipts are managed through `/api/receipts/` or `/receipts/`. `make cleanup-preview` previews the deletions and `make cleanup` performs them.
- **Receipt attachments:** `GET/POST /api/receipts/` lists only the authenticated user's `RECEIPT_ATTACHMENT` rows (metadata plus absolute `download_url`) or uploads multipart `file` with optional `expense` restricted to that user's `EXPENSE_RECORD`. `GET/DELETE /api/receipts/{id}/` downloads the stored file as an attachment or deletes the row and its file; cross-user access returns 404. Only JPEG, PNG, and PDF up to 5 MB are accepted, duplicate SHA-256 checksums per user are rejected, invalid type/size/duplicate/foreign expense returns 400, and uploads/deletes are audited. All four actions use the `import` throttle scope. The authenticated `/receipts/` page uses the same multipart flow through `finance/receipts.py`, with download links to `/api/receipts/{id}/` and a delete form.
- **Digest and spending anomalies:** `GET /api/digest/?period=week|month` derives a week/month summary from the user's `INCOME_RECORD`, `EXPENSE_RECORD`, active `SAVINGS_GOAL`, and upcoming `RECURRING_PAYMENT` rows, including top categories and anomaly references; invalid period returns 400. `GET /api/spending-anomalies/` compares last 30 days of `EXPENSE_RECORD` totals to prior three 30-day windows per active `EXPENSE_CATEGORY`, flagging >=2x baseline averages. Both are read-only, estimate-based, and include the not-guaranteed-financial-advice disclaimer. The authenticated `/digest/` page uses `periodic_digest` with a `?period=week|month` toggle and week fallback; `/spending-anomalies/` renders the same anomaly data in a table with an empty state and disclaimer.
- **Recurring lifecycle and budget copy:** `POST /api/recurring/{id}/pause/`, `/resume/`, and `/skip/` update only the authenticated user's `RECURRING_PAYMENT` rows and create `AUDIT_LOG` entries; skip advances `next_due_date` without creating an `EXPENSE_RECORD` or changing `last_paid_date`. `POST /api/budgets/copy-previous/` clones a previous month's `BUDGET` and related `BUDGET_CATEGORY` rows into a target month transactionally; missing source or existing target returns 400.
- **Personal API tokens and digests:** `GET/POST /api/auth/tokens/` and `DELETE /api/auth/tokens/revoke/` manage only the authenticated user's DRF token records; list responses expose masked keys (`first4...last4`) and never full keys, create returns the full key once, and actions are audited. The authenticated `/api-tokens/` page provides create/rotate and revoke forms, lists masked keys only, and shows the full key once in a success message. `python manage.py send_digests [--period week|month] [--dry-run]` sends opt-in emails only for users with `FinancialProfile.email_reminders=True` and a non-empty email, using Django `send_mail` with `fail_silently=True`.
- **Platform health and observability:** `GET /health/` is public liveness; `GET /health/ready/` is public readiness that checks the database and returns 503 when unavailable. The same views are available under `/api/` and `/api/v1/` and in OpenAPI. Security headers and request logs (method, path, status, duration, request ID, user ID) are operational metadata, not database entities.
