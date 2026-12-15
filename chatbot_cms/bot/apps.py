import logging
import re
from django.apps import AppConfig
from django.conf import settings
from django.db.backends.signals import connection_created

logger = logging.getLogger("bot.oracle")


def _configurar_esquema_oracle(sender, connection, **kwargs):
    """Si usamos Oracle y DB_SCHEMA difiere de DB_USER, establece CURRENT_SCHEMA al conectar."""
    if connection.vendor != "oracle":
        return
    schema = getattr(settings, "DB_SCHEMA", "") or ""
    db_user = (connection.settings_dict.get("USER") or "").strip()
    if schema and schema.lower() != db_user.lower() and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$#]*", schema):
        with connection.cursor() as cursor:
            cursor.execute(f"ALTER SESSION SET CURRENT_SCHEMA = {schema}")
        logger.debug("Oracle CURRENT_SCHEMA establecido a %s", schema)


class BotConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "bot"
    verbose_name = "Chatbot Institucional WhatsApp — CMS"

    def ready(self):
        connection_created.connect(_configurar_esquema_oracle, dispatch_uid="cms_oracle_schema")
