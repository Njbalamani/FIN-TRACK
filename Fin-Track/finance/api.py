"""REST API. Every queryset is filtered by request.user; no cross-user access."""
from datetime import date as date_type
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth import update_session_auth_hash
from django.core.mail import send_mail
from django.db import connection, transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, OpenApiTypes, extend_schema, extend_schema_view
from rest_framework import status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .csvio import (
    CSVImportError,
    import_expenses,
    import_income,
    preview_expenses,
    preview_income,
)
from .export_data import build_account_export
from .exports import generate_report
from .insights import DISCLAIMER, generate_insights, suggest_category
from .models import (
    AuditLog,
    Budget,
    BudgetCategory,
    ExpenseCategory,
    ExpenseRecord,
    FinancialInsight,
    IncomeRecord,
    Notification,
    ReceiptAttachment,
    RecurringPayment,
    Report,
    SavingsContribution,
    SavingsGoal,
)
from .receipts import ReceiptUploadError, delete_receipt, save_receipt
from .serializers import (
    AccountExportSerializer,
    APITokenCreateSerializer,
    APITokenSerializer,
    AuditLogSerializer,
    BudgetCategorySerializer,
    BudgetCopySerializer,
    BudgetSerializer,
    CategorySuggestionRequestSerializer,
    CategorySuggestionResponseSerializer,
    CheckoutRequestSerializer,
    CheckoutResponseSerializer,
    DashboardSerializer,
    DigestSerializer,
    DuplicateExpenseResponseSerializer,
    ExpenseCategorySerializer,
    ExpenseCSVImportSerializer,
    ExpenseRecordSerializer,
    FinancialHealthSerializer,
    FinancialInsightSerializer,
    FinancialProfileSerializer,
    HealthSerializer,
    ImportPreviewSerializer,
    ImportResultSerializer,
    IncomeCSVImportSerializer,
    IncomeRecordSerializer,
    InsightsGenerateResponseSerializer,
    MarkPaidSerializer,
    NotificationSerializer,
    PasswordChangeSerializer,
    ReceiptAttachmentSerializer,
    ReceiptUploadSerializer,
    RecurringPaymentSerializer,
    ReportCreateSerializer,
    ReportSerializer,
    SavingsContributionSerializer,
    SavingsGoalSerializer,
    SpendingAnomalyResponseSerializer,
    SuccessMessageSerializer,
)
from .services import (
    advance_recurring,
    budget_utilization,
    copy_budget_from_previous_month,
    dashboard_summary,
    duplicate_expense_groups,
    financial_health_score,
    periodic_digest,
    savings_projection,
    skip_recurring,
    spending_anomalies,
)


def _audit(request, action_name, model_name, object_id="", details=None):
    AuditLog.objects.create(
        user=request.user,
        action=action_name,
        model_name=model_name,
        object_id=str(object_id),
        details=details or {},
        ip_address=getattr(request, "client_ip", None),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:500],
    )


def _masked_key(key):
    return f"{key[:4]}...{key[-4:]}"


def _query_date(request, name):
    value = request.query_params.get(name)
    if not value:
        return None
    try:
        return date_type.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError({name: "Use YYYY-MM-DD."}) from exc


def _query_amount(request, name):
    value = request.query_params.get(name)
    if not value:
        return None
    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise ValidationError({name: "Must be a decimal amount."}) from exc
    if not amount.is_finite() or amount < 0:
        raise ValidationError({name: "Must be a positive decimal amount."})
    return amount


