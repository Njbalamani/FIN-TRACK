from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from finance.models import (
    ExpenseRecord,
    Notification,
    RecurringPayment,
    SavingsGoal,
)

User = get_user_model()
TODAY = timezone.localdate()


class SecurityFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="secure", email="secure@example.com", password="InitialPass123!")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_password_change_rejects_wrong_old_password(self):
        response = self.client.post(reverse("api-password-change"), {
            "old_password": "WrongPass123!", "new_password": "FreshPass123!",
        }, format="json")
        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("InitialPass123!"))

    def test_password_change_enforces_validators_and_updates_password(self):
        weak = self.client.post(reverse("api-password-change"), {
            "old_password": "InitialPass123!", "new_password": "123456789",
        }, format="json")
        self.assertEqual(weak.status_code, 400)
        response = self.client.post(reverse("api-password-change"), {
            "old_password": "InitialPass123!", "new_password": "FreshPass123!",
        }, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("FreshPass123!"))

    def test_password_change_page_renders_and_updates(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse("password_change"))
        self.assertEqual(page.status_code, 200)
        response = self.client.post(reverse("password_change"), {
            "old_password": "InitialPass123!",
            "new_password1": "FreshPass123!",
            "new_password2": "FreshPass123!",
        })
        self.assertEqual(response.status_code, 302)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("FreshPass123!"))


class GoalAndRecurringFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="flows", email="flows@example.com", password="StrongPass123!")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_goal_completion_creates_one_notification(self):
        goal = SavingsGoal.objects.create(user=self.user, name="Reserve", target_amount=Decimal("100.00"), starting_amount=Decimal("50.00"))
        response = self.client.post(reverse("api-contribution-list"), {
            "goal": goal.pk, "amount": "50.00", "date": TODAY.isoformat(),
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        goal.refresh_from_db()
        self.assertEqual(goal.status, "completed")
        self.assertEqual(Notification.objects.filter(user=self.user, notification_type="goal", related_data__goal_id=goal.pk).count(), 1)
        self.client.post(reverse("api-contribution-list"), {
            "goal": goal.pk, "amount": "10.00", "date": TODAY.isoformat(),
        }, format="json")
        self.assertEqual(Notification.objects.filter(user=self.user, notification_type="goal").count(), 1)

    def test_mark_paid_can_record_real_expense_without_duplicates(self):
        payment = RecurringPayment.objects.create(
            user=self.user, name="Cloud storage", amount=Decimal("12.00"),
            frequency="monthly", next_due_date=TODAY + timedelta(days=1),
        )
        response = self.client.post(reverse("api-recurring-paid", args=[payment.pk]), {
            "record_expense": True, "paid_date": TODAY.isoformat(),
        }, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(ExpenseRecord.objects.filter(user=self.user, merchant="Cloud storage").count(), 1)
        self.client.post(reverse("api-recurring-paid", args=[payment.pk]), {
            "record_expense": True, "paid_date": TODAY.isoformat(),
        }, format="json")
        self.assertEqual(ExpenseRecord.objects.filter(user=self.user, merchant="Cloud storage").count(), 1)


class ApiDocumentationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="docs", email="docs@example.com", password="StrongPass123!")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_schema_docs_and_v1_alias_are_available(self):
        anonymous = APIClient()
        schema = anonymous.get("/api/schema/")
        self.assertEqual(schema.status_code, 200)
        self.assertIn(b"openapi", schema.content)
        self.assertEqual(anonymous.get("/api/docs/").status_code, 200)
        self.assertEqual(anonymous.get("/api/redoc/").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/dashboard/").status_code, 200)
