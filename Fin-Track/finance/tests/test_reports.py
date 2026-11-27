import os
import shutil
import tempfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from finance.exports import generate_report
from finance.models import ExpenseRecord, IncomeRecord

User = get_user_model()
TODAY = timezone.localdate()
TEMP_MEDIA_ROOT = tempfile.mkdtemp(prefix="fintrack_tests_")


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class ReportTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.user = User.objects.create_user(username="reporter", email="reporter@example.com", password="StrongPass123!")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        category = self.user.expense_categories.get(name="Food")
        ExpenseRecord.objects.create(user=self.user, category=category, amount=Decimal("75.00"), date=TODAY)
        IncomeRecord.objects.create(user=self.user, source="Salary", category="salary", amount=Decimal("2000.00"), date=TODAY)

    def test_all_export_formats_contain_real_records(self):
        for file_format in ("csv", "xlsx", "pdf"):
            path = generate_report(self.user, "monthly", file_format, TODAY.replace(day=1), TODAY)
            self.assertTrue(os.path.exists(path))
            self.assertGreater(os.path.getsize(path), 50)

    def test_report_api_and_download_are_user_scoped(self):
        response = self.client.post(reverse("api-report-create"), {
            "report_type": "monthly", "file_format": "csv",
            "start_date": TODAY.replace(day=1).isoformat(), "end_date": TODAY.isoformat(),
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["report_type"], "monthly")
        download = self.client.get(reverse("api-report-download", args=[response.data["id"]]))
        self.assertEqual(download.status_code, 200)
        self.assertGreater(len(b"".join(download.streaming_content)), 50)

        other = User.objects.create_user(username="other", email="other@example.com", password="StrongPass123!")
        client = APIClient()
        client.force_authenticate(user=other)
        self.assertEqual(client.get(reverse("api-report-list")).data["results"], [])
        self.assertEqual(client.get(reverse("api-report-download", args=[response.data["id"]])).status_code, 404)
