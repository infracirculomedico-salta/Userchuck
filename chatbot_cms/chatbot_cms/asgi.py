"""ASGI config for chatbot_cms project."""
import os
from django.core.asgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "chatbot_cms.settings")
application = get_wsgi_application()