def _notify_goal_completion(goal, request):
    if goal.saved_amount < goal.target_amount or goal.status == "completed":
        return False
    if Notification.objects.filter(user=goal.user, notification_type="goal", related_data__goal_id=goal.pk).exists():
        return False
    goal.status = "completed"
    goal.save(update_fields=["status", "updated_at"])
    Notification.objects.create(
        user=goal.user,
        notification_type="goal",
        title=f"Goal completed: {goal.name}",
        message=f"You reached the {goal.target_amount} target for {goal.name}.",
        related_data={"goal_id": goal.pk},
    )
    profile = getattr(goal.user, "financial_profile", None)
    if profile and profile.email_reminders and goal.user.email:
        send_mail(
            f"FinTrack Pro goal completed: {goal.name}",
            f"Your recorded contributions reached the {goal.target_amount} target.",
            None,
            [goal.user.email],
            fail_silently=True,
        )
    _audit(request, "update", "SavingsGoal", goal.pk, {"status": "completed"})
    return True


def _record_recurring_expense(payment, paid_date, request):
    if ExpenseRecord.objects.filter(user=payment.user, merchant=payment.name, date=paid_date, amount=payment.amount).exists():
        return False
    category = payment.category or payment.user.expense_categories.filter(name__iexact="Other").first()
    if category is None:
        category = ExpenseCategory.objects.create(user=payment.user, name="Other", color="#9aa0a6")
    ExpenseRecord.objects.create(
        user=payment.user,
        category=category,
        merchant=payment.name,
        amount=payment.amount,
        date=paid_date,
        description=f"Recurring payment recorded from {payment.name}",
        payment_method="other",
    )
    _audit(request, "create", "ExpenseRecord", "", {"source": "recurring_payment", "payment_id": payment.pk})
    return True


class HealthAPIView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = []

    @extend_schema(responses=HealthSerializer)
    def get(self, request):
        return Response({"status": "ok", "checks": {"service": "ok"}})


class ReadinessAPIView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = []

    @extend_schema(responses=HealthSerializer)
    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
            checks = {"database": "ok"}
            code = status.HTTP_200_OK
        except Exception:
            checks = {"database": "unavailable"}
            code = status.HTTP_503_SERVICE_UNAVAILABLE
        return Response({"status": "ok" if code == status.HTTP_200_OK else "unavailable", "checks": checks}, status=code)


class ProfileAPIView(APIView):
    serializer_class = FinancialProfileSerializer

    @extend_schema(responses=FinancialProfileSerializer)
    def get(self, request):
        from accounts.models import FinancialProfile
        profile, _ = FinancialProfile.objects.get_or_create(user=request.user)
        return Response(FinancialProfileSerializer(profile).data)

    @extend_schema(request=FinancialProfileSerializer, responses=FinancialProfileSerializer)
    def patch(self, request):
        profile = request.user.financial_profile
        serializer = FinancialProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        _audit(request, "update", "FinancialProfile", profile.pk, {"fields": list(request.data.keys())})
        return Response(serializer.data)

    put = patch


class PasswordChangeAPIView(APIView):
    throttle_scope = "auth"

    @extend_schema(request=PasswordChangeSerializer, responses={200: SuccessMessageSerializer, 400: SuccessMessageSerializer})
    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = request.user
        if not user.check_password(serializer.validated_data["old_password"]):
            raise ValidationError({"old_password": "Incorrect password."})
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        update_session_auth_hash(request, user)
        _audit(request, "update", "User", user.pk, {"action": "password_changed"})
        return Response({"detail": "Password changed successfully."})


class APITokenListCreateAPIView(APIView):
    throttle_scope = "auth"
    serializer_class = APITokenSerializer

    @extend_schema(responses=APITokenSerializer(many=True))
    def get(self, request):
        tokens = Token.objects.filter(user=request.user).order_by("created")
        data = [
            {"id": token.pk, "masked_key": _masked_key(token.key), "created": token.created.isoformat()}
            for token in tokens
        ]
        return Response(data)

    @extend_schema(responses={201: APITokenCreateSerializer})
    def post(self, request):
        token, _ = Token.objects.get_or_create(user=request.user)
        _audit(request, "create", "AuthToken", token.pk, {"scope": "personal_api_token"})
        return Response(
            {
                "key": token.key,
                "masked_key": _masked_key(token.key),
                "created": token.created.isoformat(),
                "notice": "Store this key securely; only the masked form is shown on later listings.",
            },
            status=status.HTTP_201_CREATED,
        )


