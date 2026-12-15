"""
Cliente oficial de WhatsApp Cloud API (Meta v23.0) para el Chatbot CMS.
Incluye validación estricta de límites de Meta antes de enviar cualquier payload:
- List Messages: máx. 10 filas totales, título de fila <= 24 chars, descripción <= 72 chars, botón <= 20 chars.
- Reply Buttons: máx. 3 botones, título de botón <= 20 chars.
- Plantillas UTILITY para notificaciones fuera de ventana de 24 horas (evita error 131047).
"""

import logging
import time
import uuid
import requests
from django.conf import settings

logger = logging.getLogger("bot.meta_client")

MAX_LIST_ROWS = 10
MAX_LIST_ROW_TITLE = 24
MAX_LIST_ROW_DESC = 72
MAX_BUTTON_TEXT = 20
MAX_REPLY_BUTTONS = 3

HTTP_REINTENTABLES = (429, 500, 502, 503, 504)


def truncar(texto: str, maximo: int) -> str:
    texto = (texto or "").strip()
    if len(texto) <= maximo:
        return texto
    return texto[: maximo - 1].rstrip() + "…"


def construir_payload_texto(wa_id: str, cuerpo: str, context_msg_id: str | None = None) -> dict:
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": _normalizar_destino(wa_id),
        "type": "text",
        "text": {
            "preview_url": False,
            "body": cuerpo[:4096],
        },
    }
    if context_msg_id:
        payload["context"] = {"message_id": context_msg_id}
    return payload


def construir_payload_lista_interactiva(
    wa_id: str,
    cuerpo: str,
    texto_boton: str,
    secciones: list[dict],
    encabezado: str | None = None,
    pie: str | None = None,
) -> dict:
    """
    Construye un mensaje tipo interactive/list cumpliendo estrictamente
    los topes de caracteres y filas de WhatsApp Cloud API.
    """
    secciones_limpias = []
    total_filas = 0

    for sec in secciones:
        filas_limpias = []
        for fila in sec.get("rows", []):
            if total_filas >= MAX_LIST_ROWS:
                break
            titulo = truncar(fila["title"], MAX_LIST_ROW_TITLE)
            row_obj = {
                "id": str(fila["id"])[:200],
                "title": titulo,
            }
            desc = (fila.get("description") or "").strip()
            if desc:
                row_obj["description"] = truncar(desc, MAX_LIST_ROW_DESC)
            filas_limpias.append(row_obj)
            total_filas += 1

        if filas_limpias:
            secciones_limpias.append({
                "title": truncar(sec.get("title", "Opciones"), 24),
                "rows": filas_limpias,
            })

    interactive = {
        "type": "list",
        "body": {"text": cuerpo[:1024]},
        "action": {
            "button": truncar(texto_boton, MAX_BUTTON_TEXT),
            "sections": secciones_limpias,
        },
    }
    if encabezado:
        interactive["header"] = {"type": "text", "text": truncar(encabezado, 60)}
    if pie:
        interactive["footer"] = {"text": truncar(pie, 60)}

    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": _normalizar_destino(wa_id),
        "type": "interactive",
        "interactive": interactive,
    }


def construir_payload_botones_rapidos(
    wa_id: str,
    cuerpo: str,
    botones: list[dict],
    pie: str | None = None,
) -> dict:
    """
    Construye un mensaje interactive/button (máximo 3 botones, título <= 20 chars).
    """
    if len(botones) > MAX_REPLY_BUTTONS:
        raise ValueError(f"Meta permite máximo {MAX_REPLY_BUTTONS} botones rápidos por mensaje.")

    buttons_clean = []
    for btn in botones[:MAX_REPLY_BUTTONS]:
        buttons_clean.append({
            "type": "reply",
            "reply": {
                "id": str(btn["id"])[:256],
                "title": truncar(btn["title"], MAX_BUTTON_TEXT),
            },
        })

    interactive = {
        "type": "button",
        "body": {"text": cuerpo[:1024]},
        "action": {"buttons": buttons_clean},
    }
    if pie:
        interactive["footer"] = {"text": truncar(pie, 60)}

    return {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": _normalizar_destino(wa_id),
        "type": "interactive",
        "interactive": interactive,
    }


def construir_payload_plantilla_utility(
    wa_id: str,
    nombre_plantilla: str,
    parametros: dict | list | None = None,
    idioma: str = "es_AR",
) -> dict:
    """Construye payload de plantilla oficial aprobada (requerida si pasaron >24h)."""
    template = {
        "name": nombre_plantilla,
        "language": {"code": idioma},
    }
    if parametros:
        if isinstance(parametros, dict):
            params_list = [
                {"type": "text", "parameter_name": k, "text": " ".join(str(v).split())}
                for k, v in parametros.items()
            ]
        else:
            params_list = [{"type": "text", "text": " ".join(str(v).split())} for v in parametros]
        template["components"] = [{"type": "body", "parameters": params_list}]

    return {
        "messaging_product": "whatsapp",
        "to": _normalizar_destino(wa_id),
        "type": "template",
        "template": template,
    }


def _normalizar_destino(wa_id: str) -> str:
    limpio = "".join(ch for ch in str(wa_id) if ch.isdigit())
    return limpio


def enviar_payload_meta(payload: dict, dry_run: bool | None = None) -> tuple[bool, str]:
    """
    Envía un payload JSON oficial a WhatsApp Cloud API con backoff exponencial.
    Si `dry_run` es True (o no hay access token), simula el envío devolviendo un wamid local.
    """
    if dry_run is None:
        dry_run = getattr(settings, "META_DRY_RUN", True)

    token = getattr(settings, "META_ACCESS_TOKEN", "")
    phone_id = getattr(settings, "META_PHONE_NUMBER_ID", "")
    api_version = getattr(settings, "META_API_VERSION", "v23.0")

    if dry_run or not token or not phone_id:
        sim_id = f"wamid.SIM_{uuid.uuid4().hex[:18]}"
        logger.info("[DRY-RUN META] Payload listo para %s (%s) -> %s", payload.get("to"), payload.get("type"), sim_id)
        return True, sim_id

    url = f"https://graph.facebook.com/{api_version}/{phone_id}/messages"
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }

    respuesta = None
    for intento in range(3):
        try:
            respuesta = requests.post(url, headers=headers, json=payload, timeout=15)
        except requests.RequestException as exc:
            if intento == 2:
                return False, f"Error de conexión Meta: {exc}"
            time.sleep(2 ** intento)
            continue

        if respuesta.status_code not in HTTP_REINTENTABLES or intento == 2:
            break
        time.sleep(2 ** intento)

    try:
        data = respuesta.json()
    except ValueError:
        data = {}

    if respuesta and respuesta.ok:
        msg_id = (data.get("messages") or [{}])[0].get("id", "")
        return True, msg_id

    err = data.get("error", {}) if isinstance(data, dict) else {}
    code = err.get("code")
    msg = err.get("message") or (respuesta.text if respuesta else "Sin respuesta")
    if code == 131047:
        return False, "ERROR_131047: Ventana de 24 horas cerrada. Debe utilizarse una Plantilla Oficial UTILITY."
    return False, f"HTTP {respuesta.status_code if respuesta else 0}: {msg} (code={code})"
