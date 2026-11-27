from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from finance.models import AuditLog, Notification, Report


class Command(BaseCommand):
    help = "Delete old read notifications, audit entries and reports with an optional dry run."

    def add_arguments(self, parser):
        parser.add_argument("--audit-days", type=int, default=365)
        parser.add_argument("--notification-days", type=int, default=90)
        parser.add_argument("--report-days", type=int, default=365)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, **options):
        for name in ("audit_days", "notification_days", "report_days"):
            if options[name] <= 0:
                raise CommandError(f"--{name.replace('_', '-')} must be greater than zero.")
        now = timezone.now()
        audit = AuditLog.objects.filter(created_at__lt=now - timedelta(days=options["audit_days"]))
        notifications = Notification.objects.filter(
            created_at__lt=now - timedelta(days=options["notification_days"]), is_read=True
        )
        reports = Report.objects.filter(generated_at__lt=now - timedelta(days=options["report_days"]))
        counts = (audit.count(), notifications.count(), reports.count())
        if options["dry_run"]:
            self.stdout.write(
                self.style.WARNING(
                    f"Dry run: {counts[0]} audit log(s), {counts[1]} read notification(s) and {counts[2]} report(s) would be deleted."
                )
            )
            return
        with transaction.atomic():
            for report in reports:
                if report.file:
                    report.file.delete(save=False)
            audit.delete()
            notifications.delete()
            reports.delete()
        self.stdout.write(
            self.style.SUCCESS(
                f"Deleted {counts[0]} audit log(s), {counts[1]} read notification(s) and {counts[2]} report(s)."
            )
        )