class APITokenRevokeAPIView(APIView):
    throttle_scope = "auth"

    @extend_schema(responses=SuccessMessageSerializer)
    def delete(self, request):
        deleted, _ = Token.objects.filter(user=request.user).delete()
        _audit(request, "delete", "AuthToken", "", {"deleted": deleted})
        return Response({"detail": f"Revoked {deleted} token(s)."})


INCOME_FILTER_PARAMS = [
    OpenApiParameter("date_from", OpenApiTypes.DATE, OpenApiParameter.QUERY),
    OpenApiParameter("date_to", OpenApiTypes.DATE, OpenApiParameter.QUERY),
    OpenApiParameter("category", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter("source", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter("is_recurring", OpenApiTypes.BOOL, OpenApiParameter.QUERY),
    OpenApiParameter("min_amount", OpenApiTypes.NUMBER, OpenApiParameter.QUERY),
    OpenApiParameter("max_amount", OpenApiTypes.NUMBER, OpenApiParameter.QUERY),
]

EXPENSE_FILTER_PARAMS = [
    OpenApiParameter("date_from", OpenApiTypes.DATE, OpenApiParameter.QUERY),
    OpenApiParameter("date_to", OpenApiTypes.DATE, OpenApiParameter.QUERY),
    OpenApiParameter("category", OpenApiTypes.INT, OpenApiParameter.QUERY, description="Category ID"),
    OpenApiParameter("payment_method", OpenApiTypes.STR, OpenApiParameter.QUERY),
    OpenApiParameter("min_amount", OpenApiTypes.NUMBER, OpenApiParameter.QUERY),
    OpenApiParameter("max_amount", OpenApiTypes.NUMBER, OpenApiParameter.QUERY),
]


def _validate_range(request, minimum_name="min_amount", maximum_name="max_amount"):
    minimum = _query_amount(request, minimum_name)
    maximum = _query_amount(request, maximum_name)
    if minimum is not None and maximum is not None and minimum > maximum:
        raise ValidationError({minimum_name: "Must be less than or equal to max_amount."})
    return minimum, maximum


def _validate_dates(request):
    date_from = _query_date(request, "date_from")
    date_to = _query_date(request, "date_to")
    if date_from and date_to and date_from > date_to:
        raise ValidationError({"date_from": "Must be earlier than or equal to date_to."})
    return date_from, date_to


@extend_schema_view(list=extend_schema(parameters=INCOME_FILTER_PARAMS))
class IncomeViewSet(viewsets.ModelViewSet):
    serializer_class = IncomeRecordSerializer
    search_fields = ["source", "description"]

    def get_queryset(self):
        queryset = IncomeRecord.objects.filter(user=self.request.user)
        date_from, date_to = _validate_dates(self.request)
        minimum, maximum = _validate_range(self.request)
        category = self.request.query_params.get("category")
        source = self.request.query_params.get("source")
        recurring = self.request.query_params.get("is_recurring")
        if date_from:
            queryset = queryset.filter(date__gte=date_from)
        if date_to:
            queryset = queryset.filter(date__lte=date_to)
        if category:
            queryset = queryset.filter(category=category)
        if source:
            queryset = queryset.filter(source__icontains=source)
        if recurring is not None:
            if recurring.lower() not in {"true", "false", "1", "0"}:
                raise ValidationError({"is_recurring": "Use true or false."})
            queryset = queryset.filter(is_recurring=recurring.lower() in {"true", "1"})
        if minimum is not None:
            queryset = queryset.filter(amount__gte=minimum)
        if maximum is not None:
            queryset = queryset.filter(amount__lte=maximum)
        return queryset.order_by("-date", "-id")

    def perform_destroy(self, instance):
        _audit(self.request, "delete", "IncomeRecord", instance.pk)
        instance.delete()


@extend_schema_view(list=extend_schema(parameters=EXPENSE_FILTER_PARAMS))
class ExpenseViewSet(viewsets.ModelViewSet):
    serializer_class = ExpenseRecordSerializer
    search_fields = ["merchant", "description", "category__name"]

    def get_queryset(self):
        queryset = ExpenseRecord.objects.filter(user=self.request.user).select_related("category")
        date_from, date_to = _validate_dates(self.request)
        minimum, maximum = _validate_range(self.request)
        category = self.request.query_params.get("category")
        payment_method = self.request.query_params.get("payment_method")
        if date_from:
            queryset = queryset.filter(date__gte=date_from)
        if date_to:
            queryset = queryset.filter(date__lte=date_to)
        if category:
            if not category.isdigit():
                raise ValidationError({"category": "Must be an integer category ID."})
            queryset = queryset.filter(category_id=int(category))
        if payment_method:
            if payment_method not in dict(ExpenseRecord.PAYMENT_METHODS):
                raise ValidationError({"payment_method": "Unknown payment method."})
            queryset = queryset.filter(payment_method=payment_method)
        if minimum is not None:
            queryset = queryset.filter(amount__gte=minimum)
        if maximum is not None:
            queryset = queryset.filter(amount__lte=maximum)
        return queryset.order_by("-date", "-id")

    def perform_destroy(self, instance):
        _audit(self.request, "delete", "ExpenseRecord", instance.pk)
        instance.delete()


class CategoryViewSet(viewsets.ModelViewSet):
    serializer_class = ExpenseCategorySerializer

    def get_queryset(self):
        return ExpenseCategory.objects.filter(user=self.request.user).order_by("name")

    def perform_destroy(self, instance):
        if instance.expenses.exists() or instance.budget_allocations.exists():
            raise PermissionDenied("This category is referenced by records or budgets; deactivate it instead.")
        _audit(self.request, "delete", "ExpenseCategory", instance.pk)
        instance.delete()


class BudgetViewSet(viewsets.ModelViewSet):
    serializer_class = BudgetSerializer

    def get_queryset(self):
        return Budget.objects.filter(user=self.request.user).prefetch_related("budget_categories")

    @action(detail=True, methods=["get"])
    def utilization(self, request, pk=None):
        budget = self.get_object()
        return Response(budget_utilization(budget))

    @extend_schema(request=BudgetCopySerializer, responses={201: BudgetSerializer, 400: SuccessMessageSerializer})
    @action(detail=False, methods=["post"])
    def copy_previous(self, request):
        serializer = BudgetCopySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            budget = copy_budget_from_previous_month(request.user, serializer.validated_data.get("month"))
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        _audit(request, "create", "Budget", budget.pk, {"source": "previous_month"})
        return Response(BudgetSerializer(budget, context={"request": request}).data, status=status.HTTP_201_CREATED)


class BudgetCategoryViewSet(viewsets.ModelViewSet):
    serializer_class = BudgetCategorySerializer

    def get_queryset(self):
        return BudgetCategory.objects.filter(budget__user=self.request.user).select_related("category")

    def perform_create(self, serializer):
        budget = Budget.objects.filter(pk=serializer.validated_data["budget"].pk, user=self.request.user).first()
        if not budget:
            raise PermissionDenied("Budget not found for this user.")
        serializer.save(budget=budget)


class SavingsGoalViewSet(viewsets.ModelViewSet):
    serializer_class = SavingsGoalSerializer

    def get_queryset(self):
        return SavingsGoal.objects.filter(user=self.request.user)

    @action(detail=True, methods=["get"])
    def projection(self, request, pk=None):
        return Response(savings_projection(self.get_object()))

    @action(detail=True, methods=["get"])
    def contributions(self, request, pk=None):
        goal = self.get_object()
        rows = goal.contributions.filter(user=request.user).order_by("-date")
        return Response(SavingsContributionSerializer(rows, many=True, context={"request": request}).data)


class SavingsContributionViewSet(viewsets.ModelViewSet):
    serializer_class = SavingsContributionSerializer

    def get_queryset(self):
        queryset = SavingsContribution.objects.filter(user=self.request.user)
        goal_id = self.request.query_params.get("goal")
        if goal_id:
            queryset = queryset.filter(goal_id=goal_id)
        return queryset.order_by("-date")

    def perform_create(self, serializer):
        goal = serializer.validated_data["goal"]
        if goal.user_id != self.request.user.pk:
            raise PermissionDenied("Goal not found for this user.")
        serializer.save(user=self.request.user)
        _notify_goal_completion(goal, self.request)


class RecurringPaymentViewSet(viewsets.ModelViewSet):
    serializer_class = RecurringPaymentSerializer

    def get_queryset(self):
        return RecurringPayment.objects.filter(user=self.request.user).select_related("category")

    @extend_schema(request=MarkPaidSerializer, responses=RecurringPaymentSerializer)
    @action(detail=True, methods=["post"])
    def mark_paid(self, request, pk=None):
        payment = self.get_object()
        serializer = MarkPaidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        paid_date = serializer.validated_data.get("paid_date") or timezone.localdate()
        advance_recurring(payment, paid_date)
        if serializer.validated_data.get("record_expense"):
            _record_recurring_expense(payment, paid_date, request)
        _audit(request, "update", "RecurringPayment", payment.pk, {"action": "mark_paid"})
        return Response(RecurringPaymentSerializer(payment, context={"request": request}).data)

    @extend_schema(responses=RecurringPaymentSerializer)
    @action(detail=True, methods=["post"])
    def pause(self, request, pk=None):
        payment = self.get_object()
        payment.status = "paused"
        payment.save(update_fields=["status", "updated_at"])
        _audit(request, "update", "RecurringPayment", payment.pk, {"action": "pause"})
        return Response(RecurringPaymentSerializer(payment, context={"request": request}).data)

    @extend_schema(responses=RecurringPaymentSerializer)
    @action(detail=True, methods=["post"])
    def resume(self, request, pk=None):
        payment = self.get_object()
        payment.status = "active"
        payment.save(update_fields=["status", "updated_at"])
        _audit(request, "update", "RecurringPayment", payment.pk, {"action": "resume"})
        return Response(RecurringPaymentSerializer(payment, context={"request": request}).data)

    @extend_schema(responses=RecurringPaymentSerializer)
    @action(detail=True, methods=["post"])
    def skip(self, request, pk=None):
        payment = self.get_object()
        skip_recurring(payment)
        _audit(request, "update", "RecurringPayment", payment.pk, {"action": "skip"})
        return Response(RecurringPaymentSerializer(payment, context={"request": request}).data)


class InsightViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = FinancialInsightSerializer

    def get_queryset(self):
        return FinancialInsight.objects.filter(user=self.request.user)

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        insight = self.get_object()
        insight.is_read = True
        insight.save(update_fields=["is_read"])
        return Response(self.get_serializer(insight).data)

    @action(detail=True, methods=["post"])
    def unread(self, request, pk=None):
        insight = self.get_object()
        insight.is_read = False
        insight.save(update_fields=["is_read"])
        return Response(self.get_serializer(insight).data)

    @action(detail=False, methods=["post"])
    def read_all(self, request):
        count = FinancialInsight.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return Response({"updated": count})

    @action(detail=False, methods=["post"])
    def unread_all(self, request):
        count = FinancialInsight.objects.filter(user=request.user, is_read=True).update(is_read=False)
        return Response({"updated": count})

    @action(detail=False, methods=["delete"])
    def delete_read(self, request):
        deleted, _ = FinancialInsight.objects.filter(user=request.user, is_read=True).delete()
        _audit(request, "delete", "FinancialInsight", "", {"scope": "read"})
        return Response({"deleted": deleted})


class ReportViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ReportSerializer

    def get_queryset(self):
        return Report.objects.filter(user=self.request.user)

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY})
    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        report = self.get_object()
        if not report.file or not report.file.name:
            raise ValidationError("Report file is unavailable.")
        _audit(request, "export", "Report", report.pk, {"format": report.file_format})
        return FileResponse(report.file.open("rb"), as_attachment=True, filename=report.file.name.split("/")[-1])


