from django.contrib.auth.models import AbstractUser
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models


class User(AbstractUser):
    email = models.EmailField("email address", unique=True)
    full_name = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ["username"]

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        if not self.full_name:
            self.full_name = f"{self.first_name} {self.last_name}".strip()
        super().save(*args, **kwargs)

    @property
    def display_name(self):
        return self.full_name or self.username


class FinancialProfile(models.Model):
    CURRENCIES = [
        ("USD", "USD - US Dollar"),
        ("EUR", "EUR - Euro"),
        ("GBP", "GBP - British Pound"),
        ("INR", "INR - Indian Rupee"),
        ("AUD", "AUD - Australian Dollar"),
        ("CAD", "CAD - Canadian Dollar"),
    ]
    THEMES = [("midnight", "Midnight Gold"), ("silver", "Silver Frost")]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="financial_profile")
    currency = models.CharField(max_length=3, choices=CURRENCIES, default="USD")
    timezone = models.CharField(max_length=64, default="UTC")
    theme = models.CharField(max_length=16, choices=THEMES, default="midnight")
    monthly_income_target = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    insights_enabled = models.BooleanField(default=True)
    email_reminders = models.BooleanField(default=True)
    preferences = models.JSONField(default=dict, blank=True, encoder=DjangoJSONEncoder)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Financial profile for {self.user.display_name}"
