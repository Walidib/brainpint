"""ASGI entry point, for running the platform under an ASGI server."""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "brainpint_platform.settings")

application = get_asgi_application()
