from django.contrib import admin

from .models import (
    AuditLog,
    Budget,
    BudgetCategory,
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


@admin.register(ExpenseCategory)
class ExpenseCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "is_active")
    search_fields = ("name", "user__username")


@admin.register(IncomeRecord)
class IncomeRecordAdmin(admin.ModelAdmin):
    list_display = ("user", "source", "category", "amount", "date")
    list_filter = ("category", "date")
    search_fields = ("source", "user__username")


@admin.register(ExpenseRecord)
class ExpenseRecordAdmin(admin.ModelAdmin):
    list_display = ("user", "category", "merchant", "amount", "date")
    list_filter = ("category", "date")
    search_fields = ("merchant", "description", "user__username")


@admin.register(Budget)
class BudgetAdmin(admin.ModelAdmin):
    list_display = ("user", "month", "total_limit", "alert_threshold")
    list_filter = ("month",)


@admin.register(BudgetCategory)
class BudgetCategoryAdmin(admin.ModelAdmin):
    list_display = ("budget", "category", "limit")


@admin.register(SavingsGoal)
class SavingsGoalAdmin(admin.ModelAdmin):
    list_display = ("user", "name", "target_amount", "status", "target_date")
    list_filter = ("status",)


@admin.register(SavingsContribution)
class SavingsContributionAdmin(admin.ModelAdmin):
    list_display = ("user", "goal", "amount", "date")


@admin.register(RecurringPayment)
class RecurringPaymentAdmin(admin.ModelAdmin):
    list_display = ("user", "name", "amount", "frequency", "next_due_date", "status")
    list_filter = ("frequency", "status")


@admin.register(FinancialInsight)
class FinancialInsightAdmin(admin.ModelAdmin):
    list_display = ("user", "insight_type", "title", "confidence", "generated_at")
    list_filter = ("insight_type",)


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ("user", "report_type", "file_format", "period_start", "period_end")


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("user", "notification_type", "title", "is_read", "created_at")


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("user", "action", "model_name", "object_id", "created_at")
    list_filter = ("action",)
    search_fields = ("model_name", "user__username")
