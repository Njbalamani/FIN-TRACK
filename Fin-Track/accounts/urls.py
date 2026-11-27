from django.urls import path

from . import views

urlpatterns = [
    path("signup/", views.SignupView.as_view(), name="signup"),
    path("login/", views.FinTrackLoginView.as_view(), name="login"),
    path("logout/", views.FinTrackLogoutView.as_view(), name="logout"),
    path("profile/", views.ProfileView.as_view(), name="profile"),
    path("settings/", views.AccountSettingsView.as_view(), name="account_settings"),
    path("password/", views.FinTrackPasswordChangeView.as_view(), name="password_change"),
]
