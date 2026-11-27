from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from finance.models import (
    AuditLog,
    Budget,
    ExpenseRecord,
    IncomeRecord,
    Notification,
    RecurringPayment,
    SavingsGoal,
)
from finance.tasks import check_budget_alerts, create_recurring_reminders

User = get_user_model()
TODAY = timezone.localdate()


class APIIsolationTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user(username="alice", email="alice@example.com", password="StrongPass123!")
        self.bob = User.objects.create_user(username="bob", email="bob@example.com", password="StrongPass123!")
        self.alice_category = self.alice.expense_categories.get(name="Food")
        self.bob_category = self.bob.expense_categories.get(name="Food")
        self.alice_client = APIClient()
        self.alice_client.force_authenticate(user=self.alice)
        self.bob_client = APIClient()
        self.bob_client.force_authenticate(user=self.bob)

    def _create_alice_records(self):
        income = IncomeRecord.objects.create(user=self.alice, source="Salary", category="salary", amount=Decimal("1000"), date=TODAY)
        expense = ExpenseRecord.objects.create(user=self.alice, category=self.alice_category, amount=Decimal("100"), date=TODAY)
        goal = SavingsGoal.objects.create(user=self.alice, name="Trip", target_amount=Decimal("500"))
        return income, expense, goal

    def test_anonymous_api_access_is_denied(self):
        self.assertIn(APIClient().get(reverse("api-dashboard")).status_code, (401, 403))

    def test_user_cannot_see_or_mutate_another_users_records(self):
        income, expense, goal = self._create_alice_records()
        self.assertEqual(self.alice_client.get(reverse("api-income-list")).data["count"], 1)
        self.assertEqual(self.bob_client.get(reverse("api-income-list")).data["count"], 0)
        self.assertEqual(self.bob_client.get(reverse("api-income-detail", args=[income.pk])).status_code, 404)
        self.assertEqual(self.bob_client.patch(reverse("api-expense-detail", args=[expense.pk]), {"amount": 1}).status_code, 404)
        self.assertEqual(self.bob_client.delete(reverse("api-expense-detail", args=[expense.pk])).status_code, 404)
        self.assertEqual(self.bob_client.get(reverse("api-goal-detail", args=[goal.pk])).status_code, 404)
        self.assertEqual(self.bob_client.get(reverse("api-audit-list")).data["count"], 0)

    def test_cross_user_foreign_keys_are_rejected(self):
        _, _, goal = self._create_alice_records()
        expense_response = self.bob_client.post(reverse("api-expense-list"), {
            "category": self.alice_category.pk, "amount": "10.00", "date": TODAY.isoformat(),
        }, format="json")
        self.assertEqual(expense_response.status_code, 400)
        contribution_response = self.bob_client.post(reverse("api-contribution-list"), {
            "goal": goal.pk, "amount": "10.00", "date": TODAY.isoformat(),
        }, format="json")
        self.assertEqual(contribution_response.status_code, 400)

    def test_dashboard_only_returns_own_data(self):
        self._create_alice_records()
        alice_data = self.alice_client.get(reverse("api-dashboard")).data
        bob_data = self.bob_client.get(reverse("api-dashboard")).data
        self.assertEqual(alice_data["total_income"], 1000.0)
        self.assertEqual(alice_data["total_expenses"], 100.0)
        self.assertEqual(bob_data["total_income"], 0.0)
        self.assertEqual(bob_data["total_expenses"], 0.0)

    def test_csv_import_endpoint_and_validation(self):
        valid = SimpleUploadedFile(
            "expenses.csv",
            f"date,amount,category,merchant\n{TODAY.isoformat()},20.00,Food,Cafe\n".encode(),
            content_type="text/csv",
        )
        response = self.alice_client.post(reverse("api-expense-import"), {"file": valid}, format="multipart")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["imported"], 1)
        invalid = SimpleUploadedFile("invalid.csv", b"date,amount\n2026-01-01,10\n", content_type="text/csv")
        response = self.alice_client.post(reverse("api-expense-import"), {"file": invalid}, format="multipart")
        self.assertEqual(response.status_code, 400)

    def test_audit_log_records_are_created_and_isolated(self):
        self.alice_client.post(reverse("api-income-list"), {
            "source": "Salary", "category": "salary", "amount": "100.00", "date": TODAY.isoformat(),
        }, format="json")
        self.assertTrue(AuditLog.objects.filter(user=self.alice).exists())
        self.assertFalse(AuditLog.objects.filter(user=self.bob).exists())


class ReminderTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="reminder", email="reminder@example.com", password="StrongPass123!")

    def test_recurring_reminder_is_created_once(self):
        payment = RecurringPayment.objects.create(
            user=self.user, name="Internet", amount=Decimal("40.00"), frequency="monthly",
            next_due_date=TODAY + timedelta(days=2), reminder_days=5,
        )
        self.assertEqual(create_recurring_reminders(), 1)
        self.assertEqual(create_recurring_reminders(), 0)
        self.assertEqual(Notification.objects.filter(user=self.user, notification_type="recurring", related_data__payment_id=payment.pk).count(), 1)

    def test_budget_alert_task_creates_notification_once(self):
        Budget.objects.create(user=self.user, month=TODAY, total_limit=Decimal("100.00"), alert_threshold=Decimal("80.00"))
        ExpenseRecord.objects.create(user=self.user, category=self.user.expense_categories.get(name="Food"), amount=Decimal("90.00"), date=TODAY)
        self.assertEqual(check_budget_alerts(), 1)
        self.assertEqual(check_budget_alerts(), 0)
        self.assertEqual(Notification.objects.filter(user=self.user, notification_type="budget").count(), 1)
