from django import forms
from django.contrib.auth.forms import PasswordChangeForm, UserCreationForm

from .models import FinancialProfile, User


class StyledFormMixin:
    def apply_styles(self):
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class UserRegistrationForm(StyledFormMixin, UserCreationForm):
    email = forms.EmailField(required=True, widget=forms.EmailInput(attrs={"placeholder": "you@example.com"}))

    class Meta:
        model = User
        fields = ("username", "full_name", "email", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_styles()


class ProfileForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = FinancialProfile
        fields = ("currency", "timezone", "theme", "monthly_income_target", "insights_enabled", "email_reminders")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_styles()


class FinTrackPasswordChangeForm(StyledFormMixin, PasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_styles()


class AccountForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = User
        fields = ("username", "full_name", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.apply_styles()
