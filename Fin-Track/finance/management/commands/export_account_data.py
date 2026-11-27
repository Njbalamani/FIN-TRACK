import json
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from finance.export_data import build_account_export


class Command(BaseCommand):
    help = "Export one user's own records to a JSON file or stdout."

    def add_arguments(self, parser):
        parser.add_argument("--user", required=True)
        parser.add_argument("--output", default="-", help="File path, or '-' for stdout")

    def handle(self, *args, **options):
        user_model = get_user_model()
        try:
            user = user_model.objects.get(username=options["user"])
        except user_model.DoesNotExist as exc:
            raise CommandError(f"No user named '{options['user']}'.") from exc
        payload = build_account_export(user)
        text = json.dumps(payload, indent=2, ensure_ascii=False)
        if options["output"] == "-":
            self.stdout.write(text)
            return
        target = Path(options["output"])
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(f"Exported {user.username}'s records to {target}."))
