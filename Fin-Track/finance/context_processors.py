from django.conf import settings


def global_context(request):
    profile = getattr(request.user, "financial_profile", None) if getattr(request, "user", None) and request.user.is_authenticated else None
    return {
        "fintrack_currency": profile.currency if profile else getattr(settings, "DEFAULT_CURRENCY", "USD"),
        "fintrack_theme": profile.theme if profile else "midnight",
        "unread_notifications": request.user.notifications.filter(is_read=False).count() if getattr(request, "user", None) and request.user.is_authenticated else 0,
    }
