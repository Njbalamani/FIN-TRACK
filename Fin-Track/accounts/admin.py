from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import FinancialProfile, User


@admin.register(User)
class FinTrackUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("Profile", {"fields": ("full_name",)}),)
    list_display = ("username", "email", "full_name", "is_staff", "is_active")


@admin.register(FinancialProfile)
class FinancialProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "currency", "timezone", "theme", "insights_enabled")
    search_fields = ("user__username", "user__email")
