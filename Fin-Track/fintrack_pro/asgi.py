"""ASGI config for FinTrack Pro."""
import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "fintrack_pro.settings")
application = get_asgi_application()
