from django.apps import apps
from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from .middleware import request_context
from .models import AuditLog, ExpenseCategory

DEFAULT_CATEGORIES = [
    ("Housing", "home", "#d4af37"),
    ("Food", "utensils", "#c9a227"),
    ("Transport", "car", "#9fb3c8"),
    ("Shopping", "shopping-bag", "#b38b2d"),
    ("Health", "heart-pulse", "#7fa99b"),
    ("Entertainment", "film", "#8c7ae6"),
    ("Education", "book-open", "#4f9d9d"),
    ("Travel", "plane", "#cf7f5b"),
    ("Other", "receipt", "#9aa0a6"),
]


@receiver(post_save, sender=get_user_model())
def seed_categories(sender, instance, created, **kwargs):
    if not created:
        return
    ExpenseCategory.objects.bulk_create([
        ExpenseCategory(user=instance, name=name, icon=icon, color=color)
        for name, icon, color in DEFAULT_CATEGORIES
    ])


def _request_details():
    request = request_context.get()
    if not request:
        return None, ""
    return getattr(request, "client_ip", None), request.META.get("HTTP_USER_AGENT", "")[:500]


def _audit(action, instance):
    if isinstance(instance, AuditLog):
        return
    if getattr(instance, "_fintrack_skip_audit", False):
        return
    user_id = getattr(instance, "user_id", None) or (instance.pk if hasattr(instance, "financial_profile") else None)
    ip, agent = _request_details()
    AuditLog.objects.create(
        user_id=user_id,
        action=action,
        model_name=instance.__class__.__name__,
        object_id=str(instance.pk) if instance.pk else "",
        details={"label": str(instance)[:180]},
        ip_address=ip,
        user_agent=agent,
    )


for model_name in (
    "IncomeRecord", "ExpenseRecord", "Budget", "BudgetCategory", "SavingsGoal",
    "SavingsContribution", "RecurringPayment", "FinancialInsight", "Report",
):
    model = apps.get_model("finance", model_name)
    post_save.connect(lambda sender, instance, created, **kw: _audit("create" if created else "update", instance), sender=model, weak=False, dispatch_uid=f"audit_create_{model_name}")
    post_delete.connect(lambda sender, instance, **kw: _audit("delete", instance), sender=model, weak=False, dispatch_uid=f"audit_delete_{model_name}")


@receiver(user_logged_in)
def audit_login(sender, request, user, **kwargs):
    ip, agent = _request_details()
    AuditLog.objects.create(user=user, action="login", model_name="User", object_id=str(user.pk), ip_address=ip, user_agent=agent)


@receiver(user_logged_out)
def audit_logout(sender, request, user, **kwargs):
    if user and user.is_authenticated:
        ip, agent = _request_details()
        AuditLog.objects.create(user=user, action="logout", model_name="User", object_id=str(user.pk), ip_address=ip, user_agent=agent)
