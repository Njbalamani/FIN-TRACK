from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from finance.tasks import check_budget_alerts, create_recurring_reminders, generate_insights_task


class Command(BaseCommand):
    help = "Run reminder, budget alert and optional insight jobs synchronously without Celery."

    def add_arguments(self, parser):
        parser.add_argument("--insights", action="store_true", help="Also refresh insights for opted-in users")

    def handle(self, *args, **options):
        reminders = create_recurring_reminders()
        alerts = check_budget_alerts()
        self.stdout.write(self.style.SUCCESS(f"Created {reminders} recurring reminder(s) and {alerts} budget alert(s)."))
        if options["insights"]:
            user_model = get_user_model()
            count = 0
            for user in user_model.objects.filter(financial_profile__insights_enabled=True):
                count += generate_insights_task(user.pk)
            self.stdout.write(self.style.SUCCESS(f"Refreshed insights for {count} insight item(s)."))
