from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from finance.models import AuditLog, ExpenseRecord, FinancialInsight, Notification, Report

User = get_user_model()
TODAY = timezone.localdate()


class ImportPreviewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="preview", email="preview@example.com", password="StrongPass123!")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_expense_preview_validates_and_does_not_write(self):
        upload = SimpleUploadedFile(
            "expenses.csv",
            b"date,amount,category,merchant,description,payment_method\n2026-01-05,25.50,New Cafe,Cafe,Lunch,card\n",
            content_type="text/csv",
        )
        response = self.client.post(reverse("api-expense-import-preview"), {"file": upload}, format="multipart")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["row_count"], 1)
        self.assertEqual(response.data["new_categories"], ["New Cafe"])
        self.assertTrue(response.data["rows"][0]["creates_category"])
        self.assertFalse(ExpenseRecord.objects.filter(user=self.user).exists())
        self.assertFalse(self.user.expense_categories.filter(name="New Cafe").exists())

    def test_invalid_preview_is_rejected(self):
        upload = SimpleUploadedFile("bad.csv", b"date,amount,category\nnot-a-date,abc,Food\n", content_type="text/csv")
        response = self.client.post(reverse("api-expense-import-preview"), {"file": upload}, format="multipart")
        self.assertEqual(response.status_code, 400)

    def test_income_preview_normalizes_category(self):
        upload = SimpleUploadedFile(
            "income.csv", b"date,amount,source,category\n2026-01-05,1000,Bonus,unknown\n", content_type="text/csv"
        )
        response = self.client.post(reverse("api-income-import-preview"), {"file": upload}, format="multipart")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["rows"][0]["category"], "other")


class FilterValidationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="filters", email="filters@example.com", password="StrongPass123!")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.category = self.user.expense_categories.get(name="Food")
        ExpenseRecord.objects.create(user=self.user, category=self.category, amount=Decimal("10.00"), date=TODAY)

    def test_invalid_query_parameters_return_400(self):
        self.assertEqual(self.client.get("/api/expenses/?date_from=nope").status_code, 400)
        self.assertEqual(self.client.get("/api/expenses/?min_amount=20&max_amount=10").status_code, 400)
        self.assertEqual(self.client.get("/api/expenses/?payment_method=unknown").status_code, 400)
        self.assertEqual(self.client.get("/api/incomes/?is_recurring=maybe").status_code, 400)

    def test_valid_filters_return_matching_records(self):
        response = self.client.get(f"/api/expenses/?min_amount=5&max_amount=15&payment_method=card&category={self.category.pk}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)


class InsightActionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="insights", email="insights@example.com", password="StrongPass123!")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.first = FinancialInsight.objects.create(
            user=self.user, insight_type="budget_health", title="One", description="One",
        )
        self.second = FinancialInsight.objects.create(
            user=self.user, insight_type="forecast", title="Two", description="Two",
        )

    def test_read_unread_bulk_and_delete_flow(self):
        self.assertEqual(self.client.post(reverse("api-insight-read-all")).data["updated"], 2)
        self.assertEqual(self.client.post(reverse("api-insight-unread", args=[self.first.pk])).status_code, 200)
        self.assertFalse(FinancialInsight.objects.get(pk=self.first.pk).is_read)
        self.assertEqual(self.client.delete(reverse("api-insight-delete-read")).data["deleted"], 1)
        self.assertEqual(FinancialInsight.objects.filter(user=self.user).count(), 1)


class CleanupCommandTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="cleanup", email="cleanup@example.com", password="StrongPass123!")
        self.old = timezone.now() - timedelta(days=400)
        AuditLog.objects.create(user=self.user, action="create", model_name="IncomeRecord")
        Notification.objects.create(user=self.user, title="Old", message="Old", is_read=True)
        Report.objects.create(
            user=self.user, report_type="monthly", file_format="pdf", period_start=TODAY, period_end=TODAY
        )
        AuditLog.objects.filter(user=self.user).update(created_at=self.old)
        Notification.objects.filter(user=self.user).update(created_at=self.old)
        Report.objects.filter(user=self.user).update(generated_at=self.old)

    def test_dry_run_then_cleanup(self):
        cutoff = timezone.now() - timedelta(days=365)
        old_audit_count = AuditLog.objects.filter(created_at__lt=cutoff).count()
        self.assertGreater(old_audit_count, 0)
        output = StringIO()
        call_command("cleanup_old_data", dry_run=True, verbosity=0, stdout=output)
        self.assertIn("Dry run", output.getvalue())
        self.assertEqual(AuditLog.objects.filter(created_at__lt=cutoff).count(), old_audit_count)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(Report.objects.count(), 1)
        call_command("cleanup_old_data", verbosity=0, stdout=StringIO())
        self.assertEqual(AuditLog.objects.filter(created_at__lt=cutoff).count(), 0)
        self.assertEqual(Notification.objects.count(), 0)
        self.assertEqual(Report.objects.count(), 0)
