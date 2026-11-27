"""Explainable, user-scoped financial insights and category suggestions."""
from datetime import date, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd
from django.utils import timezone
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LinearRegression
from sklearn.neighbors import KNeighborsClassifier

from .models import ExpenseRecord, FinancialInsight, RecurringPayment
from .services import (
    budget_utilization,
    category_breakdown,
    current_budget,
    expense_total,
    income_total,
    money,
    percent,
)

DISCLAIMER = "This is an estimate based only on your own records, not guaranteed financial advice."

KEYWORDS = {
    "Housing": ("rent", "mortgage", "landlord", "housing", "electricity", "utility", "wifi"),
    "Food": ("restaurant", "grocer", "cafe", "coffee", "food", "supermarket", "pizza", "swiggy", "zomato"),
    "Transport": ("uber", "taxi", "fuel", "petrol", "metro", "train", "bus", "parking", "cab"),
    "Shopping": ("amazon", "flipkart", "store", "shop", "mall", "clothes"),
    "Health": ("pharmacy", "hospital", "doctor", "clinic", "medicine", "gym"),
    "Entertainment": ("netflix", "spotify", "movie", "cinema", "game", "concert"),
    "Education": ("book", "course", " tuition", "school", "udemy", "college"),
    "Travel": ("hotel", "flight", "airline", "trip", "booking.com"),
}


def _text(merchant, description=""):
    return f"{merchant or ''} {description or ''}".strip().lower()


class CategorySuggester:
    """Reusable per-user classifier; trains at most once and caches repeated descriptions."""

    def __init__(self, user):
        self.user = user
        self.available_names = {
            name.lower(): name for name in user.expense_categories.values_list("name", flat=True)
        }
        self.rows = list(
            ExpenseRecord.objects.filter(user=user, category__name__in=KEYWORDS.keys())
            .values_list("merchant", "description", "category__name")[:1000]
        )
        self.vectorizer = None
        self.model = None
        self.cache = {}

    def _train(self):
        if self.vectorizer is not None or len(self.rows) < 5 or len({row[2] for row in self.rows}) < 2:
            return
        try:
            vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2))
            matrix = vectorizer.fit_transform([_text(row[0], row[1]) for row in self.rows])
            model = KNeighborsClassifier(n_neighbors=min(3, len(self.rows)))
            model.fit(matrix, [row[2] for row in self.rows])
            self.vectorizer, self.model = vectorizer, model
        except (ValueError, TypeError):
            self.vectorizer, self.model = False, None

    def suggest(self, merchant, description=""):
        text = _text(merchant, description)
        if text in self.cache:
            return self.cache[text]
        result = ""
        for category, words in KEYWORDS.items():
            if any(word in text for word in words) and category.lower() in self.available_names:
                result = self.available_names[category.lower()]
                break
        if not result:
            self._train()
            if self.model is not None:
                try:
                    result = self.model.predict(self.vectorizer.transform([text]))[0]
                except (ValueError, TypeError):
                    result = ""
        self.cache[text] = result
        return result


def suggest_category(user, merchant, description=""):
    return CategorySuggester(user).suggest(merchant, description)


def _create(user, insight_type, title, description, recommendation, confidence, evidence, start=None, end=None):
    return FinancialInsight.objects.create(
        user=user,
        insight_type=insight_type,
        title=title,
        description=f"{description} {DISCLAIMER}",
        recommendation=recommendation,
        confidence=max(0.0, min(1.0, round(float(confidence), 2))),
        evidence=evidence,
        period_start=start,
        period_end=end,
    )


def _forecast_insight(user, today):
    rows = list(
        ExpenseRecord.objects.filter(user=user)
        .order_by("date")
        .values_list("date", "amount")
    )
    if len(rows) < 3:
        return None
    frame = pd.DataFrame(rows, columns=["date", "amount"])
    frame["date"] = pd.to_datetime(frame["date"])
    frame["amount"] = pd.to_numeric(frame["amount"], errors="coerce").fillna(0)
    monthly = frame.set_index("date")["amount"].resample("MS").sum().tail(12)
    if len(monthly) < 3:
        return None
    x = np.arange(len(monthly)).reshape(-1, 1)
    y = monthly.to_numpy(dtype=float)
    model = LinearRegression().fit(x, y)
    predicted = max(0.0, float(model.predict([[len(monthly)]])[0]))
    errors = np.abs(y - model.predict(x))
    mae = float(errors.mean())
    confidence = 0.45 if len(monthly) < 6 else 0.65
    if mae <= max(1.0, float(y.mean()) * 0.1):
        confidence += 0.1
    return _create(
        user,
        "forecast",
        "Expense forecast for next month",
        f"A linear trend fitted to {len(monthly)} months of your recorded expenses suggests next-month spending near {money(predicted)}. Mean absolute fitting error is {money(mae)}.",
        "Compare this estimate with your budget before planning a large discretionary purchase. Treat it as a directional estimate, not a certainty.",
        confidence,
        {"method": "least-squares linear trend", "months": [m.strftime("%Y-%m") for m in monthly.index], "actual": [money(v) for v in y], "mean_absolute_error": float(money(mae))},
    )


