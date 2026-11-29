"""ASGI config for Offer Trust."""
import os
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "offer_trust.settings")
application = get_asgi_application()
