"""
Vistas Web y APIs REST protegidas del Chatbot Institucional WhatsApp — CMS.
"""

import hmac
import json
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie
from rest_framework import permissions, status
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.response import Response

from bot.engine import ChatbotEngine
from bot.flow_catalog import MENU_PRINCIPAL, validar_limites_meta
from bot.oracle_prestadores import listar_prestadores_oracle
from bot.models import (
    ApiAuditLog,
    ApiClientKey,
    BotConfiguracion,
    ContenidoInstitucional,
    ConversacionBot,
    DerivacionTicket,
    EncuestaSatisfaccion,
    MensajeBot,
    ObraSocialEstado,
    OperadorPerfil,
    Socio,
)
from bot.security import (
    IsAdminRole,
    IsOperatorOrAdmin,
    LoginRateThrottle,
    WebhookRateThrottle,
    decodificar_jwt,
    generar_jwt_tokens,
    obtener_rol_usuario,
    verificar_firma_meta,
)

logger = logging.getLogger("bot.views")


# =====================================================================
# VISTAS HTML (ESTILO PORTAL WHATSAPP CMS)
# =====================================================================

@ensure_csrf_cookie
def login_view(request):
    if request.user.is_authenticated:
        return redirect("/")
    return render(request, "bot/login.html")


@ensure_csrf_cookie
@login_required(login_url="/login/")
def portal_view(request):
    return render(
        request,
        "bot/index.html",
        {
            "meta_line_display": settings.META_LINE_DISPLAY,
            "db_engine": "Oracle (OCI)" if settings.DATABASES["default"]["ENGINE"].endswith("oracle") else "SQLite Local (Django)",
        },
    )


# =====================================================================
# WEBHOOK OFICIAL DE META (PROTEGIDO CON VERIFY TOKEN + HMAC-SHA256)
# =====================================================================

@csrf_exempt
@api_view(["GET", "POST"])
@authentication_classes([])
@permission_classes([permissions.AllowAny])
@throttle_classes([WebhookRateThrottle])
def meta_webhook_view(request):
    """
    GET  /webhook -> Verificación inicial de Meta (hub.verify_token).
    POST /webhook -> Recepción de eventos firmados con X-Hub-Signature-256 (HMAC-SHA256).
    """
    if request.method == "GET":
        hub_mode = request.GET.get("hub.mode")
        hub_token = request.GET.get("hub.verify_token") or ""
        hub_challenge = request.GET.get("hub.challenge") or ""
        esperado = getattr(settings, "META_VERIFY_TOKEN", "")

        if (
            hub_mode == "subscribe"
            and esperado
            and hmac.compare_digest(hub_token.encode("utf-8"), esperado.encode("utf-8"))
        ):
            request._cms_audit_detail = "Webhook verificado OK"
            return HttpResponse(hub_challenge, content_type="text/plain", status=200)

        request._cms_audit_detail = "Verify token inválido"
        return HttpResponse("Forbidden", status=403)

    # POST: validar firma HMAC-SHA256 obligatoriamente antes de parsear
    raw_body = request.body
    firma = request.headers.get("X-Hub-Signature-256")
    if not verificar_firma_meta(raw_body, firma):
        request._cms_audit_detail = "Firma HMAC-SHA256 inválida o ausente"
        logger.warning("Webhook rechazado por firma HMAC inválida desde %s", request.META.get("REMOTE_ADDR"))
        return Response({"detail": "Firma X-Hub-Signature-256 inválida."}, status=status.HTTP_403_FORBIDDEN)

    try:
        data = json.loads(raw_body.decode("utf-8"))
    except ValueError:
        return Response({"detail": "Payload JSON malformado."}, status=status.HTTP_400_BAD_REQUEST)

    engine = ChatbotEngine()
    procesados = 0

    for entry in data.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            value = change.get("value", {}) or {}
            nombres = {}
            for c in value.get("contacts", []) or []:
                if c.get("wa_id"):
                    nombres[c["wa_id"]] = (c.get("profile") or {}).get("name", "")

            for msg in value.get("messages", []) or []:
                wa_id = msg.get("from", "")
                if not wa_id:
                    continue
                msg_id = msg.get("id", "")
                tipo = msg.get("type", "")
                texto = ""
                interactive_id = ""

                if tipo == "text":
                    texto = (msg.get("text") or {}).get("body", "")
                elif tipo == "interactive":
                    inter = msg.get("interactive") or {}
                    reply = inter.get("list_reply") or inter.get("button_reply") or {}
                    interactive_id = reply.get("id", "")
                    texto = reply.get("title", "")
                elif tipo == "button":
                    texto = (msg.get("button") or {}).get("text", "")

                engine.procesar_mensaje(
                    wa_id=wa_id,
                    texto=texto,
                    wa_name=nombres.get(wa_id, ""),
                    interactive_id=interactive_id,
                    wsp_msg_id=msg_id,
                )
                procesados += 1

    request._cms_audit_detail = f"Eventos procesados: {procesados}"
    return Response({"ok": True, "procesados": procesados}, status=status.HTTP_200_OK)


