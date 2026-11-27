from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from finance.insights import DISCLAIMER, generate_insights, suggest_category
from finance.models import ExpenseRecord, FinancialInsight

User = get_user_model()


class InsightTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="analyst", email="analyst@example.com", password="StrongPass123!")
        self.category = self.user.expense_categories.get(name="Food")

    def test_suggest_category_uses_keyword_rules(self):
        self.assertEqual(suggest_category(self.user, "Swiggy order", "Lunch"), "Food")
        self.assertEqual(suggest_category(self.user, "Unknown merchant", ""), "")

    def test_insight_generation_uses_real_records_and_disclaimer(self):
        today = timezone.localdate()
        for back in (3, 2, 1, 0):
            month_index = today.year * 12 + today.month - 1 - back
            year, month_zero = divmod(month_index, 12)
            record_date = date(year, month_zero + 1, 10)
            if back == 0:
                record_date = today
            ExpenseRecord.objects.create(
                user=self.user, category=self.category, merchant="Restaurant",
                amount=Decimal("200.00"), date=record_date,
            )
        result = generate_insights(self.user)
        self.assertTrue(result)
        types = set(FinancialInsight.objects.filter(user=self.user).values_list("insight_type", flat=True))
        self.assertIn("spending_pattern", types)
        self.assertIn("forecast", types)
        for insight in FinancialInsight.objects.filter(user=self.user):
            self.assertIn(DISCLAIMER, insight.description)
        forecast = FinancialInsight.objects.filter(user=self.user, insight_type="forecast").first()
        self.assertEqual(len(forecast.evidence["months"]), 4)

    def test_no_records_creates_no_insights(self):
        self.assertEqual(generate_insights(self.user), [])
        self.assertEqual(FinancialInsight.objects.filter(user=self.user).count(), 0)
