import uuid
from decimal import Decimal

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone


def receipt_upload_path(instance, filename):
    extension = ReceiptAttachment.ALLOWED_CONTENT_TYPES.get(instance.content_type, ".bin")
    return f"receipts/{instance.user_id}/{uuid.uuid4().hex}{extension}"


class ExpenseCategory(models.Model):
    ICONS = [
        ("home", "Housing"), ("utensils", "Food"), ("car", "Transport"),
        ("shopping-bag", "Shopping"), ("heart-pulse", "Health"), ("film", "Entertainment"),
        ("book-open", "Education"), ("plane", "Travel"), ("receipt", "Other"),
    ]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="expense_categories")
    name = models.CharField(max_length=80)
    icon = models.CharField(max_length=40, choices=ICONS, default="receipt")
    color = models.CharField(max_length=7, default="#c9a227")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "name"], name="uniq_category_per_user"),
            models.UniqueConstraint(Lower("name"), "user", name="uniq_category_name_ci_per_user"),
        ]
        ordering = ["name"]

    def __str__(self):
        return self.name


class IncomeRecord(models.Model):
    SOURCE_TYPES = [
        ("salary", "Salary"), ("freelance", "Freelance"), ("business", "Business"),
        ("investment", "Investment"), ("gift", "Gift"), ("other", "Other"),
    ]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="income_records")
    source = models.CharField(max_length=120)
    category = models.CharField(max_length=40, choices=SOURCE_TYPES, default="other")
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    date = models.DateField(default=timezone.localdate)
    description = models.TextField(blank=True)
    is_recurring = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-id"]
        indexes = [models.Index(fields=["user", "date"]), models.Index(fields=["user", "category"])]

    def __str__(self):
        return f"{self.source}: {self.amount}"


class ExpenseRecord(models.Model):
    PAYMENT_METHODS = [("card", "Card"), ("cash", "Cash"), ("bank", "Bank transfer"), ("upi", "UPI"), ("other", "Other")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="expense_records")
    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT, related_name="expenses")
    merchant = models.CharField(max_length=140, blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    date = models.DateField(default=timezone.localdate)
    description = models.TextField(blank=True)
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHODS, default="card")
    suggested_category = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-date", "-id"]
        indexes = [models.Index(fields=["user", "date"]), models.Index(fields=["user", "category"])]

    def __str__(self):
        return f"{self.merchant or self.category.name}: {self.amount}"


class Budget(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="budgets")
    name = models.CharField(max_length=100, blank=True)
    month = models.DateField(default=timezone.localdate)
    total_limit = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    alert_threshold = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("80.00"), validators=[MinValueValidator(Decimal("1")), MaxValueValidator(Decimal("100"))])
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "month"], name="uniq_budget_per_month")]
        ordering = ["-month"]

    def __str__(self):
        return f"Budget {self.month:%Y-%m}"

    def save(self, *args, **kwargs):
        if self.month:
            self.month = self.month.replace(day=1)
        super().save(*args, **kwargs)

    @property
    def utilization_data(self):
        from .services import budget_utilization
        return budget_utilization(self)


class BudgetCategory(models.Model):
    budget = models.ForeignKey(Budget, on_delete=models.CASCADE, related_name="budget_categories")
    category = models.ForeignKey(ExpenseCategory, on_delete=models.CASCADE, related_name="budget_allocations")
    limit = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])

    class Meta:
        constraints = [models.UniqueConstraint(fields=["budget", "category"], name="uniq_budget_category")]
        ordering = ["category__name"]

    def __str__(self):
        return f"{self.category.name}: {self.limit}"


class SavingsGoal(models.Model):
    STATUS_CHOICES = [("active", "Active"), ("completed", "Completed"), ("paused", "Paused")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="savings_goals")
    name = models.CharField(max_length=140)
    target_amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    starting_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"), validators=[MinValueValidator(Decimal("0.00"))])
    target_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="active")
    icon = models.CharField(max_length=40, default="target")
    color = models.CharField(max_length=7, default="#d4af37")
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name

    @property
    def saved_amount(self):
        total = self.contributions.aggregate(total=models.Sum("amount"))["total"] or Decimal("0.00")
        return self.starting_amount + total

    @property
    def progress_percentage(self):
        if self.target_amount <= 0:
            return Decimal("0.00")
        return min(Decimal("100.00"), (self.saved_amount / self.target_amount * Decimal("100")).quantize(Decimal("0.01")))

    @property
    def remaining_amount(self):
        return max(Decimal("0.00"), self.target_amount - self.saved_amount)


class SavingsContribution(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="savings_contributions")
    goal = models.ForeignKey(SavingsGoal, on_delete=models.CASCADE, related_name="contributions")
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    date = models.DateField(default=timezone.localdate)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-date", "-id"]
        indexes = [models.Index(fields=["user", "date"])]

    def __str__(self):
        return f"{self.amount} to {self.goal.name}"