# =====================================================================
# AUTENTICACIÓN SEGURA (SESSION HTTPONLY + JWT BEARER)
# =====================================================================

@api_view(["POST"])
@authentication_classes([])
@permission_classes([permissions.AllowAny])
@throttle_classes([LoginRateThrottle])
def api_login(request):
    username = (request.data.get("username") or "").strip()
    password = request.data.get("password") or ""

    if not username or not password:
        return Response({"detail": "Debe ingresar usuario y contraseña."}, status=status.HTTP_400_BAD_REQUEST)

    user = authenticate(request, username=username, password=password)
    if not user or not user.is_active:
        request._cms_audit_detail = f"Login fallido para '{username}'"
        return Response({"detail": "Usuario o contraseña incorrectos."}, status=status.HTTP_401_UNAUTHORIZED)

    # Verificar perfil activo
    perfil, _ = OperadorPerfil.objects.get_or_create(
        user=user,
        defaults={"rol": "ADMIN" if user.is_superuser else "ATENCION_SOCIO"},
    )
    if not perfil.activo:
        return Response({"detail": "Esta cuenta se encuentra desactivada."}, status=status.HTTP_403_FORBIDDEN)

    login(request, user)
    perfil.ultimo_acceso = timezone.now()
    perfil.save(update_fields=["ultimo_acceso"])

    tokens = generar_jwt_tokens(user)
    request._cms_audit_detail = f"Login exitoso ({perfil.rol})"
    return Response(
        {
            "ok": True,
            "user": {
                "id": user.id,
                "username": user.username,
                "nombre": user.get_full_name() or user.username,
                "email": user.email,
                "rol": obtener_rol_usuario(user),
                "sector": perfil.sector_asignado,
            },
            **tokens,
        }
    )


@api_view(["POST"])
@authentication_classes([])
@permission_classes([permissions.AllowAny])
@throttle_classes([LoginRateThrottle])
def api_refresh_jwt(request):
    refresh_token = request.data.get("refresh_token") or ""
    if not refresh_token:
        return Response({"detail": "refresh_token requerido."}, status=status.HTTP_400_BAD_REQUEST)
    payload = decodificar_jwt(refresh_token, tipo_esperado="refresh")
    try:
        user = User.objects.get(id=int(payload["sub"]), is_active=True)
    except (User.DoesNotExist, ValueError):
        return Response({"detail": "Usuario inválido."}, status=status.HTTP_401_UNAUTHORIZED)
    return Response(generar_jwt_tokens(user))


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
def api_logout(request):
    logout(request)
    return Response({"ok": True})


