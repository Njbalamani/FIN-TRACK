"""Pure finance calculations. Every query is scoped to the supplied user."""
from calendar import monthrange
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone

from .models import (
    Budget,
    BudgetCategory,
    ExpenseCategory,
    ExpenseRecord,
    IncomeRecord,
    RecurringPayment,
    SavingsContribution,
    SavingsGoal,
)

ZERO = Decimal("0.00")


def money(value):
    return (Decimal(str(value or 0))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def percent(part, total):
    if not total or total <= 0:
        return 0.0
    return round(float(Decimal(str(part)) / Decimal(str(total)) * 100), 1)


def month_bounds(day=None):
    day = day or timezone.localdate()
    start = day.replace(day=1)
    return start, start.replace(day=monthrange(start.year, start.month)[1])


def year_bounds(day=None):
    day = day or timezone.localdate()
    return date(day.year, 1, 1), date(day.year, 12, 31)


def income_total(user, start=None, end=None):
    qs = IncomeRecord.objects.filter(user=user)
    if start:
        qs = qs.filter(date__gte=start)
    if end:
        qs = qs.filter(date__lte=end)
    return money(qs.aggregate(total=Sum("amount"))["total"])


def expense_total(user, start=None, end=None, category_id=None):
    qs = ExpenseRecord.objects.filter(user=user)
    if start:
        qs = qs.filter(date__gte=start)
    if end:
        qs = qs.filter(date__lte=end)
    if category_id:
        qs = qs.filter(category_id=category_id)
    return money(qs.aggregate(total=Sum("amount"))["total"])


def balance(user, as_of=None):
    as_of = as_of or timezone.localdate()
    return money(income_total(user, end=as_of) - expense_total(user, end=as_of))


def category_breakdown(user, start=None, end=None, limit=None):
    rows = (
        ExpenseRecord.objects.filter(user=user, date__gte=start, date__lte=end)
        .values("category__name", "category__color")
        .annotate(total=Sum("amount"))
        .order_by("-total")
    )
    result = [
        {"category": row["category__name"], "color": row["category__color"], "amount": money(row["total"])}
        for row in rows
    ]
    if limit:
        result = result[:limit]
    total = sum((row["amount"] for row in result), ZERO)
    for row in result:
        row["percentage"] = percent(row["amount"], total)
    return result


def monthly_trends(user, months=6, end_date=None):
    today = end_date or timezone.localdate()
    labels, income_values, expense_values = [], [], []
    for offset in reversed(range(months)):
        month_index = today.year * 12 + today.month - 1 - offset
        year, month = divmod(month_index, 12)
        month += 1
        start = date(year, month, 1)
        end = date(year, month, monthrange(year, month)[1])
        labels.append(start.strftime("%b %Y"))
        income_values.append(float(income_total(user, start, end)))
        expense_values.append(float(expense_total(user, start, end)))
    return {
        "labels": labels,
        "income": income_values,
        "expenses": expense_values,
        "savings": [round(i - e, 2) for i, e in zip(income_values, expense_values, strict=True)],
    }


def budget_utilization(budget):
    start = budget.month.replace(day=1)
    end = budget.month.replace(day=monthrange(budget.month.year, budget.month.month)[1])
    total_spent = expense_total(budget.user, start, end)
    allocations = []
    for allocation in budget.budget_categories.select_related("category"):
        spent = expense_total(budget.user, start, end, category_id=allocation.category_id)
        allocations.append({
            "category_id": allocation.category_id,
            "category": allocation.category.name,
            "color": allocation.category.color,
            "limit": money(allocation.limit),
            "spent": spent,
            "remaining": money(allocation.limit - spent),
            "utilization": percent(spent, allocation.limit),
        })
    unallocated = max(ZERO, money(budget.total_limit - sum((a["limit"] for a in allocations), ZERO)))
    return {
        "id": budget.id,
        "month": budget.month.isoformat(),
        "limit": money(budget.total_limit),
        "spent": total_spent,
        "remaining": money(budget.total_limit - total_spent),
        "utilization": percent(total_spent, budget.total_limit),
        "unallocated": unallocated,
        "alert_threshold": float(budget.alert_threshold),
        "is_over_threshold": percent(total_spent, budget.total_limit) >= float(budget.alert_threshold),
        "is_over_budget": total_spent > budget.total_limit,
        "categories": allocations,
    }


def current_budget(user, day=None):
    day = day or timezone.localdate()
    return Budget.objects.filter(user=user, month=day.replace(day=1)).first()


def savings_projection(goal):
    """Estimate completion using this goal's own contribution history only."""
    contributions = SavingsContribution.objects.filter(user=goal.user, goal=goal)
    first = contributions.order_by("date").first()
    today = timezone.localdate()
    months = 1
    if first:
        months = max(1, (today.year - first.date.year) * 12 + today.month - first.date.month + 1)
    contributed = contributions.aggregate(total=Sum("amount"))["total"] or ZERO
    monthly_average = money(contributed / months)
    remaining = goal.remaining_amount
    estimated_date = None
    if monthly_average > 0 and remaining > 0:
        needed_months = int((remaining / monthly_average).to_integral_value(rounding="ROUND_CEILING"))
        estimated_date = today + timedelta(days=30 * needed_months)
    elif remaining == 0:
        estimated_date = today
    return {
        "saved": money(goal.saved_amount),
        "target": money(goal.target_amount),
        "remaining": money(remaining),
        "progress": float(goal.progress_percentage),
        "monthly_average": monthly_average,
        "estimated_completion_date": estimated_date.isoformat() if estimated_date else None,
        "target_date": goal.target_date.isoformat() if goal.target_date else None,
        "on_track": bool(estimated_date and goal.target_date and estimated_date <= goal.target_date) if goal.target_date else None,
    }


def advance_recurring(payment, paid_date=None):
    paid_date = paid_date or timezone.localdate()
    increments = {"weekly": 7, "monthly": 1, "quarterly": 3, "yearly": 12}
    current = payment.next_due_date
    if increments[payment.frequency] == 7:
        payment.next_due_date = current + timedelta(days=7)
    else:
        months = increments[payment.frequency]
        index = current.year * 12 + current.month - 1 + months
        year, month_zero = divmod(index, 12)
        day = min(current.day, monthrange(year, month_zero + 1)[1])
        payment.next_due_date = date(year, month_zero + 1, day)
    payment.last_paid_date = paid_date
    payment.save(update_fields=["next_due_date", "last_paid_date", "updated_at"])
    return payment


def upcoming_payments(user, days=7, as_of=None):
    as_of = as_of or timezone.localdate()
    cutoff = as_of + timedelta(days=days)
    return (
        RecurringPayment.objects.filter(
            user=user, status="active", next_due_date__gte=as_of, next_due_date__lte=cutoff
        )
        .select_related("category")
        .order_by("next_due_date")
    )


def dashboard_summary(user, day=None):
    day = day or timezone.localdate()
    start, end = month_bounds(day)
    month_income = income_total(user, start, end)
    month_expenses = expense_total(user, start, end)
    budget = current_budget(user, day)
    current = None
    if budget:
        current = budget_utilization(budget)
    return {
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "total_income": float(income_total(user)),
        "total_expenses": float(expense_total(user)),
        "balance": float(balance(user)),
        "monthly_income": float(month_income),
        "monthly_expenses": float(month_expenses),
        "monthly_savings": float(money(month_income - month_expenses)),
        "savings_rate": percent(month_income - month_expenses, month_income),
        "budget": current,
        "category_breakdown": category_breakdown(user, start, end),
        "trends": monthly_trends(user),
        "upcoming_recurring": [
            {
                "id": item.id,
                "name": item.name,
                "amount": float(item.amount),
                "next_due_date": item.next_due_date.isoformat(),
                "days_away": (item.next_due_date - day).days,
                "category": item.category.name if item.category else "Uncategorized",
            }
            for item in upcoming_payments(user, 14, day)
        ],
        "savings_goals": [
            {
                "id": goal.id,
                "name": goal.name,
                "progress": float(goal.progress_percentage),
                "target": float(goal.target_amount),
                "saved": float(goal.saved_amount),
            }
            for goal in user.savings_goals.filter(status="active")[:5]
        ],
    }


def _clamp(value, low=0.0, high=100.0):
    return float(max(low, min(high, value)))


def financial_health_score(user, day=None):
    """Transparent, user-scored estimate based only on records the user entered."""
    day = day or timezone.localdate()
    start, end = month_bounds(day)
    income = income_total(user, start, end)
    expenses = expense_total(user, start, end)
    savings_rate = percent(income - expenses, income)

    savings_component = _clamp(savings_rate * 2)
    budget = current_budget(user, day)
    if budget:
        utilization = budget_utilization(budget)["utilization"]
        budget_component = _clamp(100 - max(0, utilization - 80) * 2.5)
        budget_note = f"Current budget is {utilization:.1f}% utilized."
    else:
        budget_component = 50.0
        budget_note = "No budget is configured for this month."

    goals = list(SavingsGoal.objects.filter(user=user, status="active"))
    if goals:
        goal_component = _clamp(sum(float(goal.progress_percentage) for goal in goals) / len(goals))
        goal_note = f"Average progress across {len(goals)} active goal(s)."
    else:
        goal_component = 50.0
        goal_note = "No active savings goals are configured."

    recurring_total = sum((payment.amount for payment in upcoming_payments(user, 30, day)), ZERO)
    recurring_ratio = float(recurring_total / income) if income > 0 else 1.0
    recurring_component = _clamp(100 - recurring_ratio * 100)
    recurring_note = f"Next 30 days of recurring commitments equal {recurring_ratio * 100:.1f}% of monthly income."

    cushion_months = float(balance(user, day) / expenses) if expenses > 0 else 2.0
    liquidity_component = _clamp(cushion_months * 25)
    liquidity_note = f"Recorded balance covers about {cushion_months:.1f} month(s) of this month's spending."

    weights = {"savings": 0.25, "budget": 0.25, "goals": 0.20, "recurring": 0.15, "liquidity": 0.15}
    components = {
        "savings": {"score": round(savings_component, 1), "weight": weights["savings"], "note": f"Savings rate is {savings_rate:.1f}%."},
        "budget": {"score": round(budget_component, 1), "weight": weights["budget"], "note": budget_note},
        "goals": {"score": round(goal_component, 1), "weight": weights["goals"], "note": goal_note},
        "recurring": {"score": round(recurring_component, 1), "weight": weights["recurring"], "note": recurring_note},
        "liquidity": {"score": round(liquidity_component, 1), "weight": weights["liquidity"], "note": liquidity_note},
    }
    score = round(sum(item["score"] * item["weight"] for item in components.values()), 1)
    rating = "strong" if score >= 80 else "steady" if score >= 60 else "needs attention" if score >= 40 else "at risk"
    advice = []
    if savings_component < 60:
        advice.append("Try to raise the share of monthly income you retain.")
    if budget_component < 60:
        advice.append("Review category limits before this month ends.")
    if recurring_component < 60:
        advice.append("Recurring commitments are high relative to recorded income.")
    if liquidity_component < 60:
        advice.append("Build a larger recorded cash cushion if possible.")
    if not advice:
        advice.append("Your recorded habits look balanced; keep reviewing them regularly.")
    return {
        "score": score,
        "rating": rating,
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "components": components,
        "advice": advice,
        "based_on_records": int(IncomeRecord.objects.filter(user=user).count() + ExpenseRecord.objects.filter(user=user).count()),
    }


def duplicate_expense_groups(user, days=90, window_days=3, limit=20):
    """Find likely duplicate expenses recorded close together on the same terms."""
    cutoff = timezone.localdate() - timedelta(days=days)
    records = (
        ExpenseRecord.objects.filter(user=user, date__gte=cutoff)
        .select_related("category")
        .order_by("merchant", "category_id", "amount", "date")
    )
    groups = []
    for record in records:
        merchant = record.merchant.strip().casefold()
        key = (merchant, record.category_id, record.amount)
        match = next(
            (
                group for group in groups
                if group["_key"] == key and abs((record.date - group["_latest_date"]).days) <= window_days
            ),
            None,
        )
        if match is None:
            match = {
                "_key": key,
                "_latest_date": record.date,
                "merchant": record.merchant.strip() or record.category.name,
                "category": record.category.name,
                "amount": float(record.amount),
                "record_ids": [],
                "dates": [],
                "potential_savings": 0.0,
            }
            groups.append(match)
        match["record_ids"].append(record.pk)
        match["dates"].append(record.date.isoformat())
        match["_latest_date"] = max(match["_latest_date"], record.date)
        match["potential_savings"] += float(record.amount)
    result = []
    for group in groups:
        result.append({
            "merchant": group["merchant"],
            "category": group["category"],
            "amount": group["amount"],
            "count": len(group["record_ids"]),
            "record_ids": group["record_ids"],
            "dates": group["dates"],
            "potential_savings": round(max(0.0, group["potential_savings"] - group["amount"]), 2),
        })
    return sorted(result, key=lambda item: (item["potential_savings"], item["count"]), reverse=True)[:limit]


def skip_recurring(payment):
    previous_last = payment.last_paid_date
    advance_recurring(payment)
    payment.last_paid_date = previous_last
    payment.save(update_fields=["last_paid_date", "updated_at"])
    return payment


def copy_budget_from_previous_month(user, month=None):
    target = (month or timezone.localdate()).replace(day=1)
    index = target.year * 12 + target.month - 1 - 1
    previous = date(index // 12, index % 12 + 1, 1)
    source = Budget.objects.filter(user=user, month=previous).first()
    if source is None:
        raise ValueError(f"No budget found for {previous.isoformat()}.")
    if Budget.objects.filter(user=user, month=target).exists():
        raise ValueError(f"A budget already exists for {target.isoformat()}.")
    with transaction.atomic():
        created = Budget.objects.create(
            user=user,
            name=source.name,
            month=target,
            total_limit=source.total_limit,
            alert_threshold=source.alert_threshold,
            notes=source.notes,
        )
        for allocation in source.budget_categories.select_related("category"):
            BudgetCategory.objects.create(budget=created, category=allocation.category, limit=allocation.limit)
    return created


def spending_anomalies(user, months=3, end_date=None, limit=10):
    end = end_date or timezone.localdate()
    current_start = end - timedelta(days=29)
    baseline_start = current_start - timedelta(days=30 * months)
    result = []
    for category in ExpenseCategory.objects.filter(user=user, is_active=True):
        current = expense_total(user, current_start, end, category_id=category.pk)
        baseline = money(expense_total(user, baseline_start, current_start - timedelta(days=1), category_id=category.pk) / months)
        if baseline <= 0 or current < baseline * 2:
            continue
        result.append({
            "category_id": category.pk,
            "category": category.name,
            "current_30_days": float(current),
            "baseline_average_30_days": float(baseline),
            "increase_percent": percent(current - baseline, baseline),
            "extra_spend": float(money(current - baseline)),
        })
    return sorted(result, key=lambda item: item["extra_spend"], reverse=True)[:limit]


def periodic_digest(user, days=7, end_date=None):
    end = end_date or timezone.localdate()
    start = end - timedelta(days=days - 1)
    income = income_total(user, start, end)
    expenses = expense_total(user, start, end)
    payments = list(upcoming_payments(user, days, end))
    goals = list(SavingsGoal.objects.filter(user=user, status="active"))
    return {
        "period_start": start.isoformat(),
        "period_end": end.isoformat(),
        "days": days,
        "income": float(income),
        "expenses": float(expenses),
        "net": float(money(income - expenses)),
        "savings_rate": percent(income - expenses, income),
        "top_categories": category_breakdown(user, start, end, limit=3),
        "upcoming_recurring_count": len(payments),
        "upcoming_recurring_amount": float(sum((payment.amount for payment in payments), ZERO)),
        "active_goal_count": len(goals),
        "spending_anomalies": spending_anomalies(user, months=3, end_date=end, limit=3),
    }
