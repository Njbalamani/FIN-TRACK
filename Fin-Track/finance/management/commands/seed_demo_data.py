from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from finance.csvio import CSVImportError, import_expenses, import_income


class Command(BaseCommand):
    help = "Import the bundled synthetic sample CSV files for one existing user."

    def add_arguments(self, parser):
        parser.add_argument("--user", required=True, help="Username of the account receiving the demo records")
        parser.add_argument("--expenses", default="sample_data/sample_transactions.csv")
        parser.add_argument("--income", default="sample_data/sample_income.csv")

    def _resolve(self, value):
        path = Path(value)
        return path if path.is_absolute() else Path(settings.BASE_DIR) / path

    def _upload(self, path):
        if not path.is_file():
            raise CommandError(f"CSV file not found: {path}")
        return SimpleUploadedFile(path.name, path.read_bytes(), content_type="text/csv")

    def handle(self, *args, **options):
        user_model = get_user_model()
        try:
            user = user_model.objects.get(username=options["user"])
        except user_model.DoesNotExist as exc:
            raise CommandError(f"No user named '{options['user']}'. Create the account first.") from exc

        self.stdout.write(self.style.WARNING("Importing SYNTHETIC demo records only; these are not real financial activity."))
        income_file = self._upload(self._resolve(options["income"]))
        expense_file = self._upload(self._resolve(options["expenses"]))
        try:
            with transaction.atomic():
                income_count = import_income(user, income_file)
                expense_count = import_expenses(user, expense_file)
        except CSVImportError as exc:
            raise CommandError(f"Demo import rejected: {exc}") from exc

        self.stdout.write(self.style.SUCCESS(f"Imported {income_count} income and {expense_count} expense records for {user.username}."))
