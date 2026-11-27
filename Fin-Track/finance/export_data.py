import json

from django.contrib.auth import get_user_model
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone

from accounts.models import FinancialProfile

from .models import (
    AuditLog,
    Budget,
    ExpenseCategory,
    ExpenseRecord,
    FinancialInsight,
    IncomeRecord,
    Notification,
    RecurringPayment,
    Report,
    SavingsContribution,
    SavingsGoal,
)
from .serializers import (
    AuditLogSerializer,
    BudgetSerializer,
    ExpenseCategorySerializer,
    ExpenseRecordSerializer,
    FinancialInsightSerializer,
    FinancialProfileSerializer,
    IncomeRecordSerializer,
    NotificationSerializer,
    RecurringPaymentSerializer,
    ReportSerializer,
    SavingsContributionSerializer,
    SavingsGoalSerializer,
)


def _serialize(queryset, serializer_class):
    return serializer_class(queryset, many=True).data


def build_account_export(user):
    profile, _ = FinancialProfile.objects.get_or_create(user=user)
    payload = {
        "export_version": 1,
        "generated_at": timezone.now().isoformat(),
        "account": {
            "id": user.pk,
            "username": user.username,
            "email": user.email,
            "display_name": user.display_name,
            "date_joined": user.date_joined.isoformat(),
        },
        "profile": FinancialProfileSerializer(profile).data,
        "expense_categories": _serialize(
            ExpenseCategory.objects.filter(user=user), ExpenseCategorySerializer
        ),
        "income_records": _serialize(IncomeRecord.objects.filter(user=user), IncomeRecordSerializer),
        "expense_records": _serialize(ExpenseRecord.objects.filter(user=user), ExpenseRecordSerializer),
        "budgets": _serialize(Budget.objects.filter(user=user), BudgetSerializer),
        "savings_goals": _serialize(SavingsGoal.objects.filter(user=user), SavingsGoalSerializer),
        "savings_contributions": _serialize(
            SavingsContribution.objects.filter(user=user), SavingsContributionSerializer
        ),
        "recurring_payments": _serialize(
            RecurringPayment.objects.filter(user=user), RecurringPaymentSerializer
        ),
        "insights": _serialize(FinancialInsight.objects.filter(user=user), FinancialInsightSerializer),
        "reports": _serialize(Report.objects.filter(user=user), ReportSerializer),
        "notifications": _serialize(Notification.objects.filter(user=user), NotificationSerializer),
        "audit_logs": _serialize(AuditLog.objects.filter(user=user), AuditLogSerializer),
        "notice": "This export contains only records attached to your own account. Passwords and tokens are never included.",
    }
    return json.loads(json.dumps(payload, cls=DjangoJSONEncoder))


def export_for_username(username):
    user = get_user_model().objects.get(username=username)
    return build_account_export(user)
