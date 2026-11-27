import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.authtoken.models import Token

from finance.models import ReceiptAttachment

User = get_user_model()
TEMP_MEDIA = tempfile.mkdtemp(prefix="fintrack-pages-")


class PageRenderingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="viewer", email="viewer@example.com", password="StrongPass123!")
        self.client.force_login(self.user)

    def test_authenticated_pages_render(self):
        for name in (
            "dashboard", "income", "expenses", "budgets", "goals", "recurring",
            "insights", "reports", "notifications", "audit", "profile", "account_settings", "password_change", "health",
            "digest", "anomalies", "receipts", "api_tokens",
        ):
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)

    def test_dashboard_renders_live_values(self):
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "dashboard-summary")
        self.assertContains(response, "Estimates are not guaranteed financial advice.")


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class ProfessionalWorkflowPagesTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.user = User.objects.create_user(
            username="professional", email="professional@example.com", password="StrongPass123!",
        )
        self.client.force_login(self.user)

    def test_digest_page_toggle_and_invalid_period_fallback(self):
        monthly = self.client.get(reverse("digest") + "?period=month")
        self.assertEqual(monthly.status_code, 200)
        self.assertContains(monthly, "Last 30 days")
        self.assertContains(monthly, "Reporting window")

        fallback = self.client.get(reverse("digest") + "?period=invalid")
        self.assertEqual(fallback.status_code, 200)
        self.assertContains(fallback, "Last 7 days")

    def test_receipt_page_upload_and_delete(self):
        uploaded = SimpleUploadedFile("page-receipt.pdf", b"%PDF-1.4 page", content_type="application/pdf")
        created = self.client.post(
            reverse("receipts"), {"action": "upload", "file": uploaded}, follow=True,
        )
        self.assertEqual(created.status_code, 200)
        self.assertContains(created, "page-receipt.pdf")
        self.assertEqual(ReceiptAttachment.objects.filter(user=self.user).count(), 1)

        receipt = ReceiptAttachment.objects.get(user=self.user)
        deleted = self.client.post(
            reverse("receipts"), {"action": "delete", "receipt_id": receipt.pk}, follow=True,
        )
        self.assertEqual(deleted.status_code, 200)
        self.assertContains(deleted, "Receipt deleted")
        self.assertEqual(ReceiptAttachment.objects.count(), 0)

    def test_api_token_page_create_and_revoke(self):
        created = self.client.post(reverse("api_tokens"), {"action": "create"}, follow=True)
        self.assertEqual(created.status_code, 200)
        token = Token.objects.get(user=self.user)
        self.assertContains(created, token.key[:4])

        revoked = self.client.post(reverse("api_tokens"), {"action": "revoke"}, follow=True)
        self.assertEqual(revoked.status_code, 200)
        self.assertContains(revoked, "Revoked 1 API token")
        self.assertFalse(Token.objects.filter(user=self.user).exists())
