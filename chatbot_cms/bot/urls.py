"""Rutas Web y APIs REST del Chatbot Institucional CMS."""

from django.urls import path
from bot import views

urlpatterns = [
    # Vistas HTML del Portal
    path("", views.portal_view, name="portal"),
    path("login/", views.login_view, name="login"),

    # Webhook oficial Meta WhatsApp Cloud API (HMAC-SHA256)
    path("webhook", views.meta_webhook_view, name="meta_webhook"),
    path("webhook/", views.meta_webhook_view, name="meta_webhook_slash"),

    # API Autenticación (Session + JWT)
    path("api/auth/login", views.api_login, name="api_login"),
    path("api/auth/refresh", views.api_refresh_jwt, name="api_refresh"),
    path("api/auth/logout", views.api_logout, name="api_logout"),
    path("api/auth/me", views.api_me, name="api_me"),
    path("api/auth/cambiar-password", views.api_cambiar_mi_password, name="api_cambiar_mi_password"),

    # API Dashboard & Simulador del Bot
    path("api/dashboard/metricas", views.api_dashboard_metricas, name="api_dashboard_metricas"),
    path("api/simulador/mensaje", views.api_simulador_mensaje, name="api_simulador_mensaje"),
    path("api/simulador/reset", views.api_simulador_reset, name="api_simulador_reset"),

    # API Derivaciones / Expedientes
    path("api/tickets", views.api_tickets_list, name="api_tickets_list"),
    path("api/tickets/<int:ticket_id>/resolver", views.api_ticket_resolver, name="api_ticket_resolver"),
    path("api/tickets/<int:ticket_id>/estado", views.api_ticket_cambiar_estado, name="api_ticket_estado"),

    # API Conversaciones
    path("api/conversaciones", views.api_conversaciones_list, name="api_conversaciones_list"),
    path("api/conversaciones/<str:wa_id>", views.api_conversacion_detalle, name="api_conversacion_detalle"),

    # API Flujos, Contenidos y Convenios
    path("api/flujos", views.api_flujos_catalogo, name="api_flujos_catalogo"),
    path("api/contenidos/<int:contenido_id>", views.api_contenido_actualizar, name="api_contenido_actualizar"),
    path("api/obras-sociales", views.api_obra_social_upsert, name="api_obra_social_upsert"),
    path("api/configuracion", views.api_configuracion_actualizar, name="api_configuracion_actualizar"),

    # API Padrón de Socios
    path("api/socios", views.api_socios, name="api_socios"),

    # API Seguridad, API Keys, Usuarios y Auditoría (Solo ADMIN)
    path("api/seguridad/keys", views.api_seguridad_keys, name="api_seguridad_keys"),
    path("api/seguridad/keys/<int:key_id>/revocar", views.api_seguridad_revocar_key, name="api_seguridad_revocar"),
    path("api/usuarios", views.api_usuarios, name="api_usuarios"),
    path("api/usuarios/<int:user_id>/password", views.api_admin_cambiar_password_usuario, name="api_admin_cambiar_password_usuario"),
]