class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = NotificationSerializer

    def get_queryset(self):
        return Notification.objects.filter(user=self.request.user)

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        notification = self.get_object()
        notification.is_read = True
        notification.save(update_fields=["is_read"])
        return Response(self.get_serializer(notification).data)

    @action(detail=False, methods=["post"])
    def read_all(self, request):
        count = Notification.objects.filter(user=request.user, is_read=False).update(is_read=True)
        return Response({"updated": count})

    @action(detail=False, methods=["post"])
    def unread_all(self, request):
        count = Notification.objects.filter(user=request.user, is_read=True).update(is_read=False)
        return Response({"updated": count})

    @action(detail=False, methods=["delete"])
    def delete_read(self, request):
        deleted, _ = Notification.objects.filter(user=request.user, is_read=True).delete()
        return Response({"deleted": deleted})


class AuditLogViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = AuditLogSerializer

    def get_queryset(self):
        return AuditLog.objects.filter(user=self.request.user).order_by("-created_at")


class DashboardAPIView(APIView):
    @extend_schema(responses=DashboardSerializer)
    def get(self, request):
        return Response(dashboard_summary(request.user))


class FinancialHealthAPIView(APIView):
    @extend_schema(responses=FinancialHealthSerializer)
    def get(self, request):
        result = financial_health_score(request.user)
        result["notice"] = DISCLAIMER
        return Response(result)


