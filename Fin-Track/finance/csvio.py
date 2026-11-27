"""Strict, user-scoped CSV ingestion using pandas validation."""
from decimal import Decimal, InvalidOperation
from io import BytesIO

import pandas as pd

from .models import ExpenseCategory, ExpenseRecord, IncomeRecord

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
MAX_AMOUNT = Decimal("1000000000")


class CSVImportError(ValueError):
    pass


def _read(uploaded, required, optional=()):
    if not uploaded.name.lower().endswith(".csv"):
        raise CSVImportError("Only .csv files are accepted.")
    if uploaded.size > MAX_BYTES:
        raise CSVImportError("CSV file exceeds the 2 MB limit.")
    content = uploaded.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise CSVImportError("CSV file exceeds the 2 MB limit.")
    try:
        frame = pd.read_csv(BytesIO(content), dtype=str, keep_default_na=False)
    except Exception as exc:
        raise CSVImportError(f"Could not parse CSV: {exc}") from exc
    frame.columns = [str(column).strip().lower() for column in frame.columns]
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise CSVImportError("Missing required column(s): " + ", ".join(missing))
    if len(frame) > MAX_ROWS:
        raise CSVImportError(f"CSV contains more than {MAX_ROWS} rows.")
    if len(frame) == 0:
        raise CSVImportError("CSV has no data rows.")
    return frame[[column for column in list(required) + list(optional) if column in frame.columns]]


def _amount(value, row_number):
    try:
        amount = Decimal(str(value).replace(",", "").strip())
    except (InvalidOperation, AttributeError) as exc:
        raise CSVImportError(f"Row {row_number}: invalid amount '{value}'.") from exc
    if not amount.is_finite() or amount <= 0 or amount > MAX_AMOUNT:
        raise CSVImportError(f"Row {row_number}: amount must be positive and below one billion.")
    return amount.quantize(Decimal("0.01"))


def _date(value, row_number):
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        raise CSVImportError(f"Row {row_number}: invalid date '{value}'. Use YYYY-MM-DD.")
    return parsed.date()


def import_expenses(user, uploaded):
    frame = _read(uploaded, ("date", "amount", "category"), ("merchant", "description", "payment_method"))
    from .insights import CategorySuggester

    categories = {category.name.lower(): category for category in user.expense_categories.all()}
    suggester = CategorySuggester(user)
    created = []
    for index, row in frame.iterrows():
        line = index + 2
        category_name = str(row["category"]).strip()[:80]
        if not category_name:
            raise CSVImportError(f"Row {line}: category cannot be empty.")
        category = categories.get(category_name.lower())
        if category is None:
            category = ExpenseCategory.objects.create(user=user, name=category_name, color="#c9a227")
            categories[category_name.lower()] = category
        merchant = str(row.get("merchant", ""))[:140]
        description = str(row.get("description", ""))[:1000]
        method = str(row.get("payment_method", "other") or "other").lower()
        if method not in dict(ExpenseRecord.PAYMENT_METHODS):
            method = "other"
        record = ExpenseRecord(
            user=user,
            category=category,
            merchant=merchant,
            description=description,
            amount=_amount(row["amount"], line),
            date=_date(row["date"], line),
            payment_method=method,
            suggested_category=suggester.suggest(merchant, description),
        )
        record.full_clean()
        created.append(record)
    ExpenseRecord.objects.bulk_create(created)
    return len(created)


def import_income(user, uploaded):
    frame = _read(uploaded, ("date", "amount", "source"), ("category", "description"))
    created = []
    for index, row in frame.iterrows():
        line = index + 2
        category = str(row.get("category", "other") or "other").lower()
        if category not in dict(IncomeRecord.SOURCE_TYPES):
            category = "other"
        record = IncomeRecord(
            user=user,
            source=str(row["source"]).strip()[:120],
            category=category,
            amount=_amount(row["amount"], line),
            date=_date(row["date"], line),
            description=str(row.get("description", ""))[:1000],
        )
        record.full_clean()
        created.append(record)
    IncomeRecord.objects.bulk_create(created)
    return len(created)


def _preview(rows, user, kind):
    from .insights import CategorySuggester

    suggester = CategorySuggester(user)
    categories = {category.name.lower() for category in user.expense_categories.all()}
    result = []
    new_categories = set()
    for index, row in rows.iterrows():
        line = index + 2
        if kind == "expense":
            category_name = str(row["category"]).strip()[:80]
            if not category_name:
                raise CSVImportError(f"Row {line}: category cannot be empty.")
            is_new = category_name.lower() not in categories
            if is_new:
                new_categories.add(category_name)
            merchant = str(row.get("merchant", ""))[:140]
            description = str(row.get("description", ""))[:1000]
            method = str(row.get("payment_method", "other") or "other").lower()
            if method not in dict(ExpenseRecord.PAYMENT_METHODS):
                method = "other"
            result.append({
                "line": line,
                "category": category_name,
                "merchant": merchant,
                "description": description,
                "amount": float(_amount(row["amount"], line)),
                "date": _date(row["date"], line).isoformat(),
                "payment_method": method,
                "creates_category": is_new,
                "suggested_category": suggester.suggest(merchant, description),
            })
        else:
            category = str(row.get("category", "other") or "other").lower()
            if category not in dict(IncomeRecord.SOURCE_TYPES):
                category = "other"
            result.append({
                "line": line,
                "source": str(row["source"]).strip()[:120],
                "category": category,
                "description": str(row.get("description", ""))[:1000],
                "amount": float(_amount(row["amount"], line)),
                "date": _date(row["date"], line).isoformat(),
                "is_recurring": False,
            })
    return {
        "row_count": len(result),
        "new_categories": sorted(new_categories),
        "rows": result[:50],
        "truncated": len(result) > 50,
    }


def preview_expenses(user, uploaded):
    frame = _read(uploaded, ("date", "amount", "category"), ("merchant", "description", "payment_method"))
    return _preview(frame, user, "expense")


def preview_income(user, uploaded):
    frame = _read(uploaded, ("date", "amount", "source"), ("category", "description"))
    return _preview(frame, user, "income")
