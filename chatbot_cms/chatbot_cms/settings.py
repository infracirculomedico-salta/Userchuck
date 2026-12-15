"""
Configuración de Django para el Chatbot Institucional WhatsApp
Círculo Médico de Salta (CMS).

Reutiliza automáticamente la configuración de Meta y Oracle del proyecto
Userchuck si existe, manteniendo aislamiento total y seguridad reforzada.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
USERCHUCK_DIR = BASE_DIR.parent

# Cargar variables de entorno en orden de prioridad (producción OCI -> local)
for env_path in [
    BASE_DIR / ".env",
    Path("/opt/userchuck/config/meta.env"),
    Path("/opt/userchuck/config/database.env"),
    Path("/opt/userchuck/sender/config/whatsapp.env"),
    USERCHUCK_DIR / "config" / "meta.env",
    USERCHUCK_DIR / "config" / "database.env",
    USERCHUCK_DIR / "config.copia" / "meta.env",
    USERCHUCK_DIR / "config.copia" / "database.env",
    USERCHUCK_DIR / "sender" / "config" / "whatsapp.env",
]:
    if env_path.exists():
        load_dotenv(env_path, override=False)

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    os.environ.get("PORTAL_SECRET_KEY", "cirmedsa_chatbot_django_secret_2026_hmac_jwt_key_!@#987"),
)

DEBUG = os.environ.get("DJANGO_DEBUG", "True").lower() in ("1", "true", "yes")

ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost,0.0.0.0,testserver,*").split(",")
    if h.strip()
]

CSRF_TRUSTED_ORIGINS = [
    o.strip()
    for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",")
    if o.strip()
]

# Aplicaciones instaladas
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "bot.apps.BotConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "bot.security.SecurityHeadersMiddleware",
    "bot.security.ApiAuditMiddleware",
]

# Activar WhiteNoise automáticamente en producción (OCI / gunicorn) si está instalado
try:
    import whitenoise  # noqa: F401
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
except ImportError:
    pass

ROOT_URLCONF = "chatbot_cms.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "bot" / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "chatbot_cms.wsgi.application"
ASGI_APPLICATION = "chatbot_cms.asgi.application"

# Base de datos (SQLite por defecto en desarrollo; Oracle OCI activable con DJANGO_DB_ENGINE=oracle)
DB_ENGINE_MODE = os.environ.get("DJANGO_DB_ENGINE", "sqlite").lower()
DB_SCHEMA = os.environ.get("DB_SCHEMA", "").strip()
ORACLE_LIB_DIR = os.environ.get("ORACLE_LIB_DIR", "/usr/lib/oracle/21/client64/lib")

if DB_ENGINE_MODE == "oracle":
    import oracledb

    if ORACLE_LIB_DIR and os.path.exists(ORACLE_LIB_DIR):
        try:
            oracledb.init_oracle_client(lib_dir=ORACLE_LIB_DIR)
        except oracledb.ProgrammingError:
            pass  # Ya inicializado en este proceso

    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.oracle",
            "NAME": os.environ.get("DB_DSN", "10.1.0.132:1521/pdbcms.sub05141753540.vcnproduccion.oraclevcn.com"),
            "USER": os.environ.get("DB_USER", "sistema"),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "CONN_MAX_AGE": 60,
            "OPTIONS": {
                "threaded": True,
            },
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "chatbot_cms.sqlite3",
        }
    }

# Cache en memoria para Rate Limiting y protección contra fuerza bruta
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "cirmedsa-chatbot-cache",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "es-ar"
TIME_ZONE = "America/Argentina/Salta"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "bot" / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# =====================================================================
# SEGURIDAD DE SESIONES, COOKIES Y APIs
# =====================================================================
SESSION_COOKIE_NAME = "cms_chatbot_session"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 12  # 12 horas
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True

# JWT Configuration
JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", SECRET_KEY)
JWT_ALGORITHM = "HS256"
JWT_ACCESS_TTL_MINUTES = int(os.environ.get("JWT_ACCESS_TTL_MINUTES", "60"))
JWT_REFRESH_TTL_HOURS = int(os.environ.get("JWT_REFRESH_TTL_HOURS", "24"))

# Django REST Framework con seguridad estricta por defecto
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "bot.security.JWTAuthentication",
        "bot.security.APIKeyAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": os.environ.get("RATE_LIMIT_ANON", "30/minute"),
        "user": os.environ.get("RATE_LIMIT_USER", "180/minute"),
        "login": os.environ.get("RATE_LIMIT_LOGIN", "10/minute"),
        "webhook": os.environ.get("RATE_LIMIT_WEBHOOK", "300/minute"),
    },
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
}

# =====================================================================
# CONFIGURACIÓN META WHATSAPP CLOUD API
# =====================================================================
META_ACCESS_TOKEN = os.environ.get("META_ACCESS_TOKEN", "")
META_PHONE_NUMBER_ID = os.environ.get("META_PHONE_NUMBER_ID", "1348711661654567")
META_API_VERSION = os.environ.get("META_API_VERSION", "v23.0")
META_APP_SECRET = os.environ.get("META_APP_SECRET", "")
META_VERIFY_TOKEN = os.environ.get("META_VERIFY_TOKEN", "cirmedsa_wh_7Kq2Xm9Tz4Rb8Vn5Lc3Hd6Ws")
META_LINE_DISPLAY = os.environ.get("META_LINE_DISPLAY", "+54 9 387 211-1029")
META_DRY_RUN = os.environ.get("META_DRY_RUN", "True").lower() in ("1", "true", "yes")

# Plantillas UTILITY aprobadas para seguimiento fuera de ventana 24h
META_TEMPLATE_SEGUIMIENTO = os.environ.get("META_TEMPLATE_SEGUIMIENTO", "confirmacion_recepcion_solicitud")
META_TEMPLATE_AVISO = os.environ.get("META_TEMPLATE_AVISO", "aviso_institucional_general")

# Archivo CSV de padrón compartido con Userchuck (prioriza padrón real en OCI si existe)
_csv_candidatos = [
    Path("/opt/userchuck/contactos/Consentimientos_Wpp.csv"),
    USERCHUCK_DIR / "contactos" / "Consentimientos_Wpp.csv",
    USERCHUCK_DIR / "contactos" / "socios_ejemplo_cms.csv",
]
SOCIOS_CSV_DEFAULT = next((p for p in _csv_candidatos if p.exists()), _csv_candidatos[-1])

# Configuración de logging
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
}