@api_view(["GET"])
@permission_classes([permissions.IsAuthenticated])
def api_me(request):
    user = request.user
    rol = obtener_rol_usuario(user)
    perfil = getattr(user, "perfil_cms", None)
    return Response(
        {
            "id": user.id,
            "username": user.username,
            "nombre": user.get_full_name() or user.username,
            "email": user.email,
            "rol": rol,
            "sector": perfil.sector_asignado if perfil else "",
        }
    )


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
def api_cambiar_mi_password(request):
    """Permite al usuario autenticado cambiar su propia contraseña validando la actual."""
    actual = request.data.get("password_actual") or ""
    nueva = request.data.get("password_nueva") or ""
    confirm = request.data.get("password_confirmacion") or ""

    if not actual or not nueva:
        return Response({"detail": "Debe ingresar la contraseña actual y la nueva."}, status=status.HTTP_400_BAD_REQUEST)
    if not request.user.check_password(actual):
        request._cms_audit_detail = "Cambio de clave rechazado: clave actual incorrecta"
        return Response({"detail": "La contraseña actual es incorrecta."}, status=status.HTTP_400_BAD_REQUEST)
    if confirm and nueva != confirm:
        return Response({"detail": "La nueva contraseña y su confirmación no coinciden."}, status=status.HTTP_400_BAD_REQUEST)
    if len(nueva) < 8:
        return Response({"detail": "La nueva contraseña debe tener al menos 8 caracteres."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        validate_password(nueva, user=request.user)
    except DjangoValidationError as exc:
        return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

    request.user.set_password(nueva)
    request.user.save()
    update_session_auth_hash(request, request.user)
    tokens = generar_jwt_tokens(request.user)
    request._cms_audit_detail = f"Usuario '{request.user.username}' cambió su propia contraseña"
    return Response({"ok": True, "detail": "Contraseña actualizada correctamente.", **tokens})


# =====================================================================
# DASHBOARD Y MÉTRICAS DEL CHATBOT
# =====================================================================

@api_view(["GET"])
@permission_classes([IsOperatorOrAdmin])
def api_dashboard_metricas(request):
    total_conv = ConversacionBot.objects.count()
    verificadas = ConversacionBot.objects.filter(identidad_verificada=True).count()
    total_mensajes = MensajeBot.objects.count()
    mensajes_bot = MensajeBot.objects.filter(direccion="SALIENTE", enviado_por_bot=True).count()
    tickets_pendientes = DerivacionTicket.objects.filter(estado__in=["PENDIENTE", "EN_GESTION"]).count()
    tickets_alta = DerivacionTicket.objects.filter(prioridad="ALTA", estado__in=["PENDIENTE", "EN_GESTION"]).count()
    tickets_total = DerivacionTicket.objects.count()

    # Ventana 24h activas
    hace_24h = timezone.now() - timedelta(hours=24)
    ventanas_activas = ConversacionBot.objects.filter(ultimo_mensaje_entrante__gte=hace_24h).count()

    # Encuestas
    enc_counts = dict(EncuestaSatisfaccion.objects.values_list("calificacion").annotate(c=Count("id")))
    total_enc = sum(enc_counts.values())
    tasa_satisfaccion = round((enc_counts.get("EXCELENTE", 0) / total_enc) * 100, 1) if total_enc else 100.0

    # Derivaciones por sector
    por_sector = list(
        DerivacionTicket.objects.values("sector")
        .annotate(total=Count("id"), pendientes=Count("id", filter=Q(estado__in=["PENDIENTE", "EN_GESTION"])))
        .order_by("-total")
    )

    ultimos_tickets = [
        {
            "id": t.id,
            "expediente": t.expediente,
            "nombre_contacto": t.nombre_contacto,
            "wa_id": t.wa_id,
            "sector": t.sector,
            "sector_label": t.get_sector_display(),
            "prioridad": t.prioridad,
            "estado": t.estado,
            "motivo": t.motivo,
            "ventana_24h": t.conversacion.ventana_24h_activa,
            "creado_en": t.creado_en.strftime("%d/%m/%Y %H:%M"),
        }
        for t in DerivacionTicket.objects.select_related("conversacion").all()[:8]
    ]

    errores_meta = validar_limites_meta()
    config = BotConfiguracion.obtener()

    return Response(
        {
            "kpis": {
                "total_conversaciones": total_conv,
                "socios_verificados": verificadas,
                "total_mensajes": total_mensajes,
                "respuestas_bot": mensajes_bot,
                "tickets_pendientes": tickets_pendientes,
                "tickets_prioridad_alta": tickets_alta,
                "tickets_total": tickets_total,
                "ventanas_24h_activas": ventanas_activas,
                "tasa_satisfaccion": tasa_satisfaccion,
                "encuestas": {
                    "total": total_enc,
                    "excelente": enc_counts.get("EXCELENTE", 0),
                    "regular": enc_counts.get("REGULAR", 0),
                    "mala": enc_counts.get("MALA", 0),
                },
            },
            "por_sector": por_sector,
            "ultimos_tickets": ultimos_tickets,
            "cumplimiento_meta": {
                "valido": len(errores_meta) == 0,
                "errores": errores_meta,
                "dry_run_activo": config.modo_dry_run_meta,
                "integracion_oficial_activa": config.integracion_sistema_oficial,
                "horario_atencion": config.horario_atencion,
            },
        }
    )


# =====================================================================
# SIMULADOR INTERACTIVO EN VIVO DEL BOT
# =====================================================================

@api_view(["POST"])
@permission_classes([IsOperatorOrAdmin])
def api_simulador_mensaje(request):
    wa_id = (request.data.get("wa_id") or "5493875123456").strip()
    texto = (request.data.get("texto") or "").strip()
    interactive_id = (request.data.get("interactive_id") or "").strip()
    wa_name = (request.data.get("wa_name") or "Socio de Prueba").strip()

    if not texto and not interactive_id:
        return Response({"detail": "Debe enviar 'texto' o 'interactive_id'."}, status=status.HTTP_400_BAD_REQUEST)

    engine = ChatbotEngine(dry_run=True)
    resultado = engine.procesar_mensaje(
        wa_id=wa_id,
        texto=texto,
        wa_name=wa_name,
        interactive_id=interactive_id,
        ignorar_lista_blanca=True,
    )
    return Response(resultado)


@api_view(["POST"])
@permission_classes([IsOperatorOrAdmin])
def api_simulador_reset(request):
    wa_id = "".join(c for c in str(request.data.get("wa_id") or "5493875123456") if c.isdigit())
    conv = ConversacionBot.objects.filter(wa_id=wa_id).first()
    if conv:
        conv.mensajes.all().delete()
        conv.identidad_verificada = False
        conv.socio = None
        conv.verificada_en = None
        conv.estado_fsm = "INICIO"
        conv.menu_actual = ""
        conv.subopcion_actual = ""
        conv.contexto_json = {}
        conv.opt_out = False
        conv.save()
    return Response({"ok": True, "wa_id": wa_id})


# =====================================================================
# DERIVACIONES Y TICKETS POR ÁREA
# =====================================================================

@api_view(["GET"])
@permission_classes([IsOperatorOrAdmin])
def api_tickets_list(request):
    qs = DerivacionTicket.objects.select_related("conversacion", "socio", "asignado_a").all()
    sector = request.GET.get("sector", "").strip()
    estado_f = request.GET.get("estado", "").strip()
    prioridad = request.GET.get("prioridad", "").strip()
    busqueda = request.GET.get("busqueda", "").strip()

    if sector:
        qs = qs.filter(sector=sector)
    if estado_f:
        qs = qs.filter(estado=estado_f)
    if prioridad:
        qs = qs.filter(prioridad=prioridad)
    if busqueda:
        qs = qs.filter(
            Q(expediente__icontains=busqueda)
            | Q(nombre_contacto__icontains=busqueda)
            | Q(motivo__icontains=busqueda)
            | Q(wa_id__icontains=busqueda)
        )

    data = [
        {
            "id": t.id,
            "expediente": t.expediente,
            "wa_id": t.wa_id,
            "nombre_contacto": t.nombre_contacto,
            "dni_informado": t.dni_informado,
            "matricula_informada": t.matricula_informada,
            "sector": t.sector,
            "sector_label": t.get_sector_display(),
            "opcion_origen": t.opcion_origen,
            "prioridad": t.prioridad,
            "motivo": t.motivo,
            "estado": t.estado,
            "resolucion_detalle": t.resolucion_detalle,
            "notificado_al_socio": t.notificado_al_socio,
            "metodo_notificacion": t.metodo_notificacion,
            "ventana_24h_activa": t.conversacion.ventana_24h_activa,
            "tiempo_restante_24h": t.conversacion.tiempo_restante_24h,
            "asignado_a": t.asignado_a.username if t.asignado_a else "-",
            "creado_en": t.creado_en.strftime("%d/%m/%Y %H:%M"),
            "resuelto_en": t.resuelto_en.strftime("%d/%m/%Y %H:%M") if t.resuelto_en else "-",
        }
        for t in qs[:100]
    ]
    return Response({"tickets": data, "total": qs.count()})


@api_view(["POST"])
@permission_classes([IsOperatorOrAdmin])
def api_ticket_resolver(request, ticket_id: int):
    try:
        ticket = DerivacionTicket.objects.select_related("conversacion", "socio").get(pk=ticket_id)
    except DerivacionTicket.DoesNotExist:
        return Response({"detail": "Expediente no encontrado."}, status=status.HTTP_404_NOT_FOUND)

    detalle = (request.data.get("resolucion_detalle") or "").strip()
    if not detalle:
        return Response({"detail": "Debe ingresar el detalle de resolución."}, status=status.HTTP_400_BAD_REQUEST)

    engine = ChatbotEngine()
    resultado = engine.notificar_resolucion_ticket(ticket, request.user, detalle)
    return Response({"ok": True, "expediente": ticket.expediente, **resultado})


@api_view(["PATCH"])
@permission_classes([IsOperatorOrAdmin])
def api_ticket_cambiar_estado(request, ticket_id: int):
    try:
        ticket = DerivacionTicket.objects.get(pk=ticket_id)
    except DerivacionTicket.DoesNotExist:
        return Response({"detail": "Expediente no encontrado."}, status=status.HTTP_404_NOT_FOUND)

    nuevo_estado = (request.data.get("estado") or "").strip()
    if nuevo_estado not in dict(DerivacionTicket.ESTADOS):
        return Response({"detail": "Estado inválido."}, status=status.HTTP_400_BAD_REQUEST)

    ticket.estado = nuevo_estado
    ticket.asignado_a = request.user
    ticket.save(update_fields=["estado", "asignado_a", "actualizado_en"])
    return Response({"ok": True, "expediente": ticket.expediente, "estado": ticket.estado})


# =====================================================================
# CONVERSACIONES Y SESIONES DEL BOT
# =====================================================================

@api_view(["GET"])
@permission_classes([IsOperatorOrAdmin])
def api_conversaciones_list(request):
    convs = ConversacionBot.objects.select_related("socio").all()[:60]
    items = []
    for c in convs:
        ult = c.mensajes.order_by("-creado_en").first()
        items.append(
            {
                "wa_id": c.wa_id,
                "nombre": c.socio.nombre_completo if c.socio else (c.wa_name or f"+{c.wa_id}"),
                "matricula": c.socio.matricula if c.socio else "",
                "dni": c.socio.dni if c.socio else "",
                "identidad_verificada": c.identidad_verificada,
                "estado_fsm": c.estado_fsm,
                "opt_out": c.opt_out,
                "ventana_24h_activa": c.ventana_24h_activa,
                "tiempo_restante_24h": c.tiempo_restante_24h,
                "ultimo_mensaje": ult.texto[:90] if ult else "",
                "ultima_fecha": ult.creado_en.strftime("%d/%m %H:%M") if ult else "",
            }
        )
    return Response({"conversaciones": items})


@api_view(["GET"])
@permission_classes([IsOperatorOrAdmin])
def api_conversacion_detalle(request, wa_id: str):
    conv = ConversacionBot.objects.select_related("socio").filter(wa_id=wa_id).first()
    if not conv:
        return Response({"detail": "Conversación no encontrada."}, status=status.HTTP_404_NOT_FOUND)

    msgs = [
        {
            "id": m.id,
            "direccion": m.direccion,
            "tipo": m.tipo,
            "texto": m.texto,
            "payload_meta": m.payload_meta,
            "enviado_por_bot": m.enviado_por_bot,
            "estado_envio": m.estado_envio,
            "creado_en": m.creado_en.strftime("%d/%m/%Y %H:%M"),
        }
        for m in conv.mensajes.all()[:150]
    ]
    return Response(
        {
            "wa_id": conv.wa_id,
            "nombre": conv.socio.nombre_completo if conv.socio else (conv.wa_name or f"+{conv.wa_id}"),
            "identidad_verificada": conv.identidad_verificada,
            "estado_fsm": conv.estado_fsm,
            "ventana_24h_activa": conv.ventana_24h_activa,
            "tiempo_restante_24h": conv.tiempo_restante_24h,
            "opt_out": conv.opt_out,
            "socio": {
                "dni": conv.socio.dni,
                "matricula": conv.socio.matricula,
                "categoria": conv.socio.categoria,
                "estado_afiliacion": conv.socio.estado_afiliacion,
            }
            if conv.socio
            else None,
            "mensajes": msgs,
        }
    )


# =====================================================================
# FLUJOS, CONTENIDOS INSTITUCIONALES Y OBRAS SOCIALES
# =====================================================================

@api_view(["GET"])
@permission_classes([IsOperatorOrAdmin])
def api_flujos_catalogo(request):
    contenidos = [
        {
            "id": c.id,
            "clave": c.clave,
            "titulo": c.titulo,
            "seccion": c.seccion,
            "texto": c.texto,
            "fecha_vigencia": c.fecha_vigencia.isoformat() if c.fecha_vigencia else "",
            "requiere_vigencia": c.requiere_vigencia,
            "activo": c.activo,
        }
        for c in ContenidoInstitucional.objects.all()
    ]
    obras = [
        {
            "id": o.id,
            "codigo": o.codigo,
            "nombre": o.nombre,
            "estado": o.estado,
            "modalidad_trabajo": o.modalidad_trabajo,
            "observaciones": o.observaciones,
            "fecha_vigencia": o.fecha_vigencia.isoformat(),
        }
        for o in ObraSocialEstado.objects.all()
    ]
    cfg = BotConfiguracion.obtener()
    return Response(
        {
            "menu_principal": MENU_PRINCIPAL,
            "meta_validacion": {
                "ok": len(validar_limites_meta()) == 0,
                "errores": validar_limites_meta(),
            },
            "contenidos": contenidos,
            "obras_sociales": obras,
            "configuracion": {
                "horario_atencion": cfg.horario_atencion,
                "integracion_sistema_oficial": cfg.integracion_sistema_oficial,
                "encuesta_habilitada": cfg.encuesta_habilitada,
                "modo_dry_run_meta": cfg.modo_dry_run_meta,
                "lista_blanca_activa": cfg.lista_blanca_activa,
                "lista_blanca_numeros": cfg.lista_blanca_numeros,
                "minutos_expiracion_identidad": cfg.minutos_expiracion_identidad,
            },
        }
    )


@api_view(["PUT"])
@permission_classes([IsOperatorOrAdmin])
def api_contenido_actualizar(request, contenido_id: int):
    try:
        cont = ContenidoInstitucional.objects.get(pk=contenido_id)
    except ContenidoInstitucional.DoesNotExist:
        return Response({"detail": "Contenido no encontrado."}, status=status.HTTP_404_NOT_FOUND)

    cont.texto = (request.data.get("texto") or cont.texto).strip()
    fecha_vig = request.data.get("fecha_vigencia")
    if fecha_vig:
        cont.fecha_vigencia = fecha_vig
    cont.actualizado_por = request.user
    cont.save()
    return Response({"ok": True, "id": cont.id})


@api_view(["POST", "PUT"])
@permission_classes([IsOperatorOrAdmin])
def api_obra_social_upsert(request):
    codigo = (request.data.get("codigo") or "").strip().upper()
    nombre = (request.data.get("nombre") or "").strip()
    estado_os = (request.data.get("estado") or "ACTIVA").strip().upper()
    modalidad = (request.data.get("modalidad_trabajo") or "").strip()
    obs = (request.data.get("observaciones") or "").strip()
    fecha_vig = request.data.get("fecha_vigencia") or timezone.localdate()

    if not codigo or not nombre:
        return Response({"detail": "Código y nombre de obra social son obligatorios."}, status=status.HTTP_400_BAD_REQUEST)

    obj, created = ObraSocialEstado.objects.update_or_create(
        codigo=codigo,
        defaults={
            "nombre": nombre,
            "estado": estado_os if estado_os in dict(ObraSocialEstado.ESTADOS) else "ACTIVA",
            "modalidad_trabajo": modalidad,
            "observaciones": obs,
            "fecha_vigencia": fecha_vig,
        },
    )
    return Response({"ok": True, "created": created, "id": obj.id})


@api_view(["PUT"])
@permission_classes([IsAdminRole])
def api_configuracion_actualizar(request):
    cfg = BotConfiguracion.obtener()
    if "horario_atencion" in request.data:
        cfg.horario_atencion = str(request.data["horario_atencion"]).strip()[:200]
    if "integracion_sistema_oficial" in request.data:
        cfg.integracion_sistema_oficial = bool(request.data["integracion_sistema_oficial"])
    if "encuesta_habilitada" in request.data:
        cfg.encuesta_habilitada = bool(request.data["encuesta_habilitada"])
    if "modo_dry_run_meta" in request.data:
        cfg.modo_dry_run_meta = bool(request.data["modo_dry_run_meta"])
    if "lista_blanca_activa" in request.data:
        cfg.lista_blanca_activa = bool(request.data["lista_blanca_activa"])
    if "lista_blanca_numeros" in request.data:
        cfg.lista_blanca_numeros = str(request.data["lista_blanca_numeros"]).strip()
    cfg.save()
    return Response(
        {
            "ok": True,
            "modo_dry_run_meta": cfg.modo_dry_run_meta,
            "lista_blanca_activa": cfg.lista_blanca_activa,
            "lista_blanca_total": len(cfg.obtener_lista_blanca_limpia()),
        }
    )


# =====================================================================
# PADRÓN DE SOCIOS PARA VALIDACIÓN DNI + MATRÍCULA
# =====================================================================

@api_view(["GET", "POST"])
@permission_classes([IsOperatorOrAdmin])
def api_socios(request):
    if request.method == "GET":
        q = request.GET.get("busqueda", "").strip()
        prestadores_oracle, fuente = listar_prestadores_oracle(busqueda=q, limite=150)
        if fuente.startswith("ORACLE:"):
            return Response({"socios": prestadores_oracle, "fuente": fuente})

        qs = Socio.objects.all()
        if q:
            qs = qs.filter(
                Q(nombre_completo__icontains=q)
                | Q(dni__icontains=q)
                | Q(matricula__icontains=q)
                | Q(telefono_normalizado__icontains=q)
            )
        return Response(
            {
                "fuente": "BOT_SOCIO",
                "socios": [
                    {
                        "id": s.id,
                        "dni": s.dni,
                        "matricula": s.matricula,
                        "nombre_completo": s.nombre_completo,
                        "email": s.email,
                        "telefono_normalizado": s.telefono_normalizado,
                        "estado_afiliacion": s.estado_afiliacion,
                        "categoria": s.categoria,
                        "estado_consentimiento": s.estado_consentimiento,
                        "saldo_pendiente": float(s.saldo_pendiente),
                        "monto_ultima_liquidacion": float(s.monto_ultima_liquidacion),
                        "ultimo_periodo_facturado": s.ultimo_periodo_facturado,
                        "tramite_pendiente": s.tramite_pendiente,
                    }
                    for s in qs[:200]
                ]
            }
        )

    # POST: alta de socio
    dni = "".join(c for c in str(request.data.get("dni") or "") if c.isdigit())
    mat = "".join(c for c in str(request.data.get("matricula") or "") if c.isdigit())
    nombre = (request.data.get("nombre_completo") or "").strip()
    if not dni or not mat or not nombre:
        return Response({"detail": "DNI, Matrícula y Nombre Completo son obligatorios."}, status=status.HTTP_400_BAD_REQUEST)

    socio, created = Socio.objects.update_or_create(
        dni=dni,
        defaults={
            "matricula": mat,
            "nombre_completo": nombre.upper(),
            "email": (request.data.get("email") or "").strip(),
            "telefono_normalizado": (request.data.get("telefono_normalizado") or "").strip(),
            "estado_afiliacion": request.data.get("estado_afiliacion") or "ACTIVO",
            "categoria": request.data.get("categoria") or "Socio Titular",
            "saldo_pendiente": request.data.get("saldo_pendiente") or 0,
        },
    )
    return Response({"ok": True, "created": created, "id": socio.id}, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


# =====================================================================
# SEGURIDAD DE APIs, API KEYS, USUARIOS Y AUDITORÍA (SOLO ADMIN)
# =====================================================================

@api_view(["GET", "POST"])
@permission_classes([IsAdminRole])
def api_seguridad_keys(request):
    if request.method == "GET":
        keys = [
            {
                "id": k.id,
                "nombre": k.nombre,
                "prefijo": k.prefijo,
                "scope": k.scope,
                "activo": k.activo,
                "vigente": k.esta_vigente(),
                "expira_en": k.expira_en.strftime("%d/%m/%Y") if k.expira_en else "Sin vencimiento",
                "ultimo_uso": k.ultimo_uso.strftime("%d/%m/%Y %H:%M") if k.ultimo_uso else "Nunca",
                "creado_en": k.creado_en.strftime("%d/%m/%Y %H:%M"),
            }
            for k in ApiClientKey.objects.all()[:50]
        ]
        logs = [
            {
                "id": l.id,
                "metodo": l.metodo,
                "ruta": l.ruta,
                "usuario": l.usuario,
                "auth_tipo": l.auth_tipo,
                "ip_origen": l.ip_origen,
                "status_code": l.status_code,
                "detalle": l.detalle,
                "fecha": l.fecha.strftime("%d/%m/%Y %H:%M:%S"),
            }
            for l in ApiAuditLog.objects.all()[:60]
        ]
        cfg = BotConfiguracion.obtener()
        return Response(
            {
                "seguridad_estado": {
                    "hmac_meta_configurado": bool(settings.META_APP_SECRET),
                    "jwt_algoritmo": settings.JWT_ALGORITHM,
                    "jwt_ttl_minutos": settings.JWT_ACCESS_TTL_MINUTES,
                    "rate_limit_login": settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["login"],
                    "rate_limit_webhook": settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["webhook"],
                    "csrf_activo": True,
                    "headers_owasp": True,
                },
                "bot_operacion": {
                    "modo_dry_run_meta": cfg.modo_dry_run_meta,
                    "lista_blanca_activa": cfg.lista_blanca_activa,
                    "lista_blanca_numeros": cfg.lista_blanca_numeros,
                    "lista_blanca_total": len(cfg.obtener_lista_blanca_limpia()),
                    "horario_atencion": cfg.horario_atencion,
                },
                "api_keys": keys,
                "auditoria": logs,
            }
        )

    # Crear nueva API Key
    nombre = (request.data.get("nombre") or "").strip()
    scope = (request.data.get("scope") or "BOT_INTEGRATION").strip()
    dias = int(request.data.get("dias_vigencia") or 180)
    if not nombre:
        return Response({"detail": "Debe indicar un nombre para la API Key."}, status=status.HTTP_400_BAD_REQUEST)
    if scope not in dict(ApiClientKey.SCOPES):
        return Response({"detail": "Scope inválido."}, status=status.HTTP_400_BAD_REQUEST)

    obj, raw_token = ApiClientKey.crear_nueva(nombre=nombre, scope=scope, creado_por=request.user, dias_vigencia=dias)
    return Response(
        {
            "ok": True,
            "id": obj.id,
            "nombre": obj.nombre,
            "prefijo": obj.prefijo,
            "api_key": raw_token,
            "aviso": "Copie esta llave ahora: por seguridad no volverá a mostrarse en texto plano.",
        },
        status=status.HTTP_201_CREATED,
    )


@api_view(["POST"])
@permission_classes([IsAdminRole])
def api_seguridad_revocar_key(request, key_id: int):
    updated = ApiClientKey.objects.filter(pk=key_id).update(activo=False)
    if not updated:
        return Response({"detail": "API Key no encontrada."}, status=status.HTTP_404_NOT_FOUND)
    return Response({"ok": True})


@api_view(["GET", "POST"])
@permission_classes([IsAdminRole])
def api_usuarios(request):
    if request.method == "GET":
        users = User.objects.select_related("perfil_cms").order_by("username")
        return Response(
            {
                "usuarios": [
                    {
                        "id": u.id,
                        "username": u.username,
                        "nombre": u.get_full_name() or u.username,
                        "email": u.email,
                        "rol": obtener_rol_usuario(u),
                        "activo": u.is_active and (getattr(u, "perfil_cms", None).activo if hasattr(u, "perfil_cms") else True),
                        "ultimo_acceso": (
                            u.perfil_cms.ultimo_acceso.strftime("%d/%m/%Y %H:%M")
                            if hasattr(u, "perfil_cms") and u.perfil_cms.ultimo_acceso
                            else "Nunca"
                        ),
                    }
                    for u in users
                ]
            }
        )

    username = (request.data.get("username") or "").strip()
    nombre = (request.data.get("nombre") or "").strip()
    email = (request.data.get("email") or "").strip()
    rol = (request.data.get("rol") or "ATENCION_SOCIO").strip()
    password = request.data.get("password") or ""

    if not username or len(password) < 8:
        return Response({"detail": "Usuario requerido y contraseña mínimo 8 caracteres."}, status=status.HTTP_400_BAD_REQUEST)
    if User.objects.filter(username=username).exists():
        return Response({"detail": "El nombre de usuario ya existe."}, status=status.HTTP_400_BAD_REQUEST)

    partes = nombre.split(" ", 1)
    user = User.objects.create_user(
        username=username,
        email=email,
        password=password,
        first_name=partes[0] if partes else username,
        last_name=partes[1] if len(partes) > 1 else "",
    )
    OperadorPerfil.objects.create(user=user, rol=rol if rol in dict(OperadorPerfil.ROLES) else "ATENCION_SOCIO")
    return Response({"ok": True, "id": user.id}, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@permission_classes([IsAdminRole])
def api_admin_cambiar_password_usuario(request, user_id: int):
    """Permite a un ADMIN restablecer la contraseña de cualquier usuario del sistema."""
    try:
        target = User.objects.get(pk=user_id)
    except User.DoesNotExist:
        return Response({"detail": "Usuario no encontrado."}, status=status.HTTP_404_NOT_FOUND)

    nueva = request.data.get("password_nueva") or ""
    confirm = request.data.get("password_confirmacion") or ""

    if len(nueva) < 8:
        return Response({"detail": "La contraseña debe tener al menos 8 caracteres."}, status=status.HTTP_400_BAD_REQUEST)
    if confirm and nueva != confirm:
        return Response({"detail": "La nueva contraseña y su confirmación no coinciden."}, status=status.HTTP_400_BAD_REQUEST)

    try:
        validate_password(nueva, user=target)
    except DjangoValidationError as exc:
        return Response({"detail": " ".join(exc.messages)}, status=status.HTTP_400_BAD_REQUEST)

    target.set_password(nueva)
    target.save()
    if target.pk == request.user.pk:
        update_session_auth_hash(request, target)

    request._cms_audit_detail = f"ADMIN cambió contraseña de '{target.username}'"
    return Response({"ok": True, "username": target.username, "detail": f"Contraseña de '{target.username}' actualizada."})
