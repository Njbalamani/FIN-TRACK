import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from finance.insights import DISCLAIMER
from finance.models import (
    Budget,
    ExpenseCategory,
    ExpenseRecord,
    IncomeRecord,
    Notification,
    RecurringPayment,
    SavingsGoal,
)

User = get_user_model()
TODAY = timezone.localdate()


class PlatformEndpointTests(TestCase):
    def test_liveness_and_readiness_are_public_with_security_headers(self):
        client = APIClient()
        for url in ("/health/", "/health/ready/", "/api/v1/health/"):
            response = client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertEqual(response.json()["status"], "ok")
            self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(response.headers["Referrer-Policy"], "strict-origin-when-cross-origin")
            self.assertTrue(response.headers["X-Request-ID"])


class FinancialHealthTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="health", email="health@example.com", password="StrongPass123!")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_health_score_uses_only_authenticated_user_records(self):
        IncomeRecord.objects.create(user=self.user, source="Salary", amount=Decimal("2000.00"), date=TODAY)
        ExpenseRecord.objects.create(
            user=self.user, category=self.user.expense_categories.get(name="Food"),
            merchant="Market", amount=Decimal("1000.00"), date=TODAY,
        )
        Budget.objects.create(user=self.user, month=TODAY, total_limit=Decimal("2500.00"))
        SavingsGoal.objects.create(user=self.user, name="Fund", target_amount=Decimal("4000.00"), starting_amount=Decimal("1000.00"))
        RecurringPayment.objects.create(
            user=self.user, name="Internet", amount=Decimal("50.00"),
            frequency="monthly", next_due_date=TODAY + timedelta(days=2),
        )
        response = self.client.get(reverse("api-financial-health"))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertGreaterEqual(response.data["score"], 0)
        self.assertLessEqual(response.data["score"], 100)
        self.assertEqual(
            set(response.data["components"]),
            {"savings", "budget", "goals", "recurring", "liquidity"},
        )
        self.assertEqual(response.data["notice"], DISCLAIMER)

    def test_duplicate_expenses_are_detected_and_review_value_calculated(self):
        category = ExpenseCategory.objects.get(user=self.user, name="Food")
        ExpenseRecord.objects.create(user=self.user, category=category, merchant="Cafe", amount=Decimal("15.00"), date=TODAY)
        ExpenseRecord.objects.create(
            user=self.user, category=category, merchant="cafe", amount=Decimal("15.00"),
            date=TODAY + timedelta(days=1),
        )
        response = self.client.get(reverse("api-expense-duplicates"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["groups"][0]["count"], 2)
        self.assertEqual(response.data["groups"][0]["potential_savings"], 15.0)

    def test_account_export_contains_own_records_and_no_credentials(self):
        IncomeRecord.objects.create(user=self.user, source="Salary", amount=Decimal("2000.00"), date=TODAY)
        response = self.client.get(reverse("api-account-export"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["account"]["username"], "health")
        self.assertEqual(len(response.data["income_records"]), 1)
        self.assertNotIn("password", response.data["account"])
        payload_without_notice = {key: value for key, value in response.data.items() if key != "notice"}
        self.assertNotIn("password", json.dumps(payload_without_notice).lower())
        with TemporaryDirectory() as directory:
            target = Path(directory) / "export.json"
            call_command("export_account_data", user="health", output=str(target), verbosity=0)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["account"]["username"], "health")


class NotificationBulkTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alerts", email="alerts@example.com", password="StrongPass123!")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.first = Notification.objects.create(user=self.user, notification_type="system", title="One", message="One")
        self.second = Notification.objects.create(user=self.user, notification_type="system", title="Two", message="Two")

    def test_bulk_read_unread_and_delete_flow(self):
        marked = self.client.post(reverse("api-notification-read-all"))
        self.assertEqual(marked.data["updated"], 2)
        unread = self.client.post(reverse("api-notification-unread-all"))
        self.assertEqual(unread.data["updated"], 2)
        self.client.post(reverse("api-notification-read-all"))
        deleted = self.client.delete(reverse("api-notification-delete-read"))
        self.assertEqual(deleted.data["deleted"], 2)
        self.assertEqual(Notification.objects.filter(user=self.user).count(), 0)


class HealthPageTests(TestCase):
    def test_health_page_renders(self):
        user = User.objects.create_user(username="viewer", email="viewer@example.com", password="StrongPass123!")
        self.client.force_login(user)
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Your financial health score")
