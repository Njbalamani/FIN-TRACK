from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, LogoutView, PasswordChangeView
from django.urls import reverse_lazy
from django.views.generic import CreateView, UpdateView

from finance.models import AuditLog

from .forms import AccountForm, FinTrackPasswordChangeForm, ProfileForm, UserRegistrationForm
from .models import FinancialProfile, User


def log_profile_action(request, action, details):
    AuditLog.objects.create(
        user=request.user,
        action=action,
        model_name="FinancialProfile",
        object_id=str(request.user.pk),
        details=details,
        ip_address=getattr(request, "client_ip", None),
        user_agent=request.META.get("HTTP_USER_AGENT", "")[:500],
    )


class SignupView(CreateView):
    form_class = UserRegistrationForm
    template_name = "accounts/signup.html"
    success_url = reverse_lazy("dashboard")

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object)
        return response


class FinTrackLoginView(LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True


class FinTrackLogoutView(LogoutView):
    next_page = "login"


class ProfileView(LoginRequiredMixin, UpdateView):
    model = FinancialProfile
    form_class = ProfileForm
    template_name = "accounts/profile.html"
    success_url = reverse_lazy("profile")

    def get_object(self, queryset=None):
        obj, _ = FinancialProfile.objects.get_or_create(user=self.request.user)
        return obj

    def form_valid(self, form):
        response = super().form_valid(form)
        log_profile_action(self.request, "preferences_updated", {"currency": form.cleaned_data.get("currency")})
        return response


class AccountSettingsView(LoginRequiredMixin, UpdateView):
    model = User
    form_class = AccountForm
    template_name = "accounts/account_settings.html"
    success_url = reverse_lazy("profile")

    def get_object(self, queryset=None):
        return self.request.user


class FinTrackPasswordChangeView(LoginRequiredMixin, PasswordChangeView):
    form_class = FinTrackPasswordChangeForm
    template_name = "accounts/password_change.html"
    success_url = reverse_lazy("profile")

    def form_valid(self, form):
        response = super().form_valid(form)
        update_session_auth_hash(self.request, form.user)
        AuditLog.objects.create(
            user=self.request.user,
            action="update",
            model_name="User",
            object_id=str(self.request.user.pk),
            details={"action": "password_changed"},
            ip_address=getattr(self.request, "client_ip", None),
            user_agent=self.request.META.get("HTTP_USER_AGENT", "")[:500],
        )
        messages.success(self.request, "Your password has been changed.")
        return response
