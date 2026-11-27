import logging
import time
import uuid
from contextvars import ContextVar

from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger("fintrack.requests")

request_context = ContextVar("fintrack_request", default=None)

AUDITED_MODELS = {
    "IncomeRecord", "ExpenseRecord", "Budget", "BudgetCategory", "SavingsGoal",
    "SavingsContribution", "RecurringPayment", "FinancialInsight", "Report",
}

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}


class AuditContextMiddleware(MiddlewareMixin):
    def process_request(self, request):
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
        request.client_ip = forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR")
        request.request_id = request.META.get("HTTP_X_REQUEST_ID") or uuid.uuid4().hex
        request._fintrack_started = time.perf_counter()
        request_context.set(request)

    def process_response(self, request, response):
        for header, value in SECURITY_HEADERS.items():
            response.setdefault(header, value)
        request_id = getattr(request, "request_id", None)
        if request_id:
            response.setdefault("X-Request-ID", request_id)
        started = getattr(request, "_fintrack_started", None)
        user = getattr(request, "user", None)
        logger.info(
            "request_completed method=%s path=%s status=%s duration_ms=%.1f request_id=%s user_id=%s",
            request.method,
            request.path,
            response.status_code,
            (time.perf_counter() - started) * 1000 if started else 0,
            request_id or "-",
            getattr(user, "pk", "-") if user and user.is_authenticated else "-",
        )
        request_context.set(None)
        return response
