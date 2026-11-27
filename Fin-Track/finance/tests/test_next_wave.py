from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from finance.insights import DISCLAIMER
from finance.models import Budget, BudgetCategory, ExpenseRecord, IncomeRecord, RecurringPayment

User = get_user_model()
TODAY = timezone.localdate()


class DigestAndAnomalyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="digest", email="digest@example.com", password="StrongPass123!")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_digest_supports_week_and_month_and_uses_only_own_records(self):
        IncomeRecord.objects.create(user=self.user, source="Salary", amount=Decimal("1000.00"), date=TODAY)
        ExpenseRecord.objects.create(
            user=self.user,
            category=self.user.expense_categories.get(name="Food"),
            merchant="Market",
            amount=Decimal("200.00"),
            date=TODAY,
        )
        response = self.client.get(reverse("api-digest") + "?period=week")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["days"], 7)
        self.assertEqual(response.data["income"], 1000.0)
        self.assertEqual(response.data["expenses"], 200.0)
        self.assertEqual(response.data["net"], 800.0)
        self.assertEqual(response.data["notice"], DISCLAIMER)

        monthly = self.client.get(reverse("api-digest") + "?period=month")
        self.assertEqual(monthly.status_code, 200)
        self.assertEqual(monthly.data["days"], 30)

        invalid = self.client.get(reverse("api-digest") + "?period=year")
        self.assertEqual(invalid.status_code, 400)

    def test_spending_anomalies_detect_recent_spikes_only(self):
        category = self.user.expense_categories.get(name="Food")
        for days_ago in (40, 70, 100):
            ExpenseRecord.objects.create(
                user=self.user, category=category, merchant="Shop",
                amount=Decimal("10.00"), date=TODAY - timedelta(days=days_ago),
            )
        ExpenseRecord.objects.create(
            user=self.user, category=category, merchant="Shop",
            amount=Decimal("40.00"), date=TODAY,
        )
        response = self.client.get(reverse("api-spending-anomalies"))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["anomalies"][0]["category"], "Food")
        self.assertEqual(response.data["anomalies"][0]["current_30_days"], 40.0)
        self.assertEqual(response.data["anomalies"][0]["baseline_average_30_days"], 10.0)
        self.assertEqual(response.data["notice"], DISCLAIMER)


class RecurringControlTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="controls", password="StrongPass123!")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.payment = RecurringPayment.objects.create(
            user=self.user,
            name="Internet",
            amount=Decimal("50.00"),
            frequency="weekly",
            next_due_date=TODAY + timedelta(days=2),
            last_paid_date=TODAY - timedelta(days=5),
        )

    def test_pause_and_resume_change_status(self):
        url = reverse("api-recurring-pause", args=[self.payment.pk])
        response = self.client.post(url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], "paused")
        resumed = self.client.post(reverse("api-recurring-resume", args=[self.payment.pk]))
        self.assertEqual(resumed.status_code, 200)
        self.assertEqual(resumed.data["status"], "active")

    def test_skip_advances_due_date_without_recording_payment(self):
        response = self.client.post(reverse("api-recurring-skip", args=[self.payment.pk]))
        self.assertEqual(response.status_code, 200, response.data)
        self.payment.refresh_from_db()
        self.assertEqual(self.payment.next_due_date, TODAY + timedelta(days=9))
        self.assertEqual(self.payment.last_paid_date, TODAY - timedelta(days=5))
        self.assertEqual(self.user.expense_records.count(), 0)


class BudgetCopyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="budget-copy", password="StrongPass123!")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.previous_month = (TODAY.replace(day=1) - timedelta(days=1)).replace(day=1)

    def test_copy_previous_clones_budget_and_allocations_once(self):
        source = Budget.objects.create(
            user=self.user, month=self.previous_month, name="Monthly plan", total_limit=Decimal("1000.00"),
        )
        BudgetCategory.objects.create(
            budget=source, category=self.user.expense_categories.get(name="Food"), limit=Decimal("300.00"),
        )
        response = self.client.post(
            reverse("api-budget-copy-previous"), {"month": TODAY.isoformat()}, format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        created = Budget.objects.get(user=self.user, month=TODAY.replace(day=1))
        self.assertEqual(created.total_limit, Decimal("1000.00"))
        self.assertEqual(created.budget_categories.count(), 1)
        self.assertNotEqual(created.pk, source.pk)
        duplicate = self.client.post(
            reverse("api-budget-copy-previous"), {"month": TODAY.isoformat()}, format="json",
        )
        self.assertEqual(duplicate.status_code, 400)

    def test_copy_previous_returns_400_without_source(self):
        response = self.client.post(reverse("api-budget-copy-previous"), {}, format="json")
        self.assertEqual(response.status_code, 400)


class TokenAPITests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="tokens", password="StrongPass123!")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)

    def test_create_list_and_revoke_personal_token(self):
        created = self.client.post(reverse("api-token-list"))
        self.assertEqual(created.status_code, 201, created.data)
        self.assertTrue(created.data["key"])
        self.assertIn("...", created.data["masked_key"])

        listed = self.client.get(reverse("api-token-list"))
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.data), 1)
        self.assertNotEqual(listed.data[0]["masked_key"], created.data["key"])
        self.assertNotIn("key", listed.data[0])

        revoked = self.client.delete(reverse("api-token-revoke"))
        self.assertEqual(revoked.status_code, 200)
        self.assertEqual(self.client.get(reverse("api-token-list")).data, [])


class DigestCommandTests(TestCase):
    def test_send_digests_respects_opt_out_and_dry_run(self):
        opted_in = User.objects.create_user(username="optin", email="optin@example.com", password="StrongPass123!")
        opted_out = User.objects.create_user(username="optout", email="optout@example.com", password="StrongPass123!")
        opted_out.financial_profile.email_reminders = False
        opted_out.financial_profile.save(update_fields=["email_reminders"])

        with patch("finance.management.commands.send_digests.send_mail") as send:
            call_command("send_digests", "--period", "month")
            self.assertEqual(send.call_count, 1)
            self.assertEqual(send.call_args.args[3], [opted_in.email])
            self.assertIn("monthly digest", send.call_args.args[0])

        with patch("finance.management.commands.send_digests.send_mail") as send:
            call_command("send_digests", "--dry-run")
            self.assertEqual(send.call_count, 0)