class RecurringPayment(models.Model):
    FREQUENCIES = [("weekly", "Weekly"), ("monthly", "Monthly"), ("quarterly", "Quarterly"), ("yearly", "Yearly")]
    STATUS_CHOICES = [("active", "Active"), ("paused", "Paused"), ("cancelled", "Cancelled")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="recurring_payments")
    name = models.CharField(max_length=140)
    amount = models.DecimalField(max_digits=14, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    category = models.ForeignKey(ExpenseCategory, on_delete=models.SET_NULL, null=True, blank=True, related_name="recurring_payments")
    frequency = models.CharField(max_length=16, choices=FREQUENCIES, default="monthly")
    next_due_date = models.DateField()
    reminder_days = models.PositiveSmallIntegerField(default=3)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default="active")
    last_paid_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["next_due_date"]
        indexes = [models.Index(fields=["user", "next_due_date"])]

    def __str__(self):
        return self.name


class FinancialInsight(models.Model):
    TYPES = [
        ("spending_pattern", "Spending pattern"),
        ("forecast", "Expense forecast"),
        ("saving_opportunity", "Saving opportunity"),
        ("budget_alert", "Budget alert"),
        ("budget_health", "Budget health"),
        ("income_balance", "Income and balance"),
        ("recurring", "Recurring payments"),
        ("categorization", "Categorization"),
    ]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="financial_insights")
    insight_type = models.CharField(max_length=32, choices=TYPES)
    title = models.CharField(max_length=180)
    description = models.TextField()
    recommendation = models.TextField(blank=True)
    confidence = models.FloatField(default=0.5)
    evidence = models.JSONField(default=dict, blank=True, encoder=DjangoJSONEncoder)
    period_start = models.DateField(null=True, blank=True)
    period_end = models.DateField(null=True, blank=True)
    is_read = models.BooleanField(default=False)
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-generated_at"]
        indexes = [models.Index(fields=["user", "generated_at"])]

    def __str__(self):
        return self.title


def report_upload_path(instance, filename):
    return f"reports/user_{instance.user_id}/{filename}"


class Report(models.Model):
    FORMATS = [("pdf", "PDF"), ("xlsx", "Excel"), ("csv", "CSV")]
    TYPES = [("monthly", "Monthly"), ("annual", "Annual"), ("category", "Category-wise")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reports")
    report_type = models.CharField(max_length=16, choices=TYPES)
    file_format = models.CharField(max_length=8, choices=FORMATS)
    period_start = models.DateField()
    period_end = models.DateField()
    file = models.FileField(upload_to=report_upload_path)
    parameters = models.JSONField(default=dict, blank=True, encoder=DjangoJSONEncoder)
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-generated_at"]

    def __str__(self):
        return f"{self.report_type} {self.period_start} - {self.period_end}"


class Notification(models.Model):
    TYPES = [("budget", "Budget"), ("recurring", "Recurring payment"), ("goal", "Savings goal"), ("insight", "Insight"), ("system", "System")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    notification_type = models.CharField(max_length=20, choices=TYPES, default="system")
    title = models.CharField(max_length=180)
    message = models.TextField()
    due_date = models.DateField(null=True, blank=True)
    related_data = models.JSONField(default=dict, blank=True, encoder=DjangoJSONEncoder)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "is_read"])]

    def __str__(self):
        return self.title


class AuditLog(models.Model):
    ACTIONS = [("create", "Create"), ("update", "Update"), ("delete", "Delete"), ("login", "Login"), ("logout", "Logout"), ("export", "Export"), ("import", "Import"), ("preferences_updated", "Preferences updated")]
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="audit_logs")
    action = models.CharField(max_length=24, choices=ACTIONS)
    model_name = models.CharField(max_length=80)
    object_id = models.CharField(max_length=80, blank=True)
    details = models.JSONField(default=dict, blank=True, encoder=DjangoJSONEncoder)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["user", "created_at"])]

    def __str__(self):
        return f"{self.action} {self.model_name}"


class ReceiptAttachment(models.Model):
    ALLOWED_CONTENT_TYPES = {
        "image/jpeg": ".jpg",
        "image/png": ".png",
        "application/pdf": ".pdf",
    }
    MAX_UPLOAD_BYTES = 5 * 1024 * 1024

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="receipt_attachments")
    expense = models.ForeignKey("ExpenseRecord", on_delete=models.CASCADE, null=True, blank=True, related_name="receipts")
    file = models.FileField(upload_to=receipt_upload_path)
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100)
    size = models.PositiveIntegerField()
    checksum = models.CharField(max_length=64, db_index=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-uploaded_at"]
        indexes = [models.Index(fields=["user", "checksum"])]

    def __str__(self):
        return self.original_name


