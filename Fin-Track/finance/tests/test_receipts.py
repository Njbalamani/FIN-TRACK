import shutil
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from finance.models import ExpenseRecord, ReceiptAttachment

User = get_user_model()
TEMP_MEDIA = tempfile.mkdtemp(prefix="fintrack-receipts-")


@override_settings(MEDIA_ROOT=TEMP_MEDIA)
class ReceiptAPITests(TestCase):
    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TEMP_MEDIA, ignore_errors=True)
        super().tearDownClass()

    def setUp(self):
        self.user = User.objects.create_user(username="receipts", email="receipts@example.com", password="StrongPass123!")
        self.other = User.objects.create_user(
            username="other-receipts", email="other-receipts@example.com", password="StrongPass123!",
        )
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.expense = ExpenseRecord.objects.create(
            user=self.user,
            category=self.user.expense_categories.get(name="Food"),
            merchant="Cafe",
            amount="12.50",
            date=timezone.localdate(),
        )

    def _pdf(self, name="receipt.pdf", content=b"%PDF-1.4 receipt"):
        return SimpleUploadedFile(name, content, content_type="application/pdf")

    def test_upload_list_download_and_delete_own_receipt(self):
        uploaded = self._pdf("../../statement.pdf")
        response = self.client.post(
            reverse("api-receipt-list"),
            {"file": uploaded, "expense": self.expense.pk},
            format="multipart",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["original_name"], "statement.pdf")
        self.assertEqual(response.data["content_type"], "application/pdf")
        self.assertEqual(len(response.data["checksum"]), 64)
        self.assertTrue(response.data["download_url"])

        listed = self.client.get(reverse("api-receipt-list"))
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.data), 1)
        stored_path = Path(ReceiptAttachment.objects.get(pk=response.data["id"]).file.path)
        self.assertTrue(stored_path.exists())

        download = self.client.get(reverse("api-receipt-download", args=[response.data["id"]]))
        self.assertEqual(download.status_code, 200)
        self.assertEqual(b"".join(download.streaming_content), b"%PDF-1.4 receipt")
        self.assertIn("statement.pdf", download.headers["Content-Disposition"])

        deleted = self.client.delete(reverse("api-receipt-download", args=[response.data["id"]]))
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(stored_path.exists())
        self.assertEqual(ReceiptAttachment.objects.count(), 0)

    def test_upload_rejects_invalid_type_duplicate_size_and_foreign_expense(self):
        invalid = self.client.post(
            reverse("api-receipt-list"),
            {"file": SimpleUploadedFile("note.txt", b"hello", content_type="text/plain")},
            format="multipart",
        )
        self.assertEqual(invalid.status_code, 400)

        first = self.client.post(
            reverse("api-receipt-list"), {"file": self._pdf()}, format="multipart",
        )
        self.assertEqual(first.status_code, 201, first.data)

        duplicate = self.client.post(
            reverse("api-receipt-list"), {"file": self._pdf("copy.pdf")}, format="multipart",
        )
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(list(duplicate.data), ["file"])

        oversized = self.client.post(
            reverse("api-receipt-list"),
            {"file": self._pdf("large.pdf", b"x" * (ReceiptAttachment.MAX_UPLOAD_BYTES + 1))},
            format="multipart",
        )
        self.assertEqual(oversized.status_code, 400)

        foreign_expense = ExpenseRecord.objects.create(
            user=self.other,
            category=self.other.expense_categories.get(name="Food"),
            merchant="Other cafe",
            amount="5.00",
            date=timezone.localdate(),
        )
        foreign = self.client.post(
            reverse("api-receipt-list"),
            {"file": self._pdf("unique.pdf", b"%PDF-1.4 unique"), "expense": foreign_expense.pk},
            format="multipart",
        )
        self.assertEqual(foreign.status_code, 400)
        self.assertEqual(list(foreign.data), ["expense"])

    def test_receipts_are_isolated_between_users(self):
        receipt = ReceiptAttachment.objects.create(
            user=self.other,
            file=self._pdf("other.pdf"),
            original_name="other.pdf",
            content_type="application/pdf",
            size=16,
            checksum="a" * 64,
        )
        detail = reverse("api-receipt-download", args=[receipt.pk])
        self.assertEqual(self.client.get(detail).status_code, 404)
        self.assertEqual(self.client.delete(detail).status_code, 404)
        self.assertEqual(len(self.client.get(reverse("api-receipt-list")).data), 0)
