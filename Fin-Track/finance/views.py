from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import Http404
from django.shortcuts import redirect
from django.views.generic import TemplateView
from rest_framework.authtoken.models import Token

from .models import ReceiptAttachment
from .receipts import ReceiptUploadError, delete_receipt, save_receipt
from .services import (
    dashboard_summary,
    duplicate_expense_groups,
    financial_health_score,
    periodic_digest,
    spending_anomalies,
)


def _masked_key(key):
    return f"{key[:4]}...{key[-4:]}"


class DashboardView(LoginRequiredMixin, TemplateView):
    template_name = "finance/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["summary"] = dashboard_summary(self.request.user)
        return context


class IncomeView(LoginRequiredMixin, TemplateView):
    template_name = "finance/income.html"


class ExpensesView(LoginRequiredMixin, TemplateView):
    template_name = "finance/expenses.html"


class BudgetsView(LoginRequiredMixin, TemplateView):
    template_name = "finance/budgets.html"


class GoalsView(LoginRequiredMixin, TemplateView):
    template_name = "finance/goals.html"


class RecurringView(LoginRequiredMixin, TemplateView):
    template_name = "finance/recurring.html"


class HealthView(LoginRequiredMixin, TemplateView):
    template_name = "finance/health.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["health"] = financial_health_score(self.request.user)
        context["duplicates"] = duplicate_expense_groups(self.request.user)
        return context


class DigestView(LoginRequiredMixin, TemplateView):
    template_name = "finance/digest.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        period = self.request.GET.get("period", "week")
        if period not in {"week", "month"}:
            period = "week"
        context["period"] = period
        context["digest"] = periodic_digest(self.request.user, days=7 if period == "week" else 30)
        return context


class AnomaliesView(LoginRequiredMixin, TemplateView):
    template_name = "finance/anomalies.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        anomalies = spending_anomalies(self.request.user)
        context["anomalies"] = anomalies
        context["anomaly_count"] = len(anomalies)
        return context


class ReceiptsView(LoginRequiredMixin, TemplateView):
    template_name = "finance/receipts.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["receipts"] = ReceiptAttachment.objects.filter(user=self.request.user).select_related("expense")
        context["expenses"] = self.request.user.expense_records.order_by("-date", "-created_at")[:100]
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get("action")
        if action == "upload":
            uploaded = request.FILES.get("file")
            if uploaded is None:
                messages.error(request, "Choose a receipt file to upload.")
            else:
                try:
                    receipt = save_receipt(request.user, uploaded, request.POST.get("expense") or None)
                except ReceiptUploadError as exc:
                    messages.error(request, str(exc))
                else:
                    messages.success(request, f"Uploaded {receipt.original_name}.")
        elif action == "delete":
            try:
                delete_receipt(request.user, request.POST.get("receipt_id"))
            except (Http404, ValueError):
                messages.error(request, "That receipt could not be found.")
            else:
                messages.success(request, "Receipt deleted.")
        return redirect("receipts")


class ApiTokensView(LoginRequiredMixin, TemplateView):
    template_name = "finance/api_tokens.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        tokens = Token.objects.filter(user=self.request.user).order_by("created")
        context["tokens"] = [
            {"id": token.pk, "masked_key": _masked_key(token.key), "created": token.created}
            for token in tokens
        ]
        return context

    def post(self, request, *args, **kwargs):
        action = request.POST.get("action")
        if action == "create":
            token, _ = Token.objects.get_or_create(user=request.user)
            messages.success(request, f"API token created. Copy it now: {token.key}")
        elif action == "revoke":
            deleted, _ = Token.objects.filter(user=request.user).delete()
            messages.success(request, f"Revoked {deleted} API token(s).")
        return redirect("api_tokens")


class InsightsView(LoginRequiredMixin, TemplateView):
    template_name = "finance/insights.html"


class ReportsView(LoginRequiredMixin, TemplateView):
    template_name = "finance/reports.html"


class NotificationsView(LoginRequiredMixin, TemplateView):
    template_name = "finance/notifications.html"


class AuditView(LoginRequiredMixin, TemplateView):
    template_name = "finance/audit.html"