class DigestAPIView(APIView):
    @extend_schema(
        parameters=[OpenApiParameter("period", OpenApiTypes.STR, OpenApiParameter.QUERY, enum=["week", "month"])],
        responses=DigestSerializer,
    )
    def get(self, request):
        period = request.query_params.get("period", "week").lower()
        if period not in {"week", "month"}:
            raise ValidationError({"period": "Use week or month."})
        result = periodic_digest(request.user, days=7 if period == "week" else 30)
        result["notice"] = DISCLAIMER
        return Response(result)


class SpendingAnomalyAPIView(APIView):
    @extend_schema(responses=SpendingAnomalyResponseSerializer)
    def get(self, request):
        anomalies = spending_anomalies(request.user)
        return Response({
            "count": len(anomalies),
            "anomalies": anomalies,
            "notice": DISCLAIMER,
        })


class DuplicateExpenseAPIView(APIView):
    @extend_schema(responses=DuplicateExpenseResponseSerializer)
    def get(self, request):
        groups = duplicate_expense_groups(request.user)
        return Response({
            "count": len(groups),
            "groups": groups,
            "notice": "Review each group manually before deleting any records.",
        })


class AccountExportAPIView(APIView):
    throttle_scope = "export"

    @extend_schema(responses=AccountExportSerializer)
    def get(self, request):
        payload = build_account_export(request.user)
        _audit(request, "export", "Account", request.user.pk, {"scope": "all_own_records"})
        return Response(payload)


