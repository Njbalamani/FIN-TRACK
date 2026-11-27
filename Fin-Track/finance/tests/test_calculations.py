from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from finance.models import (
    Budget,
    BudgetCategory,
    ExpenseRecord,
    IncomeRecord,
    RecurringPayment,
    SavingsContribution,
    SavingsGoal,
)
from finance.services import (
    advance_recurring,
    balance,
    budget_utilization,
    expense_total,
    income_total,
    savings_projection,
    upcoming_payments,
)

User = get_user_model()
TODAY = timezone.localdate()


class BaseFinanceTest(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", email="alice@example.com", password="StrongPass123!")
        self.food = self.user.expense_categories.get(name="Food")
        self.transport = self.user.expense_categories.get(name="Transport")


class CalculationTests(BaseFinanceTest):
    def test_income_and_expense_totals_and_balance(self):
        IncomeRecord.objects.create(user=self.user, source="Salary", category="salary", amount=Decimal("3000.00"), date=TODAY)
        IncomeRecord.objects.create(user=self.user, source="Freelance", category="freelance", amount=Decimal("500.50"), date=TODAY)
        ExpenseRecord.objects.create(user=self.user, category=self.food, amount=Decimal("120.25"), date=TODAY)
        ExpenseRecord.objects.create(user=self.user, category=self.transport, amount=Decimal("80.00"), date=TODAY)

        self.assertEqual(income_total(self.user), Decimal("3500.50"))
        self.assertEqual(expense_total(self.user), Decimal("200.25"))
        self.assertEqual(balance(self.user), Decimal("3300.25"))

    def test_totals_are_date_scoped(self):
        IncomeRecord.objects.create(user=self.user, source="Salary", category="salary", amount=Decimal("1000"), date=TODAY)
        IncomeRecord.objects.create(user=self.user, source="Bonus", category="other", amount=Decimal("200"), date=TODAY - timedelta(days=40))
        self.assertEqual(income_total(self.user, TODAY, TODAY), Decimal("1000.00"))
        self.assertEqual(income_total(self.user), Decimal("1200.00"))

    def test_budget_tracking_and_threshold(self):
        budget = Budget.objects.create(user=self.user, month=TODAY, total_limit=Decimal("1000.00"), alert_threshold=Decimal("80.00"))
        BudgetCategory.objects.create(budget=budget, category=self.food, limit=Decimal("500.00"))
        ExpenseRecord.objects.create(user=self.user, category=self.food, amount=Decimal("300.00"), date=TODAY)
        ExpenseRecord.objects.create(user=self.user, category=self.transport, amount=Decimal("500.00"), date=TODAY)
        result = budget_utilization(budget)
        self.assertEqual(result["spent"], Decimal("800.00"))
        self.assertEqual(result["remaining"], Decimal("200.00"))
        self.assertEqual(result["utilization"], 80.0)
        self.assertTrue(result["is_over_threshold"])
        self.assertFalse(result["is_over_budget"])
        self.assertEqual(result["categories"][0]["spent"], Decimal("300.00"))

    def test_savings_progress_and_projection(self):
        goal = SavingsGoal.objects.create(user=self.user, name="Emergency fund", target_amount=Decimal("1000.00"), starting_amount=Decimal("100.00"))
        SavingsContribution.objects.create(user=self.user, goal=goal, amount=Decimal("200.00"), date=TODAY - timedelta(days=60))
        SavingsContribution.objects.create(user=self.user, goal=goal, amount=Decimal("300.00"), date=TODAY)
        self.assertEqual(goal.saved_amount, Decimal("600.00"))
        self.assertEqual(goal.progress_percentage, Decimal("60.00"))
        self.assertEqual(goal.remaining_amount, Decimal("400.00"))
        projection = savings_projection(goal)
        self.assertEqual(projection["saved"], Decimal("600.00"))
        self.assertTrue(projection["monthly_average"] > 0)
        self.assertIsNotNone(projection["estimated_completion_date"])

    def test_recurring_reminder_window_and_mark_paid(self):
        payment = RecurringPayment.objects.create(
            user=self.user, name="Cloud storage", amount=Decimal("12.00"),
            frequency="monthly", next_due_date=TODAY + timedelta(days=2), reminder_days=3,
        )
        self.assertEqual(list(upcoming_payments(self.user, 7)), [payment])
        original_due = payment.next_due_date
        advance_recurring(payment)
        payment.refresh_from_db()
        self.assertNotEqual(payment.next_due_date, original_due)
        self.assertEqual(payment.last_paid_date, TODAY)
