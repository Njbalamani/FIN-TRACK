from datetime import timedelta

from celery import shared_task
from django.core.mail import send_mail
from django.utils import timezone

from .insights import generate_insights
from .models import Budget, Notification, RecurringPayment
from .services import budget_utilization


@shared_task
def generate_insights_task(user_id):
    from django.contrib.auth import get_user_model
    user = get_user_model().objects.get(pk=user_id)
    return len(generate_insights(user))


@shared_task
def create_recurring_reminders():
    today = timezone.localdate()
    created = 0
    for payment in RecurringPayment.objects.filter(status="active").select_related("user", "user__financial_profile"):
        due_in = (payment.next_due_date - today).days
        if not 0 <= due_in <= payment.reminder_days:
            continue
        exists = Notification.objects.filter(
            user=payment.user,
            notification_type="recurring",
            related_data__payment_id=payment.pk,
            due_date=payment.next_due_date,
        ).exists()
        if exists:
            continue
        Notification.objects.create(
            user=payment.user,
            notification_type="recurring",
            title=f"Upcoming payment: {payment.name}",
            message=f"{payment.name} is due on {payment.next_due_date.isoformat()} for {payment.amount}.",
            due_date=payment.next_due_date,
            related_data={"payment_id": payment.pk},
        )
        created += 1
        profile = getattr(payment.user, "financial_profile", None)
        if profile and profile.email_reminders and payment.user.email:
            send_mail(
                f"FinTrack Pro reminder: {payment.name}",
                f"This is a reminder for {payment.name}, due {payment.next_due_date.isoformat()}.",
                None,
                [payment.user.email],
                fail_silently=True,
            )
    return created


@shared_task
def check_budget_alerts():
    today = timezone.localdate()
    created = 0
    for budget in Budget.objects.filter(month=today.replace(day=1)).select_related("user"):
        usage = budget_utilization(budget)
        if not usage["is_over_threshold"]:
            continue
        key = "over_budget" if usage["is_over_budget"] else "threshold"
        exists = Notification.objects.filter(
            user=budget.user,
            notification_type="budget",
            related_data__budget_id=budget.pk,
            related_data__key=key,
            related_data__month=budget.month.isoformat(),
        ).exists()
        if exists:
            continue
        Notification.objects.create(
            user=budget.user,
            notification_type="budget",
            title="Budget alert" if key == "threshold" else "Budget exceeded",
            message=f"Monthly spending is {usage['utilization']}% of the {budget.total_limit} limit.",
            related_data={"budget_id": budget.pk, "key": key, "month": budget.month.isoformat()},
        )
        created += 1
    return created


@shared_task
def refresh_weekly_insights():
    from django.contrib.auth import get_user_model
    return [generate_insights_task(user.pk) for user in get_user_model().objects.filter(financial_profile__insights_enabled=True)]


def upcoming_window():
    return timezone.localdate() + timedelta(days=7)
