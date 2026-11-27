"""WSGI config for FinTrack Pro."""
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "fintrack_pro.settings")
application = get_wsgi_application()