def generate_insights(user):
    """Replace stale insights with newly computed, explainable ones for this user."""
    today = timezone.localdate()
    for stale in FinancialInsight.objects.filter(user=user):
        stale._fintrack_skip_audit = True
        stale.delete()

    income = income_total(user)
    spent = expense_total(user)
    created = []
    if income <= 0 and spent <= 0:
        return created

    recent_start = today - timedelta(days=29)
    previous_start = today - timedelta(days=59)
    recent_expenses = expense_total(user, recent_start, today)
    previous_expenses = expense_total(user, previous_start, recent_start - timedelta(days=1))

    breakdown = category_breakdown(user, recent_start, today)
    if breakdown and breakdown[0]["amount"] > 0 and breakdown[0]["percentage"] >= 25:
        top = breakdown[0]
        created.append(_create(
            user,
            "spending_pattern",
            f"{top['category']} is your largest recent category",
            f"{top['category']} accounts for {top['percentage']}% of your expenses in the last 30 days ({money(top['amount'])}).",
            f"Review {top['category']} transactions before setting next month's category limit.",
            0.8,
            {"category": top["category"], "amount": str(money(top["amount"])), "share_percent": top["percentage"]},
            recent_start,
            today,
        ))
        if recent_expenses > previous_expenses > 0:
            increase = percent(recent_expenses - previous_expenses, previous_expenses)
            if increase >= 10:
                created.append(_create(
                    user,
                    "spending_pattern",
                    "Recent spending is above the prior 30 days",
                    f"Recorded expenses rose {increase}% from {money(previous_expenses)} to {money(recent_expenses)} between consecutive 30-day windows.",
                    "Identify the categories driving the increase and decide whether the change fits your priorities.",
                    0.7,
                    {"recent": str(money(recent_expenses)), "previous": str(money(previous_expenses)), "increase_percent": increase},
                    previous_start,
                    today,
                ))

        discretionary = [row for row in breakdown if row["category"] in {"Shopping", "Entertainment", "Food", "Travel"}]
        if discretionary:
            candidate = discretionary[0]
            reduction = money(candidate["amount"] * Decimal("0.10"))
            if reduction > 0:
                created.append(_create(
                    user,
                    "saving_opportunity",
                    f"Review a possible 10% reduction in {candidate['category']}",
                    f"A 10% reduction in your last-30-day {candidate['category']} spending would be {money(reduction)}. This is a scenario, not a guaranteed saving.",
                    "Choose a specific category limit you can realistically maintain, then track it for one month.",
                    0.6,
                    {"category": candidate["category"], "scenario_reduction": str(reduction), "basis": "last 30 days"},
                    recent_start,
                    today,
                ))

    budget = current_budget(user)
    if budget:
        usage = budget_utilization(budget)
        if usage["is_over_budget"] or usage["is_over_threshold"]:
            created.append(_create(
                user,
                "budget_alert" if usage["is_over_budget"] else "budget_health",
                "Monthly budget needs attention" if usage["is_over_budget"] else "Monthly budget threshold reached",
                f"This month's recorded spending is {money(usage['spent'])} against a {money(usage['limit'])} limit ({usage['utilization']}%).",
                "Review the over-running categories and adjust remaining category limits or discretionary spending.",
                0.85,
                usage,
                date.fromisoformat(usage["month"]),
                today,
            ))

    month_income = income_total(user, today.replace(day=1), today)
    month_expenses = expense_total(user, today.replace(day=1), today)
    if month_income > 0 and month_expenses > 0:
        rate = percent(month_income - month_expenses, month_income)
        if rate < 20:
            created.append(_create(
                user,
                "income_balance",
                "Monthly savings rate is below 20%",
                f"Your records show {money(month_income)} of income and {money(month_expenses)} of expenses this month, leaving a {rate}% savings rate.",
                "Set a concrete monthly transfer to a savings goal before increasing discretionary spending.",
                0.65,
                {"income": str(money(month_income)), "expenses": str(money(month_expenses)), "savings_rate": rate},
                today.replace(day=1),
                today,
            ))

    upcoming = list(RecurringPayment.objects.filter(user=user, status="active", next_due_date__range=(today, today + timedelta(days=7))))
    if upcoming:
        total = sum((item.amount for item in upcoming), Decimal("0"))
        created.append(_create(
            user,
            "recurring",
            f"{len(upcoming)} recurring payment(s) due in 7 days",
            f"Active recurring payments due in the next week total {money(total)} based on your saved schedules.",
            "Check each due date against your cash balance and set reminders before the payment date.",
            0.9,
            {"count": len(upcoming), "total": str(money(total)), "names": [item.name for item in upcoming]},
            today,
            today + timedelta(days=7),
        ))

    forecast = _forecast_insight(user, today)
    if forecast:
        created.append(forecast)

    suggested = []
    suggester = CategorySuggester(user)
    for record in ExpenseRecord.objects.filter(user=user).order_by("-date")[:200]:
        match = suggester.suggest(record.merchant, record.description)
        if match and match.lower() != record.category.name.lower():
            suggested.append(match)
    if suggested:
        created.append(_create(
            user,
            "categorization",
            "Review suggested transaction categories",
            f"A text-based classifier found {len(suggested)} recent transactions whose descriptions resemble a different category than the one recorded.",
            "Confirm the categories manually; automated categorization can make mistakes.",
            0.5,
            {"suggestions": suggested[:10], "method": "user-history TF-IDF plus keyword rules"},
        ))

    return created
