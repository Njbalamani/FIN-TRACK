from django.contrib.auth.password_validation import validate_password
from django.urls import reverse
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.fields import CurrentUserDefault

from accounts.models import FinancialProfile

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


class FinancialProfileSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)
    display_name = serializers.CharField(source="user.display_name", read_only=True)

    class Meta:
        model = FinancialProfile
        fields = ["id", "username", "display_name", "currency", "timezone", "theme",
                  "monthly_income_target", "insights_enabled", "email_reminders", "preferences", "updated_at"]
        read_only_fields = ["id", "username", "display_name", "updated_at"]


class ExpenseCategorySerializer(serializers.ModelSerializer):
    user = serializers.HiddenField(default=CurrentUserDefault())

    class Meta:
        model = ExpenseCategory
        fields = ["id", "name", "icon", "color", "is_active", "user"]
        read_only_fields = ["id"]

    def validate_name(self, value):
        return value.strip()


class IncomeRecordSerializer(serializers.ModelSerializer):
    user = serializers.HiddenField(default=CurrentUserDefault())

    class Meta:
        model = IncomeRecord
        fields = ["id", "user", "source", "category", "amount", "date", "description", "is_recurring", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]


class ExpenseRecordSerializer(serializers.ModelSerializer):
    user = serializers.HiddenField(default=CurrentUserDefault())
    category_name = serializers.CharField(source="category.name", read_only=True)

    class Meta:
        model = ExpenseRecord
        fields = ["id", "user", "category", "category_name", "merchant", "amount", "date", "description",
                  "payment_method", "suggested_category", "created_at", "updated_at"]
        read_only_fields = ["id", "category_name", "suggested_category", "created_at", "updated_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            self.fields["category"].queryset = ExpenseCategory.objects.filter(user=request.user, is_active=True)


class ExpenseCSVImportSerializer(serializers.Serializer):
    file = serializers.FileField()


class IncomeCSVImportSerializer(serializers.Serializer):
    file = serializers.FileField()


class BudgetCategorySerializer(serializers.ModelSerializer):
    budget = serializers.PrimaryKeyRelatedField(queryset=Budget.objects.none())
    category_name = serializers.CharField(source="category.name", read_only=True)
    color = serializers.CharField(source="category.color", read_only=True)
    spent = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = BudgetCategory
        fields = ["id", "budget", "category", "category_name", "color", "limit", "spent"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            self.fields["category"].queryset = ExpenseCategory.objects.filter(user=request.user, is_active=True)
            self.fields["budget"].queryset = Budget.objects.filter(user=request.user)


class BudgetSerializer(serializers.ModelSerializer):
    user = serializers.HiddenField(default=CurrentUserDefault())
    budget_categories = BudgetCategorySerializer(many=True, read_only=True)
    utilization = serializers.JSONField(source="utilization_data", read_only=True)

    class Meta:
        model = Budget
        fields = ["id", "user", "name", "month", "total_limit", "alert_threshold", "notes",
                  "budget_categories", "utilization", "created_at", "updated_at"]
        read_only_fields = ["id", "budget_categories", "utilization", "created_at", "updated_at"]


    def get_utilization(self, obj):
        from .services import budget_utilization
        return budget_utilization(obj)


class SavingsGoalSerializer(serializers.ModelSerializer):
    user = serializers.HiddenField(default=CurrentUserDefault())
    saved_amount = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    progress_percentage = serializers.DecimalField(max_digits=5, decimal_places=2, read_only=True)
    remaining_amount = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = SavingsGoal
        fields = ["id", "user", "name", "target_amount", "starting_amount", "target_date", "status", "icon",
                  "color", "notes", "saved_amount", "progress_percentage", "remaining_amount", "created_at", "updated_at"]
        read_only_fields = ["id", "saved_amount", "progress_percentage", "remaining_amount", "created_at", "updated_at"]


class SavingsContributionSerializer(serializers.ModelSerializer):
    user = serializers.HiddenField(default=CurrentUserDefault())

    class Meta:
        model = SavingsContribution
        fields = ["id", "user", "goal", "amount", "date", "note", "created_at"]
        read_only_fields = ["id", "created_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            self.fields["goal"].queryset = SavingsGoal.objects.filter(user=request.user)


class RecurringPaymentSerializer(serializers.ModelSerializer):
    user = serializers.HiddenField(default=CurrentUserDefault())
    category_name = serializers.CharField(source="category.name", read_only=True, allow_null=True)
    days_until_due = serializers.SerializerMethodField()

    class Meta:
        model = RecurringPayment
        fields = ["id", "user", "name", "amount", "category", "category_name", "frequency", "next_due_date",
                  "reminder_days", "status", "last_paid_date", "notes", "days_until_due", "created_at", "updated_at"]
        read_only_fields = ["id", "category_name", "days_until_due", "created_at", "updated_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            self.fields["category"].queryset = ExpenseCategory.objects.filter(user=request.user)

    @extend_schema_field(serializers.IntegerField)
    def get_days_until_due(self, obj):
        from django.utils import timezone
        return (obj.next_due_date - timezone.localdate()).days


class MarkPaidSerializer(serializers.Serializer):
    paid_date = serializers.DateField(required=False)
    record_expense = serializers.BooleanField(default=False)


class PasswordChangeSerializer(serializers.Serializer):
    old_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True)

    def validate_new_password(self, value):
        validate_password(value, self.context["request"].user)
        return value


class FinancialInsightSerializer(serializers.ModelSerializer):
    class Meta:
        model = FinancialInsight
        fields = ["id", "insight_type", "title", "description", "recommendation", "confidence", "evidence",
                  "period_start", "period_end", "is_read", "generated_at"]
        read_only_fields = ["id", "generated_at"]


class ReportSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = Report
        fields = ["id", "report_type", "file_format", "period_start", "period_end", "parameters", "generated_at", "download_url"]
        read_only_fields = fields

    @extend_schema_field(serializers.CharField)
    def get_download_url(self, obj):
        request = self.context.get("request")
        if request and obj.file:
            return request.build_absolute_uri(f"/api/reports/{obj.pk}/download/")
        return None


class ReportCreateSerializer(serializers.Serializer):
    report_type = serializers.ChoiceField(choices=Report.TYPES)
    file_format = serializers.ChoiceField(choices=Report.FORMATS)
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    category_id = serializers.IntegerField(required=False, allow_null=True)

    def validate(self, attrs):
        if attrs["start_date"] > attrs["end_date"]:
            raise serializers.ValidationError("start_date must be before end_date.")
        if (attrs["end_date"] - attrs["start_date"]).days > 366 * 5:
            raise serializers.ValidationError("Report range cannot exceed five years.")
        return attrs


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = ["id", "notification_type", "title", "message", "due_date", "related_data", "is_read", "created_at"]
        read_only_fields = ["id", "notification_type", "title", "message", "due_date", "related_data", "created_at"]


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = ["id", "action", "model_name", "object_id", "details", "ip_address", "created_at"]
        read_only_fields = fields


class DashboardSerializer(serializers.Serializer):
    period_start = serializers.CharField()
    period_end = serializers.CharField()
    total_income = serializers.FloatField()
    total_expenses = serializers.FloatField()
    balance = serializers.FloatField()
    monthly_income = serializers.FloatField()
    monthly_expenses = serializers.FloatField()
    monthly_savings = serializers.FloatField()
    savings_rate = serializers.FloatField()
    budget = serializers.JSONField(allow_null=True)
    category_breakdown = serializers.ListField(child=serializers.DictField())
    trends = serializers.DictField()
    upcoming_recurring = serializers.ListField(child=serializers.DictField())
    savings_goals = serializers.ListField(child=serializers.DictField())


class ImportResultSerializer(serializers.Serializer):
    imported = serializers.IntegerField()


class ImportPreviewRowSerializer(serializers.Serializer):
    line = serializers.IntegerField()
    amount = serializers.FloatField()
    date = serializers.CharField()
    category = serializers.CharField(required=False)
    merchant = serializers.CharField(required=False)
    description = serializers.CharField(required=False)
    payment_method = serializers.CharField(required=False)
    creates_category = serializers.BooleanField(required=False)
    suggested_category = serializers.CharField(required=False)
    source = serializers.CharField(required=False)
    is_recurring = serializers.BooleanField(required=False)


class ImportPreviewSerializer(serializers.Serializer):
    row_count = serializers.IntegerField()
    new_categories = serializers.ListField(child=serializers.CharField())
    rows = ImportPreviewRowSerializer(many=True)
    truncated = serializers.BooleanField()


class SuccessMessageSerializer(serializers.Serializer):
    detail = serializers.CharField()


class CategorySuggestionRequestSerializer(serializers.Serializer):
    merchant = serializers.CharField(required=False, allow_blank=True)
    description = serializers.CharField(required=False, allow_blank=True)


class CategorySuggestionResponseSerializer(serializers.Serializer):
    suggestion = serializers.CharField()
    notice = serializers.CharField()


class InsightsGenerateResponseSerializer(serializers.Serializer):
    queued = serializers.BooleanField(required=False)
    count = serializers.IntegerField(required=False)
    notice = serializers.CharField()
    insights = FinancialInsightSerializer(many=True, required=False)


class CheckoutRequestSerializer(serializers.Serializer):
    pass


class CheckoutResponseSerializer(serializers.Serializer):
    checkout_url = serializers.URLField()
    notice = serializers.CharField()


class HealthSerializer(serializers.Serializer):
    status = serializers.CharField()
    checks = serializers.DictField(child=serializers.CharField())


class FinancialHealthSerializer(serializers.Serializer):
    score = serializers.FloatField()
    rating = serializers.CharField()
    period_start = serializers.CharField()
    period_end = serializers.CharField()
    components = serializers.DictField(child=serializers.DictField())
    advice = serializers.ListField(child=serializers.CharField())
    based_on_records = serializers.IntegerField()


class DuplicateExpenseGroupSerializer(serializers.Serializer):
    merchant = serializers.CharField()
    category = serializers.CharField()
    amount = serializers.FloatField()
    count = serializers.IntegerField()
    record_ids = serializers.ListField(child=serializers.IntegerField())
    dates = serializers.ListField(child=serializers.CharField())
    potential_savings = serializers.FloatField()


class DuplicateExpenseResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    groups = DuplicateExpenseGroupSerializer(many=True)
    notice = serializers.CharField()


class AccountExportSerializer(serializers.Serializer):
    export_version = serializers.IntegerField()
    generated_at = serializers.CharField()
    account = serializers.DictField()
    profile = serializers.DictField()
    notice = serializers.CharField()


class BudgetCopySerializer(serializers.Serializer):
    month = serializers.DateField(required=False, allow_null=True)


class SpendingAnomalySerializer(serializers.Serializer):
    category_id = serializers.IntegerField()
    category = serializers.CharField()
    current_30_days = serializers.FloatField()
    baseline_average_30_days = serializers.FloatField()
    increase_percent = serializers.FloatField()
    extra_spend = serializers.FloatField()


class SpendingAnomalyResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    anomalies = SpendingAnomalySerializer(many=True)
    notice = serializers.CharField()


class DigestSerializer(serializers.Serializer):
    period_start = serializers.CharField()
    period_end = serializers.CharField()
    days = serializers.IntegerField()
    income = serializers.FloatField()
    expenses = serializers.FloatField()
    net = serializers.FloatField()
    savings_rate = serializers.FloatField()
    top_categories = serializers.ListField(child=serializers.DictField())
    upcoming_recurring_count = serializers.IntegerField()
    upcoming_recurring_amount = serializers.FloatField()
    active_goal_count = serializers.IntegerField()
    spending_anomalies = SpendingAnomalySerializer(many=True)
    notice = serializers.CharField()


class APITokenSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    masked_key = serializers.CharField()
    created = serializers.CharField()


class APITokenCreateSerializer(serializers.Serializer):
    key = serializers.CharField()
    masked_key = serializers.CharField()
    created = serializers.CharField()
    notice = serializers.CharField()


class ReceiptUploadSerializer(serializers.Serializer):
    file = serializers.FileField()
    expense = serializers.IntegerField(required=False, allow_null=True)


class ReceiptAttachmentSerializer(serializers.ModelSerializer):
    download_url = serializers.SerializerMethodField()

    class Meta:
        model = ReceiptAttachment
        fields = ("id", "expense", "original_name", "content_type", "size", "checksum", "uploaded_at", "download_url")
        read_only_fields = fields

    @extend_schema_field(serializers.CharField())
    def get_download_url(self, obj):
        request = self.context.get("request")
        url = reverse("api-receipt-download", args=[obj.pk])
        return request.build_absolute_uri(url) if request else url