class ReceiptListCreateAPIView(APIView):
    throttle_scope = "import"
    parser_classes = (MultiPartParser, FormParser)
    serializer_class = ReceiptAttachmentSerializer

    @extend_schema(responses=ReceiptAttachmentSerializer(many=True))
    def get(self, request):
        receipts = ReceiptAttachment.objects.filter(user=request.user).select_related("expense")
        return Response(ReceiptAttachmentSerializer(receipts, many=True, context={"request": request}).data)

    @extend_schema(
        request=ReceiptUploadSerializer,
        responses={201: ReceiptAttachmentSerializer, 400: SuccessMessageSerializer},
    )
    def post(self, request):
        upload = ReceiptUploadSerializer(data=request.data)
        upload.is_valid(raise_exception=True)
        uploaded = upload.validated_data["file"]
        expense_id = upload.validated_data.get("expense")
        try:
            receipt = save_receipt(request.user, uploaded, expense_id)
        except ReceiptUploadError as exc:
            raise ValidationError({exc.field: str(exc)}) from exc
        _audit(request, "import", "ReceiptAttachment", receipt.pk, {"size": receipt.size, "expense": expense_id})
        return Response(
            ReceiptAttachmentSerializer(receipt, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class ReceiptDetailAPIView(APIView):
    throttle_scope = "import"
    serializer_class = ReceiptAttachmentSerializer

    @extend_schema(responses=OpenApiTypes.BINARY)
    def get(self, request, pk=None):
        receipt = get_object_or_404(ReceiptAttachment, pk=pk, user=request.user)
        return FileResponse(
            receipt.file.open("rb"),
            as_attachment=True,
            filename=receipt.original_name,
            content_type=receipt.content_type,
        )

    @extend_schema(responses=SuccessMessageSerializer)
    def delete(self, request, pk=None):
        delete_receipt(request.user, pk)
        _audit(request, "delete", "ReceiptAttachment", pk, {"scope": "own_receipt"})
        return Response({"detail": "Receipt deleted."})


class InsightsGenerateAPIView(APIView):
    throttle_scope = "insights"

    @extend_schema(
        request=None,
        responses={200: InsightsGenerateResponseSerializer, 202: InsightsGenerateResponseSerializer, 403: SuccessMessageSerializer},
    )
    def post(self, request):
        profile = request.user.financial_profile
        if not profile.insights_enabled:
            raise PermissionDenied("Insights are disabled in your financial preferences.")
        if request.query_params.get("async") == "true":
            from .tasks import generate_insights_task
            generate_insights_task.delay(request.user.pk)
            return Response({"queued": True, "notice": DISCLAIMER}, status=status.HTTP_202_ACCEPTED)
        created = generate_insights(request.user)
        _audit(request, "create", "FinancialInsight", "", {"count": len(created)})
        return Response({"count": len(created), "notice": DISCLAIMER, "insights": FinancialInsightSerializer(created, many=True).data})


class ExpenseImportPreviewAPIView(APIView):
    throttle_scope = "import"

    @extend_schema(
        request=ExpenseCSVImportSerializer,
        responses={200: ImportPreviewSerializer, 400: SuccessMessageSerializer},
    )
    def post(self, request):
        serializer = ExpenseCSVImportSerializer(data=request.FILES)
        serializer.is_valid(raise_exception=True)
        try:
            preview = preview_expenses(request.user, serializer.validated_data["file"])
        except CSVImportError as exc:
            raise ValidationError(str(exc)) from exc
        return Response(preview)


class IncomeImportPreviewAPIView(APIView):
    throttle_scope = "import"

    @extend_schema(
        request=IncomeCSVImportSerializer,
        responses={200: ImportPreviewSerializer, 400: SuccessMessageSerializer},
    )
    def post(self, request):
        serializer = IncomeCSVImportSerializer(data=request.FILES)
        serializer.is_valid(raise_exception=True)
        try:
            preview = preview_income(request.user, serializer.validated_data["file"])
        except CSVImportError as exc:
            raise ValidationError(str(exc)) from exc
        return Response(preview)


class ExpenseImportAPIView(APIView):
    throttle_scope = "import"

    @extend_schema(
        request=ExpenseCSVImportSerializer,
        responses={201: ImportResultSerializer, 400: SuccessMessageSerializer},
    )
    def post(self, request):
        serializer = ExpenseCSVImportSerializer(data=request.FILES)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                count = import_expenses(request.user, serializer.validated_data["file"])
                _audit(request, "import", "ExpenseRecord", "", {"count": count})
        except CSVImportError as exc:
            raise ValidationError(str(exc)) from exc
        return Response({"imported": count}, status=status.HTTP_201_CREATED)


class IncomeImportAPIView(APIView):
    throttle_scope = "import"

    @extend_schema(
        request=IncomeCSVImportSerializer,
        responses={201: ImportResultSerializer, 400: SuccessMessageSerializer},
    )
    def post(self, request):
        serializer = IncomeCSVImportSerializer(data=request.FILES)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                count = import_income(request.user, serializer.validated_data["file"])
                _audit(request, "import", "IncomeRecord", "", {"count": count})
        except CSVImportError as exc:
            raise ValidationError(str(exc)) from exc
        return Response({"imported": count}, status=status.HTTP_201_CREATED)


class CategorySuggestionAPIView(APIView):
    @extend_schema(request=CategorySuggestionRequestSerializer, responses=CategorySuggestionResponseSerializer)
    def post(self, request):
        merchant = str(request.data.get("merchant", ""))[:140]
        description = str(request.data.get("description", ""))[:1000]
        suggestion = suggest_category(request.user, merchant, description)
        return Response({"suggestion": suggestion, "notice": "Suggestions are automated and require your confirmation."})


class ReportCreateAPIView(APIView):
    serializer_class = ReportCreateSerializer
    throttle_scope = "reports"

    @extend_schema(request=ReportCreateSerializer, responses={201: ReportSerializer, 400: SuccessMessageSerializer})
    def post(self, request):
        serializer = ReportCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        category_id = data.get("category_id")
        if category_id and not ExpenseCategory.objects.filter(pk=category_id, user=request.user).exists():
            raise PermissionDenied("Category not found for this user.")
        start, end = data["start_date"], data["end_date"]
        parameters = {"category_id": category_id} if category_id else {}
        report = Report(
            user=request.user,
            report_type=data["report_type"],
            file_format=data["file_format"],
            period_start=start,
            period_end=end,
            parameters=parameters,
        )
        path = generate_report(request.user, data["report_type"], data["file_format"], start, end, category_id)
        from django.core.files import File
        with open(path, "rb") as handle:
            report.file.save(path.split("\\")[-1].split("/")[-1], File(handle), save=False)
        report.save()
        _audit(request, "export", "Report", report.pk, data)
        return Response(ReportSerializer(report, context={"request": request}).data, status=status.HTTP_201_CREATED)


@extend_schema(request=CheckoutRequestSerializer, responses={200: CheckoutResponseSerializer, 503: SuccessMessageSerializer})
@api_view(["POST"])
@permission_classes([IsAuthenticated])
def test_checkout(request):
    """Create a Stripe TEST-mode checkout session only. Never accepts live keys or initiates real money movement."""
    secret = settings.STRIPE_SECRET_KEY
    if not settings.PAYMENTS_ENABLED or not secret.startswith("sk_test_") or "replace" in secret:
        return Response(
            {"detail": "Test payments are not configured. Set PAYMENTS_ENABLED=True and a sk_test_ key."},
            status=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    try:
        import stripe
        stripe.api_key = secret
        session = stripe.checkout.Session.create(
            mode="payment",
            line_items=[{"price_data": {
                "currency": "usd", "product_data": {"name": "FinTrack Pro Premium (TEST)"},
                "unit_amount": 999,
            }, "quantity": 1}],
            success_url=request.build_absolute_uri("/?payment=test-success"),
            cancel_url=request.build_absolute_uri("/?payment=test-cancelled"),
            client_reference_id=str(request.user.pk),
            metadata={"environment": "test", "user_id": str(request.user.pk)},
        )
        _audit(request, "create", "TestCheckout", session.get("id", ""), {"environment": "test"})
        return Response({"checkout_url": session.url, "notice": "Stripe TEST mode only. No real payment is processed."})
    except Exception:
        return Response({"detail": "Test payment provider unavailable."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)
