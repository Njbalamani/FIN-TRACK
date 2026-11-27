from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone

from finance.csvio import CSVImportError, import_expenses, import_income
from finance.models import ExpenseRecord, IncomeRecord

User = get_user_model()
TODAY = timezone.localdate()


class CSVImportTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="importer", email="importer@example.com", password="StrongPass123!")

    def upload(self, name, content):
        return SimpleUploadedFile(name, content.encode("utf-8"), content_type="text/csv")

    def test_valid_expense_csv_import(self):
        csv_text = (
            "date,amount,category,merchant,description,payment_method\n"
            f"{TODAY.isoformat()},45.50,Food,Local cafe,Lunch,card\n"
            f"{TODAY.isoformat()},12.00,Transport,Taxi,Airport trip,cash\n"
        )
        count = import_expenses(self.user, self.upload("expenses.csv", csv_text))
        self.assertEqual(count, 2)
        self.assertEqual(ExpenseRecord.objects.filter(user=self.user).count(), 2)
        self.assertEqual(ExpenseRecord.objects.filter(user=self.user, category__name="Food").first().amount, 45.50)

    def test_valid_income_csv_import(self):
        csv_text = (
            "date,amount,source,category,description\n"
            f"{TODAY.isoformat()},2500,Salary,salary,Monthly salary\n"
        )
        count = import_income(self.user, self.upload("income.csv", csv_text))
        self.assertEqual(count, 1)
        self.assertEqual(IncomeRecord.objects.filter(user=self.user).first().amount, 2500)

    def test_rejects_missing_columns_and_invalid_amount(self):
        with self.assertRaises(CSVImportError):
            import_expenses(self.user, self.upload("bad.csv", "date,amount\n2026-01-01,10\n"))
        with self.assertRaises(CSVImportError):
            import_expenses(self.user, self.upload("bad.csv", f"date,amount,category\n{TODAY.isoformat()},-10,Food\n"))
        with self.assertRaises(CSVImportError):
            import_expenses(self.user, self.upload("bad.csv", "date,amount,category\nnot-a-date,10,Food\n"))
        self.assertEqual(ExpenseRecord.objects.filter(user=self.user).count(), 0)

    def test_rejects_non_csv_extension(self):
        with self.assertRaises(CSVImportError):
            import_expenses(self.user, self.upload("data.txt", "date,amount,category\n"))
