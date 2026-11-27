from django.core.mail import send_mail
from django.core.management.base import BaseCommand

from accounts.models import FinancialProfile
from finance.services import periodic_digest


class Command(BaseCommand):
    help = "Send digest emails to users who opted into email reminders."

    def add_arguments(self, parser):
        parser.add_argument("--period", choices=["week", "month"], default="week")
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        days = 7 if options["period"] == "week" else 30
        profiles = FinancialProfile.objects.filter(email_reminders=True).select_related("user")
        sent = 0
        skipped = 0
        for profile in profiles:
            user = profile.user
            if not user.email:
                skipped += 1
                continue
            digest = periodic_digest(user, days=days)
            subject = f"FinTrack Pro {options['period']}ly digest"
            message = (
                f"Income: {digest['income']:.2f}\n"
                f"Expenses: {digest['expenses']:.2f}\n"
                f"Net: {digest['net']:.2f}\n"
                f"Savings rate: {digest['savings_rate']:.1f}%\n"
                f"Upcoming recurring: {digest['upcoming_recurring_count']} item(s)\n\n"
                "This is an estimate based only on your own records, not guaranteed financial advice."
            )
            if not options["dry_run"]:
                send_mail(subject, message, None, [user.email], fail_silently=True)
            sent += 1
        self.stdout.write(
            self.style.SUCCESS(
                f"{'Would send' if options['dry_run'] else 'Sent'} {sent} {options['period']}ly digest(s); skipped {skipped}."
            )
        )
