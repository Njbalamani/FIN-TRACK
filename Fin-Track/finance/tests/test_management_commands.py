from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from finance.models import Budget, ExpenseRecord, IncomeRecord, Notification, RecurringPayment

User = get_user_model()
TODAY = timezone.localdate()


class ManagementCommandTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="commands", email="commands@example.com", password="StrongPass123!")

    def test_seed_demo_data_imports_only_for_named_user(self):
        with TemporaryDirectory() as directory:
            income_path = Path(directory) / "income.csv"
            expense_path = Path(directory) / "expenses.csv"
            income_path.write_text("date,amount,source,category,description\n2026-01-05,1200,Salary,salary,Demo salary\n", encoding="utf-8")
            expense_path.write_text("date,amount,category,merchant,description,payment_method\n2026-01-06,30,Food,Demo cafe,Lunch,card\n", encoding="utf-8")
            call_command("seed_demo_data", user="commands", income=str(income_path), expenses=str(expense_path), verbosity=0)
        self.assertEqual(IncomeRecord.objects.filter(user=self.user).count(), 1)
        self.assertEqual(ExpenseRecord.objects.filter(user=self.user).count(), 1)

    def test_run_daily_jobs_creates_reminders_and_alerts(self):
        RecurringPayment.objects.create(
            user=self.user, name="Internet", amount=Decimal("40.00"), frequency="monthly",
            next_due_date=TODAY + timedelta(days=1), reminder_days=3,
        )
        Budget.objects.create(user=self.user, month=TODAY, total_limit=Decimal("100.00"), alert_threshold=Decimal("80.00"))
        ExpenseRecord.objects.create(
            user=self.user,
            category=self.user.expense_categories.get(name="Food"),
            amount=Decimal("90.00"), date=TODAY,
        )
        call_command("run_daily_jobs", verbosity=0)
        self.assertEqual(Notification.objects.filter(user=self.user, notification_type="recurring").count(), 1)
        self.assertEqual(Notification.objects.filter(user=self.user, notification_type="budget").count(), 1)
