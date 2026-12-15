"""
Capa de Seguridad para APIs y Webhook del Chatbot CMS:
1. Validación HMAC-SHA256 en tiempo constante para el Webhook de Meta (X-Hub-Signature-256).
2. Autenticación JWT (Bearer Token HS256) para clientes SPA / integraciones.
3. Autenticación por API Key hasheada (X-API-Key) para sistemas externos del Círculo.
4. Control de acceso basado en Roles / Sectores (RBAC).
5. Rate Limiting específico para Login y Webhook.
6. Cabeceras HTTP de seguridad (CSP, X-Content-Type-Options, X-Frame-Options, Referrer-Policy).
7. Auditoría automática de llamadas API en ApiAuditLog.
"""

import hashlib
import hmac
import logging
import uuid
from datetime import timedelta

import jwt
from django.conf import settings
from django.contrib.auth.models import User
from django.utils import timezone
from rest_framework import authentication, exceptions, permissions
from rest_framework.throttling import SimpleRateThrottle

from bot.models import ApiAuditLog, ApiClientKey, OperadorPerfil

logger = logging.getLogger("bot.security")


# =====================================================================
# 1. VERIFICACIÓN HMAC-SHA256 DEL WEBHOOK DE META
# =====================================================================

def verificar_firma_meta(payload_bytes: bytes, firma_header: str | None) -> bool:
    """
    Valida que el payload crudo coincida con X-Hub-Signature-256 enviado por Meta.
    Utiliza comparación en tiempo constante (hmac.compare_digest) sobre bytes.
    """
    if not firma_header or not firma_header.startswith("sha256="):
        return False

    app_secret = getattr(settings, "META_APP_SECRET", "")
    if not app_secret:
        logger.error("META_APP_SECRET no configurado; rechazando evento por seguridad.")
        return False

    firma_recibida = firma_header[len("sha256="):].strip()
    firma_esperada = hmac.new(
        key=app_secret.encode("utf-8"),
        msg=payload_bytes,
        digestmod=hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(
        firma_esperada.encode("ascii"),
        firma_recibida.encode("utf-8", errors="ignore"),
    )


def calcular_firma_meta(payload_bytes: bytes) -> str:
    """Calcula el header X-Hub-Signature-256 válido (útil para pruebas internas)."""
    app_secret = getattr(settings, "META_APP_SECRET", "")
    digest = hmac.new(
        key=app_secret.encode("utf-8"),
        msg=payload_bytes,
        digestmod=hashlib.sha256,
    ).hexdigest()
    return f"sha256={digest}"


# =====================================================================
# 2. GENERACIÓN Y VALIDACIÓN DE TOKENS JWT (HS256)
# =====================================================================

def obtener_rol_usuario(user: User) -> str:
    if not user or not user.is_authenticated:
        return "ANON"
    if user.is_superuser:
        return "ADMIN"
    try:
        return user.perfil_cms.rol
    except OperadorPerfil.DoesNotExist:
        return "OPERADOR"


def generar_jwt_tokens(user: User) -> dict:
    """Emite par de tokens JWT (access + refresh) firmados con HS256."""
    ahora = timezone.now()
    rol = obtener_rol_usuario(user)

    access_payload = {
        "sub": str(user.id),
        "username": user.username,
        "rol": rol,
        "type": "access",
        "jti": uuid.uuid4().hex,
        "iat": int(ahora.timestamp()),
        "exp": int((ahora + timedelta(minutes=settings.JWT_ACCESS_TTL_MINUTES)).timestamp()),
    }
    refresh_payload = {
        "sub": str(user.id),
        "username": user.username,
        "type": "refresh",
        "jti": uuid.uuid4().hex,
        "iat": int(ahora.timestamp()),
        "exp": int((ahora + timedelta(hours=settings.JWT_REFRESH_TTL_HOURS)).timestamp()),
    }

    access_token = jwt.encode(access_payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    refresh_token = jwt.encode(refresh_payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "Bearer",
        "expires_in": settings.JWT_ACCESS_TTL_MINUTES * 60,
        "rol": rol,
    }


def decodificar_jwt(token: str, tipo_esperado: str = "access") -> dict:
    try:
        payload = jwt.decode(
            token,
            settings.JWT_SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
        )
    except jwt.ExpiredSignatureError as exc:
        raise exceptions.AuthenticationFailed("Token JWT expirado. Inicie sesión nuevamente.") from exc
    except jwt.InvalidTokenError as exc:
        raise exceptions.AuthenticationFailed("Token JWT inválido o manipulado.") from exc

    if payload.get("type") != tipo_esperado:
        raise exceptions.AuthenticationFailed("Tipo de token JWT incorrecto.")
    return payload


# =====================================================================
# 3. CLASES DE AUTENTICACIÓN DRF (JWT & API KEY)
# =====================================================================

class JWTAuthentication(authentication.BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith(f"{self.keyword} "):
            return None

        token = auth_header[len(self.keyword) + 1:].strip()
        if not token:
            return None

        payload = decodificar_jwt(token, tipo_esperado="access")
        try:
            user = User.objects.select_related("perfil_cms").get(id=int(payload["sub"]), is_active=True)
        except (User.DoesNotExist, ValueError) as exc:
            raise exceptions.AuthenticationFailed("Usuario no encontrado o inactivo.") from exc

        request._cms_auth_type = "JWT"
        return (user, payload)

    def authenticate_header(self, request):
        return self.keyword


class APIKeyAuthentication(authentication.BaseAuthentication):
    """Autentica integraciones institucionales mediante el header X-API-Key."""

    header_name = "X-API-Key"

    def authenticate(self, request):
        raw_key = request.headers.get(self.header_name, "").strip()
        if not raw_key:
            return None

        key_hash = hashlib.sha256(raw_key.encode("utf-8")).hexdigest()
        try:
            api_key = ApiClientKey.objects.select_related("creado_por").get(key_hash=key_hash)
        except ApiClientKey.DoesNotExist as exc:
            raise exceptions.AuthenticationFailed("API Key inválida.") from exc

        if not api_key.esta_vigente():
            raise exceptions.AuthenticationFailed("API Key revocada o expirada.")

        ApiClientKey.objects.filter(pk=api_key.pk).update(ultimo_uso=timezone.now())
        user = api_key.creado_por or User.objects.filter(is_superuser=True, is_active=True).first()
        if not user:
            raise exceptions.AuthenticationFailed("No hay cuenta técnica asociada a esta API Key.")

        request._cms_auth_type = f"API_KEY:{api_key.prefijo}"
        request._cms_api_key = api_key
        return (user, api_key)

    def authenticate_header(self, request):
        return self.header_name


# =====================================================================
# 4. PERMISOS RBAC (ROLES Y ÁREAS DEL CMS)
# =====================================================================

class IsAdminRole(permissions.BasePermission):
    message = "Acceso denegado: se requiere rol de Administrador (ADMIN)."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        api_key = getattr(request, "_cms_api_key", None)
        if api_key and api_key.scope != "FULL_ADMIN":
            return False
        return obtener_rol_usuario(request.user) == "ADMIN"


class IsOperatorOrAdmin(permissions.BasePermission):
    message = "Acceso denegado: cuenta sin permisos de operación."

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        api_key = getattr(request, "_cms_api_key", None)
        if api_key and api_key.scope == "READ_ONLY" and request.method not in permissions.SAFE_METHODS:
            return False
        return True


# =====================================================================
# 5. RATE LIMITING (ANTI-FUERZA BRUTA Y ANTI-FLOOD)
# =====================================================================

class LoginRateThrottle(SimpleRateThrottle):
    scope = "login"

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


class WebhookRateThrottle(SimpleRateThrottle):
    scope = "webhook"

    def get_cache_key(self, request, view):
        ident = self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


# =====================================================================
# 6. MIDDLEWARES DE SEGURIDAD HTTP Y AUDITORÍA
# =====================================================================

class SecurityHeadersMiddleware:
    """Agrega cabeceras defensivas OWASP a todas las respuestas HTTP."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response["X-Content-Type-Options"] = "nosniff"
        response["X-Frame-Options"] = "DENY"
        response["Referrer-Policy"] = "same-origin"
        response["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        response["Content-Security-Policy"] = (
            "default-src 'self'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com https://cdnjs.cloudflare.com; "
            "font-src 'self' https://fonts.gstatic.com https://cdnjs.cloudflare.com data:; "
            "script-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:;"
        )
        if request.path.startswith("/api/"):
            response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response["Pragma"] = "no-cache"
        return response


class ApiAuditMiddleware:
    """Registra en base de datos las llamadas a /api/ y /webhook/ para trazabilidad de seguridad."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/api/") or request.path.startswith("/webhook"):
            try:
                auth_type = getattr(request, "_cms_auth_type", None)
                if not auth_type:
                    if request.path.startswith("/webhook"):
                        auth_type = "HMAC_META"
                    elif getattr(request, "user", None) and request.user.is_authenticated:
                        auth_type = "SESSION"
                    else:
                        auth_type = "ANON"

                usuario = (
                    request.user.username
                    if getattr(request, "user", None) and request.user.is_authenticated
                    else "anonimo"
                )
                ip = (
                    request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[0].strip()
                    or request.META.get("REMOTE_ADDR", "")
                )
                ApiAuditLog.objects.create(
                    metodo=request.method[:10],
                    ruta=request.path[:220],
                    usuario=usuario[:100],
                    auth_tipo=auth_type[:30],
                    ip_origen=ip[:64],
                    status_code=response.status_code,
                    detalle=getattr(request, "_cms_audit_detail", "")[:255],
                )
            except Exception as exc:
                logger.warning("No se pudo registrar auditoría API: %s", exc)
        return response
