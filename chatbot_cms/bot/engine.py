"""
Motor Conversacional (FSM) del Chatbot Institucional WhatsApp — Círculo Médico de Salta.

Implementa:
1. Comandos globales obligatorios Meta: BAJA/STOP (opt-out), ALTA (re-opt-in), MENU/0, HUMANO/OPERADOR.
2. Identificación estricta previa al menú principal: solicita DNI y Matrícula Profesional (MP).
   - Si no es socio o falla la validación, bloquea el menú general y ofrece derivación a Atención al Socio.
3. Menú principal de 8 opciones y submenús de 2ª recepción en formato Híbrido:
   - Envía Listas Interactivas oficiales de Meta (título <= 24 chars + descripción <= 72 chars)
   - Acepta tanto taps en lista como texto numérico ("1".."8") o palabras clave.
4. Cumplimiento estricto de todas las reglas del PDF:
   - Saldos solo con identidad validada + integración oficial activa.
   - Pagos informados sin confirmar acreditación.
   - Convenios con fecha de vigencia; escalamiento para casos particulares.
   - Beneficios SIN Swiss Medical ni alta/baja de familiares (con desvío controlado).
   - Trámites sin emitir certificados ni otorgar subsidios automáticamente.
   - Predios/Sedes sin confirmar disponibilidad ni reservas automáticamente.
   - Expedientes CMS-YYYY-NNNN para reclamos y derivaciones, con Prioridad ALTA ante urgencias.
   - Horarios de atención reales sin prometer plazos no definidos, evitando que el socio repita sus datos.
5. Encuesta de 3 botones dentro de la ventana 24h; y al resolver derivaciones fuera de 24h, envío automático
   de Plantilla Oficial UTILITY (sin texto libre ni encuesta paga).
"""

import logging
import re
from datetime import timedelta
from django.conf import settings
from django.utils import timezone

from bot.flow_catalog import (
    BENEFICIOS_EXCLUSIONES_KEYWORDS,
    MENU_PRINCIPAL,
    URGENCIA_KEYWORDS,
    obtener_opcion_principal,
    obtener_subopcion,
)
from bot.meta_client import (
    construir_payload_botones_rapidos,
    construir_payload_lista_interactiva,
    construir_payload_plantilla_utility,
    construir_payload_texto,
    enviar_payload_meta,
)
from bot.models import (
    BotConfiguracion,
    ContenidoInstitucional,
    ConversacionBot,
    DerivacionTicket,
    EncuestaSatisfaccion,
    MensajeBot,
    ObraSocialEstado,
    Socio,
)
from bot.oracle_prestadores import buscar_prestador_por_dni_matricula

logger = logging.getLogger("bot.engine")


def _solo_digitos(valor: str) -> str:
    return re.sub(r"\D+", "", valor or "")


def _es_urgente(texto: str) -> bool:
    low = (texto or "").lower()
    return any(kw in low for kw in URGENCIA_KEYWORDS)


def _contiene_exclusion_beneficios(texto: str) -> bool:
    low = (texto or "").lower()
    return any(kw in low for kw in BENEFICIOS_EXCLUSIONES_KEYWORDS)


class ChatbotEngine:
    """Procesa mensajes entrantes, actualiza la FSM y despacha respuestas Meta-compliant."""

    def __init__(self, dry_run: bool | None = None):
        self.config = BotConfiguracion.obtener()
        self.dry_run = self.config.modo_dry_run_meta if dry_run is None else dry_run

    def _despachar(self, conv: ConversacionBot, payload: dict, texto_visible: str, tipo_log: str) -> MensajeBot:
        ok, wamid = enviar_payload_meta(payload, dry_run=self.dry_run)
        msg = MensajeBot.objects.create(
            conversacion=conv,
            direccion="SALIENTE",
            tipo=tipo_log,
            texto=texto_visible,
            payload_meta=payload,
            wsp_msg_id=wamid if ok else "",
            estado_envio="sent" if ok else f"error: {wamid[:24]}",
            enviado_por_bot=True,
        )
        return msg

    def _enviar_texto(self, conv: ConversacionBot, texto: str) -> MensajeBot:
        payload = construir_payload_texto(conv.wa_id, texto)
        return self._despachar(conv, payload, texto, "text")

    def _enviar_menu_principal(self, conv: ConversacionBot, saludo_extra: str = "") -> MensajeBot:
        conv.estado_fsm = "MENU_PRINCIPAL"
        conv.menu_actual = ""
        conv.subopcion_actual = ""
        conv.save(update_fields=["estado_fsm", "menu_actual", "subopcion_actual", "ultimo_mensaje_en"])

        nombre = conv.socio.nombre_completo if conv.socio else (conv.wa_name or "Socio/a")
        lineas = [
            f"{saludo_extra}¡Hola Dr./Dra. {nombre}!" if saludo_extra else f"Menú principal — Dr./Dra. {nombre}",
            "Soy el asistente virtual del *Círculo Médico de Salta*.",
            "Seleccioná una opción de la lista o respondé con el número (1 al 8):",
        ]
        for op in MENU_PRINCIPAL:
            lineas.append(f"{op['full_title']}")
        cuerpo = "\n".join(lineas)

        filas = [
            {"id": op["id"], "title": op["title"], "description": op["description"]}
            for op in MENU_PRINCIPAL
        ]
        payload = construir_payload_lista_interactiva(
            wa_id=conv.wa_id,
            encabezado="Círculo Médico de Salta",
            cuerpo=cuerpo,
            texto_boton="Ver menú (1-8)",
            pie="Escribí MENU, HUMANO o BAJA en cualquier momento",
            secciones=[{"title": "Atención al Socio", "rows": filas}],
        )
        return self._despachar(conv, payload, cuerpo, "interactive_list")

    def _enviar_submenu(self, conv: ConversacionBot, opcion: dict) -> MensajeBot:
        conv.estado_fsm = "SUBMENU"
        conv.menu_actual = opcion["num"]
        conv.subopcion_actual = ""
        conv.save(update_fields=["estado_fsm", "menu_actual", "subopcion_actual", "ultimo_mensaje_en"])

        lineas = [
            f"*{opcion['full_title']}*",
            "Elegí una subopción de la lista o escribí el número correspondiente:",
        ]
        for sub in opcion["submenus"]:
            lineas.append(f"• {sub['num']}. {sub['full_title']}")
        lineas.append("_(Respondé 0 o MENU para volver al menú principal)_")
        cuerpo = "\n".join(lineas)

        filas = [
            {"id": sub["id"], "title": sub["title"], "description": sub["description"]}
            for sub in opcion["submenus"]
        ]
        payload = construir_payload_lista_interactiva(
            wa_id=conv.wa_id,
            encabezado=opcion["title"],
            cuerpo=cuerpo,
            texto_boton="Elegir opción",
            pie="0 / MENU para volver • HUMANO para operador",
            secciones=[{"title": opcion["title"][:24], "rows": filas}],
        )
        return self._despachar(conv, payload, cuerpo, "interactive_list")

    def _disparar_encuesta_o_continuar(self, conv: ConversacionBot, opcion_evaluada: str = "") -> MensajeBot:
        """
        Paso 4 del Flujo Operativo: si la consulta se resuelve y la ventana 24h está activa,
        dispara encuesta con 3 botones rápidos (Meta compliant); si no, ofrece volver al menú o finalizar.
        """
        if self.config.encuesta_habilitada and conv.ventana_24h_activa:
            conv.estado_fsm = "ESPERANDO_ENCUESTA"
            ctx = conv.contexto_json or {}
            ctx["opcion_evaluada"] = opcion_evaluada
            conv.contexto_json = ctx
            conv.save(update_fields=["estado_fsm", "contexto_json", "ultimo_mensaje_en"])

            cuerpo = "¿Cómo calificarías la atención recibida en esta consulta?"
            payload = construir_payload_botones_rapidos(
                wa_id=conv.wa_id,
                cuerpo=cuerpo,
                botones=[
                    {"id": "ENC_EXCELENTE", "title": "Excelente"},
                    {"id": "ENC_REGULAR", "title": "Regular"},
                    {"id": "ENC_MALA", "title": "Mala"},
                ],
                pie="Tu opinión nos ayuda a mejorar el servicio del CMS",
            )
            return self._despachar(conv, payload, cuerpo, "interactive_buttons")

        return self._ofrecer_volver_o_finalizar(conv)

    def _ofrecer_volver_o_finalizar(self, conv: ConversacionBot, prefijo: str = "") -> MensajeBot:
        conv.estado_fsm = "ESPERANDO_CONTINUAR"
        conv.save(update_fields=["estado_fsm", "ultimo_mensaje_en"])
        cuerpo = f"{prefijo}¿Deseás realizar otra consulta o finalizar?"
        payload = construir_payload_botones_rapidos(
            wa_id=conv.wa_id,
            cuerpo=cuerpo,
            botones=[
                {"id": "CMD_MENU", "title": "Menú principal"},
                {"id": "CMD_FINALIZAR", "title": "Finalizar"},
            ],
            pie="Círculo Médico de Salta",
        )
        return self._despachar(conv, payload, cuerpo, "interactive_buttons")

    def _obtener_contenido(self, clave: str, incluir_vigencia: bool = False) -> str:
        cont = ContenidoInstitucional.objects.filter(clave=clave, activo=True).first()
        if not cont:
            return "La información solicitada se encuentra en actualización. Podés solicitar derivación con un operador."
        texto = cont.texto
        if (incluir_vigencia or cont.requiere_vigencia) and cont.fecha_vigencia:
            texto += f"\n\n📅 _Información vigente al {cont.fecha_vigencia.strftime('%d/%m/%Y')} (validada por el área competente)._"
        return texto

    def _registrar_derivacion(
        self,
        conv: ConversacionBot,
        sector: str,
        motivo: str,
        opcion_origen: str,
        prioridad_forzada: str | None = None,
    ) -> tuple[DerivacionTicket, list[MensajeBot]]:
        prioridad = prioridad_forzada or ("ALTA" if _es_urgente(motivo) else "NORMAL")
        expediente = DerivacionTicket.generar_expediente()

        ctx = conv.contexto_json or {}
        dni_val = conv.socio.dni if conv.socio else ctx.get("dni_intentado", "")
        mat_val = conv.socio.matricula if conv.socio else ctx.get("matricula_intentada", "")
        nombre_val = conv.socio.nombre_completo if conv.socio else (conv.wa_name or f"Contacto +{conv.wa_id}")

        ticket = DerivacionTicket.objects.create(
            expediente=expediente,
            conversacion=conv,
            socio=conv.socio,
            wa_id=conv.wa_id,
            nombre_contacto=nombre_val,
            dni_informado=dni_val,
            matricula_informada=mat_val,
            sector=sector,
            opcion_origen=opcion_origen,
            prioridad=prioridad,
            motivo=motivo,
            estado="PENDIENTE",
        )

        sector_label = dict(DerivacionTicket.SECTORES).get(sector, sector)
        aviso_prioridad = "\n🚨 *Clasificado con PRIORIDAD ALTA* para atención rápida por el responsable designado." if prioridad == "ALTA" else ""
        resumen = (
            f"✅ Registramos tu solicitud y la derivamos al sector *{sector_label}*.\n\n"
            f"📌 *Nº de Expediente:* `{expediente}`\n"
            f"👤 *Datos ya adjuntados:* {nombre_val}"
            + (f" (MP {mat_val} / DNI {dni_val})" if mat_val or dni_val else "")
            + f"\n📝 *Motivo:* {motivo}"
            + aviso_prioridad
            + f"\n\n🕒 *Horario de atención:* {self.config.horario_atencion}\n"
            f"ℹ️ Te informaremos el estado por este medio en cuanto el área revise tu gestión (no necesitarás repetir tus datos)."
        )

        respuestas = [self._enviar_texto(conv, resumen)]
        if conv.identidad_verificada:
            respuestas.append(self._ofrecer_volver_o_finalizar(conv, prefijo="Tu derivación ya quedó registrada. "))
        else:
            conv.estado_fsm = "DERIVADO_HUMANO"
            conv.save(update_fields=["estado_fsm", "ultimo_mensaje_en"])
        return ticket, respuestas

    # -----------------------------------------------------------------
    # PROCESAMIENTO PRINCIPAL DE MENSAJES ENTRANTES
    # -----------------------------------------------------------------

    def procesar_mensaje(
        self,
        wa_id: str,
        texto: str,
        wa_name: str = "",
        interactive_id: str = "",
        wsp_msg_id: str = "",
        ignorar_lista_blanca: bool = False,
    ) -> dict:
        """
        Punto único de entrada tanto para el Webhook oficial de Meta como
        para el Simulador Interactivo del portal Django.
        """
        wa_id_clean = _solo_digitos(wa_id)
        conv, _ = ConversacionBot.objects.get_or_create(
            wa_id=wa_id_clean,
            defaults={"wa_name": wa_name[:120]},
        )
        if wa_name and conv.wa_name != wa_name[:120]:
            conv.wa_name = wa_name[:120]

        conv.ultimo_mensaje_entrante = timezone.now()
        conv.save(update_fields=["wa_name", "ultimo_mensaje_entrante", "ultimo_mensaje_en"])

        # Guardar mensaje entrante (siempre se audita, incluso si el número no está en lista blanca)
        MensajeBot.objects.create(
            conversacion=conv,
            direccion="ENTRANTE",
            tipo="interactive" if interactive_id else "text",
            texto=texto or interactive_id,
            payload_meta={"interactive_id": interactive_id, "body": texto},
            wsp_msg_id=wsp_msg_id,
            estado_envio="recibido",
            enviado_por_bot=False,
        )

        # Control de Lista Blanca para pruebas seguras con el número real de WhatsApp
        if not ignorar_lista_blanca and self.config.lista_blanca_activa:
            if not self.config.numero_en_lista_blanca(wa_id_clean):
                logger.info(
                    "[LISTA BLANCA] Mensaje de +%s registrado en historial, sin respuesta automática del bot.",
                    wa_id_clean,
                )
                res = self._armar_resultado(conv, [])
                res["omitido_por_lista_blanca"] = True
                return res

        entrada_raw = (interactive_id or texto or "").strip()
        entrada_low = entrada_raw.lower()
        respuestas: list[MensajeBot] = []

        # 1. CUMPLIMIENTO META OPT-OUT / OPT-IN
        if entrada_low in ("baja", "stop", "cancelar comunicaciones", "desuscribir"):
            conv.opt_out = True
            conv.estado_fsm = "OPT_OUT"
            conv.save(update_fields=["opt_out", "estado_fsm", "ultimo_mensaje_en"])
            respuestas.append(
                self._enviar_texto(
                    conv,
                    "Has solicitado la baja de comunicaciones automáticas por WhatsApp del Círculo Médico de Salta. "
                    "No recibirás mensajes automáticos. Si deseás volver a habilitar el canal, escribí *ALTA*.",
                )
            )
            return self._armar_resultado(conv, respuestas)

        if conv.opt_out:
            if entrada_low in ("alta", "reactivar", "iniciar"):
                conv.opt_out = False
                conv.estado_fsm = "INICIO"
                conv.save(update_fields=["opt_out", "estado_fsm", "ultimo_mensaje_en"])
                respuestas.append(self._enviar_texto(conv, "✅ Canal reactivado correctamente."))
            else:
                return self._armar_resultado(conv, [])

        # 2. VERIFICAR EXPIRACIÓN DE IDENTIDAD (seguridad)
        if conv.identidad_verificada and conv.verificada_en:
            limite_id = timedelta(minutes=self.config.minutos_expiracion_identidad)
            if timezone.now() - conv.verificada_en > limite_id:
                conv.identidad_verificada = False
                conv.estado_fsm = "INICIO"
                conv.save(update_fields=["identidad_verificada", "estado_fsm", "ultimo_mensaje_en"])

        # 3. COMANDO GLOBAL HUMANO / OPERADOR (Política obligatoria de Meta)
        if entrada_low in ("humano", "operador", "hablar con humano", "atencion humana", "atención humana"):
            conv.estado_fsm = "ESPERANDO_DETALLE_DERIVACION"
            conv.contexto_json = {
                **(conv.contexto_json or {}),
                "derivacion_sector": "ATENCION_SOCIO",
                "derivacion_opcion": "Escalamiento directo a operador",
                "derivacion_prioridad": None,
            }
            conv.save(update_fields=["estado_fsm", "contexto_json", "ultimo_mensaje_en"])
            respuestas.append(
                self._enviar_texto(
                    conv,
                    f"Con gusto te derivamos a *Atención al Socio*.\n"
                    f"🕒 Horario vigente: {self.config.horario_atencion}\n\n"
                    "Contame brevemente el motivo de tu consulta para registrarlo y derivarte.",
                )
            )
            return self._armar_resultado(conv, respuestas)

        # 4. COMANDO GLOBAL MENU / 0 (solo si identidad ya fue validada)
        if entrada_low in ("menu", "menú", "0", "cmd_menu", "volver", "inicio"):
            if conv.identidad_verificada and conv.socio:
                respuestas.append(self._enviar_menu_principal(conv))
                return self._armar_resultado(conv, respuestas)
            else:
                conv.estado_fsm = "INICIO"
                conv.save(update_fields=["estado_fsm", "ultimo_mensaje_en"])

        if entrada_low in ("cmd_finalizar", "finalizar", "salir", "chau", "gracias"):
            conv.estado_fsm = "MENU_PRINCIPAL" if conv.identidad_verificada else "INICIO"
            conv.save(update_fields=["estado_fsm", "ultimo_mensaje_en"])
            respuestas.append(
                self._enviar_texto(
                    conv,
                    "¡Muchas gracias por comunicarte con el *Círculo Médico de Salta*! "
                    "Cuando necesites otra gestión, escribinos nuevamente. 👋",
                )
            )
            return self._armar_resultado(conv, respuestas)

        # 5. FLUJO ESTRICTO DE IDENTIFICACIÓN (DNI + MATRÍCULA ANTES DEL MENÚ PRINCIPAL)
        if not conv.identidad_verificada:
            return self._manejar_identificacion(conv, entrada_raw, entrada_low)

        # 6. REGLA ESPECÍFICA DE EXCLUSIÓN EN BENEFICIOS (Swiss Medical / Familiares)
        if conv.menu_actual == "4" and _contiene_exclusion_beneficios(entrada_raw):
            respuestas.append(
                self._enviar_texto(
                    conv,
                    "ℹ️ *Aviso importante:* Este menú de Beneficios no incluye gestiones de *Swiss Medical* "
                    "ni incorporaciones/bajas de familiares.\n"
                    "Si necesitás orientación sobre esos casos, escribí *6* o *HUMANO* para derivarte a *Atención al Socio*.",
                )
            )
            respuestas.append(self._ofrecer_volver_o_finalizar(conv))
            return self._armar_resultado(conv, respuestas)

        # 7. MÁQUINA DE ESTADOS PARA SOCIOS YA IDENTIFICADOS
        estado = conv.estado_fsm

        if estado in ("INICIO", "MENU_PRINCIPAL", "DERIVADO_HUMANO"):
            opcion = obtener_opcion_principal(entrada_raw)
            if opcion:
                respuestas.append(self._enviar_submenu(conv, opcion))
            else:
                respuestas.append(self._enviar_menu_principal(conv))
            return self._armar_resultado(conv, respuestas)

        if estado == "SUBMENU":
            opcion = obtener_opcion_principal(conv.menu_actual)
            if not opcion:
                respuestas.append(self._enviar_menu_principal(conv))
                return self._armar_resultado(conv, respuestas)

            sub = obtener_subopcion(opcion, entrada_raw)
            if not sub:
                # Permitir saltar directamente a otra opción del menú principal si envió MAIN_X
                if entrada_low.startswith("main_"):
                    otra = obtener_opcion_principal(entrada_raw)
                    if otra:
                        respuestas.append(self._enviar_submenu(conv, otra))
                        return self._armar_resultado(conv, respuestas)

                respuestas.append(
                    self._enviar_texto(
                        conv,
                        "No reconocí esa opción. Elegí un ítem de la lista, respondé con el número correspondiente o escribí *0* para volver al menú principal.",
                    )
                )
                return self._armar_resultado(conv, respuestas)

            return self._ejecutar_subopcion(conv, opcion, sub)

        if estado == "ESPERANDO_DETALLE_DERIVACION":
            ctx = conv.contexto_json or {}
            sector = ctx.get("derivacion_sector", "ATENCION_SOCIO")
            opcion_origen = ctx.get("derivacion_opcion", "Consulta derivada")
            prioridad_forzada = ctx.get("derivacion_prioridad")
            _, resp_der = self._registrar_derivacion(
                conv=conv,
                sector=sector,
                motivo=texto or entrada_raw,
                opcion_origen=opcion_origen,
                prioridad_forzada=prioridad_forzada,
            )
            respuestas.extend(resp_der)
            return self._armar_resultado(conv, respuestas)

        if estado == "ESPERANDO_CONSULTA_OBRA_SOCIAL":
            termino = (texto or "").strip()
            os_obj = ObraSocialEstado.objects.filter(nombre__icontains=termino).first()
            if not os_obj:
                os_obj = ObraSocialEstado.objects.filter(codigo__iexact=termino).first()

            if os_obj:
                estado_label = dict(ObraSocialEstado.ESTADOS).get(os_obj.estado, os_obj.estado)
                msg_os = (
                    f"🏥 *{os_obj.nombre}* ({os_obj.codigo})\n"
                    f"• *Estado:* {estado_label}\n"
                    f"• *Modalidad de trabajo:* {os_obj.modalidad_trabajo or 'Sin detalle especial'}\n"
                )
                if os_obj.observaciones:
                    msg_os += f"• *Observaciones:* {os_obj.observaciones}\n"
                msg_os += f"\n📅 _Información validada por Convenios, vigente al {os_obj.fecha_vigencia.strftime('%d/%m/%Y')}._"
                respuestas.append(self._enviar_texto(conv, msg_os))
                respuestas.append(self._disparar_encuesta_o_continuar(conv, f"Convenios - Modalidad {os_obj.nombre}"))
            else:
                conv.estado_fsm = "ESPERANDO_DETALLE_DERIVACION"
                conv.contexto_json = {
                    **(conv.contexto_json or {}),
                    "derivacion_sector": "CONVENIOS",
                    "derivacion_opcion": f"Modalidad Obra Social: {termino}",
                    "derivacion_prioridad": None,
                }
                conv.save(update_fields=["estado_fsm", "contexto_json", "ultimo_mensaje_en"])
                respuestas.append(
                    self._enviar_texto(
                        conv,
                        f"No encontramos información publicada vigente para *'{termino}'*. "
                        "Escribí tu consulta específica y la derivaremos al área de *Convenios* para que te respondan con información validada.",
                    )
                )
            return self._armar_resultado(conv, respuestas)

        if estado == "ESPERANDO_EXPEDIENTE":
            codigo = (texto or "").strip().upper()
            ticket = DerivacionTicket.objects.filter(expediente__iexact=codigo).first()
            if ticket and (ticket.wa_id == conv.wa_id or (conv.socio and ticket.socio_id == conv.socio_id)):
                estado_lbl = dict(DerivacionTicket.ESTADOS).get(ticket.estado, ticket.estado)
                sector_lbl = dict(DerivacionTicket.SECTORES).get(ticket.sector, ticket.sector)
                msg_t = (
                    f"📌 *Estado de Expediente `{ticket.expediente}`*\n"
                    f"• *Sector responsable:* {sector_lbl}\n"
                    f"• *Estado actual:* {estado_lbl}\n"
                    f"• *Registrado:* {ticket.creado_en.strftime('%d/%m/%Y %H:%M')}\n"
                )
                if ticket.resolucion_detalle:
                    msg_t += f"• *Detalle de resolución:* {ticket.resolucion_detalle}\n"
                else:
                    msg_t += "ℹ️ El caso continúa en análisis por el sector responsable."
                respuestas.append(self._enviar_texto(conv, msg_t))
                respuestas.append(self._disparar_encuesta_o_continuar(conv, f"Consulta expediente {ticket.expediente}"))
            else:
                respuestas.append(
                    self._enviar_texto(
                        conv,
                        f"No encontramos un expediente asociado a tu cuenta con el código `{codigo}`. "
                        "Verificá el formato (ej. `CMS-2026-0001`) o escribí *HUMANO* para asistencia.",
                    )
                )
                respuestas.append(self._ofrecer_volver_o_finalizar(conv))
            return self._armar_resultado(conv, respuestas)

        if estado == "ESPERANDO_ENCUESTA":
            mapa_enc = {
                "enc_excelente": "EXCELENTE",
                "excelente": "EXCELENTE",
                "1": "EXCELENTE",
                "enc_regular": "REGULAR",
                "regular": "REGULAR",
                "2": "REGULAR",
                "enc_mala": "MALA",
                "mala": "MALA",
                "3": "MALA",
            }
            calif = mapa_enc.get(entrada_low)
            if calif:
                EncuestaSatisfaccion.objects.create(
                    conversacion=conv,
                    socio=conv.socio,
                    calificacion=calif,
                    opcion_evaluada=(conv.contexto_json or {}).get("opcion_evaluada", ""),
                )
                respuestas.append(
                    self._ofrecer_volver_o_finalizar(
                        conv,
                        prefijo=f"¡Gracias por tu calificación (*{calif.title()}*)! ",
                    )
                )
            else:
                respuestas.append(self._ofrecer_volver_o_finalizar(conv))
            return self._armar_resultado(conv, respuestas)

        if estado == "ESPERANDO_CONTINUAR":
            respuestas.append(self._enviar_menu_principal(conv))
            return self._armar_resultado(conv, respuestas)

        # Fallback seguro
        respuestas.append(self._enviar_menu_principal(conv))
        return self._armar_resultado(conv, respuestas)

    # -----------------------------------------------------------------
    # IDENTIFICACIÓN ESTRICTA (DNI + MATRÍCULA)
    # -----------------------------------------------------------------

    def _manejar_identificacion(self, conv: ConversacionBot, entrada_raw: str, entrada_low: str) -> dict:
        respuestas: list[MensajeBot] = []
        estado = conv.estado_fsm

        if estado == "NO_SOCIO_DERIVACION":
            if entrada_low in ("derivar_no_socio", "1", "hablar con atención", "hablar con atencion", "si", "sí"):
                conv.estado_fsm = "ESPERANDO_DETALLE_DERIVACION"
                conv.contexto_json = {
                    **(conv.contexto_json or {}),
                    "derivacion_sector": "ATENCION_SOCIO",
                    "derivacion_opcion": "Contacto no validado / Solicitud de ingreso",
                    "derivacion_prioridad": None,
                }
                conv.save(update_fields=["estado_fsm", "contexto_json", "ultimo_mensaje_en"])
                respuestas.append(
                    self._enviar_texto(
                        conv,
                        f"🕒 *Horario de Atención al Socio:* {self.config.horario_atencion}\n\n"
                        "Escribí brevemente tu consulta (por ejemplo si deseás asociarte o verificar tus datos en el padrón) y la derivaremos a un operador.",
                    )
                )
                return self._armar_resultado(conv, respuestas)
            elif entrada_low in ("reintentar_id", "2", "reintentar", "reintentar dni/mp"):
                conv.estado_fsm = "ESPERANDO_DNI"
                conv.save(update_fields=["estado_fsm", "ultimo_mensaje_en"])
                respuestas.append(
                    self._enviar_texto(conv, "Perfecto, reintentemos. Por favor ingresá tu número de *DNI* (solo números, sin puntos):")
                )
                return self._armar_resultado(conv, respuestas)

        if estado == "ESPERANDO_DETALLE_DERIVACION":
            ctx = conv.contexto_json or {}
            _, resp_der = self._registrar_derivacion(
                conv=conv,
                sector=ctx.get("derivacion_sector", "ATENCION_SOCIO"),
                motivo=entrada_raw,
                opcion_origen=ctx.get("derivacion_opcion", "Consulta externa / No socio"),
            )
            respuestas.extend(resp_der)
            return self._armar_resultado(conv, respuestas)

        if estado in ("INICIO", "DERIVADO_HUMANO"):
            conv.estado_fsm = "ESPERANDO_DNI"
            conv.save(update_fields=["estado_fsm", "ultimo_mensaje_en"])
            saludo = (
                "¡Hola! Bienvenido/a al canal de *Atención al Socio del Círculo Médico de Salta*.\n"
                "Soy el asistente virtual del CMS.\n\n"
                "🔐 Para acceder al menú general de opciones, primero debemos validar tu identidad como socio.\n"
                "Por favor, ingresá tu número de *DNI* (solo números, sin puntos):"
            )
            respuestas.append(self._enviar_texto(conv, saludo))
            return self._armar_resultado(conv, respuestas)

        if estado == "ESPERANDO_DNI":
            dni = _solo_digitos(entrada_raw)
            if len(dni) < 6 or len(dni) > 10:
                respuestas.append(
                    self._enviar_texto(
                        conv,
                        "El DNI ingresado no parece válido. Por favor escribí solo los dígitos de tu DNI (ej. `24567890`).",
                    )
                )
                return self._armar_resultado(conv, respuestas)

            conv.contexto_json = {**(conv.contexto_json or {}), "dni_intentado": dni}
            conv.estado_fsm = "ESPERANDO_MATRICULA"
            conv.save(update_fields=["contexto_json", "estado_fsm", "ultimo_mensaje_en"])
            respuestas.append(
                self._enviar_texto(conv, "Gracias. Ahora ingresá tu número de *Matrícula Profesional (MP)* (solo números):")
            )
            return self._armar_resultado(conv, respuestas)

        if estado == "ESPERANDO_MATRICULA":
            matricula = _solo_digitos(entrada_raw)
            dni = (conv.contexto_json or {}).get("dni_intentado", "")
            conv.contexto_json = {**(conv.contexto_json or {}), "matricula_intentada": matricula}

            socio = buscar_prestador_por_dni_matricula(dni=dni, matricula=matricula)
            if socio:
                conv.socio = socio
                conv.identidad_verificada = True
                conv.verificada_en = timezone.now()
                conv.save(update_fields=["socio", "identidad_verificada", "verificada_en", "contexto_json", "ultimo_mensaje_en"])
                respuestas.append(
                    self._enviar_menu_principal(conv, saludo_extra="✅ Identidad validada correctamente.\n\n")
                )
                return self._armar_resultado(conv, respuestas)

            # No coincide en padrón -> bloquear menú general y ofrecer solo derivación o reintento
            conv.estado_fsm = "NO_SOCIO_DERIVACION"
            conv.save(update_fields=["estado_fsm", "contexto_json", "ultimo_mensaje_en"])
            cuerpo = (
                f"No pudimos validar el DNI `{dni}` con la Matrícula `{matricula}` en el padrón de socios.\n\n"
                "El menú general está reservado a socios identificados. "
                "Si aún no sos socio o necesitás actualizar tus datos de acceso, podés derivar tu consulta a *Atención al Socio*."
            )
            payload = construir_payload_botones_rapidos(
                wa_id=conv.wa_id,
                cuerpo=cuerpo,
                botones=[
                    {"id": "DERIVAR_NO_SOCIO", "title": "Hablar con Atención"},
                    {"id": "REINTENTAR_ID", "title": "Reintentar DNI/MP"},
                ],
                pie="Círculo Médico de Salta",
            )
            respuestas.append(self._despachar(conv, payload, cuerpo, "interactive_buttons"))
            return self._armar_resultado(conv, respuestas)

        # Cualquier otro estado sin identificar vuelve a pedir DNI
        conv.estado_fsm = "ESPERANDO_DNI"
        conv.save(update_fields=["estado_fsm", "ultimo_mensaje_en"])
        respuestas.append(self._enviar_texto(conv, "Por favor, ingresá tu número de *DNI* (sin puntos) para validar tu identidad:"))
        return self._armar_resultado(conv, respuestas)

    # -----------------------------------------------------------------
    # EJECUCIÓN DE SUBMENÚS DE 2ª RECEPCIÓN
    # -----------------------------------------------------------------

    def _ejecutar_subopcion(self, conv: ConversacionBot, opcion: dict, sub: dict) -> dict:
        respuestas: list[MensajeBot] = []
        action = sub["action"]
        socio = conv.socio
        origen = f"{opcion['full_title']} > {sub['full_title']}"

        if action == "volver_menu":
            respuestas.append(self._enviar_menu_principal(conv))
            return self._armar_resultado(conv, respuestas)

        if action == "contenido":
            texto = self._obtener_contenido(sub["contenido_clave"], incluir_vigencia=False)
            respuestas.append(self._enviar_texto(conv, texto))
            respuestas.append(self._disparar_encuesta_o_continuar(conv, origen))
            return self._armar_resultado(conv, respuestas)

        if action == "contenido_con_vigencia":
            texto = self._obtener_contenido(sub["contenido_clave"], incluir_vigencia=True)
            respuestas.append(self._enviar_texto(conv, texto))
            respuestas.append(self._disparar_encuesta_o_continuar(conv, origen))
            return self._armar_resultado(conv, respuestas)

        if action == "contenido_y_derivar":
            texto = self._obtener_contenido(sub["contenido_clave"], incluir_vigencia=False)
            respuestas.append(self._enviar_texto(conv, texto))
            conv.estado_fsm = "ESPERANDO_DETALLE_DERIVACION"
            conv.contexto_json = {
                **(conv.contexto_json or {}),
                "derivacion_sector": sub["sector"],
                "derivacion_opcion": origen,
                "derivacion_prioridad": None,
            }
            conv.save(update_fields=["estado_fsm", "contexto_json", "ultimo_mensaje_en"])
            respuestas.append(self._enviar_texto(conv, sub.get("prompt_motivo", "Indicame el detalle de tu solicitud:")))
            return self._armar_resultado(conv, respuestas)

        if action in ("derivar", "derivar_aviso_pago", "derivar_sin_confirmar_reserva", "derivar_reclamo", "derivar_atencion_humana", "derivar_prioridad_alta"):
            conv.estado_fsm = "ESPERANDO_DETALLE_DERIVACION"
            conv.contexto_json = {
                **(conv.contexto_json or {}),
                "derivacion_sector": sub["sector"],
                "derivacion_opcion": origen,
                "derivacion_prioridad": "ALTA" if action == "derivar_prioridad_alta" else None,
            }
            conv.save(update_fields=["estado_fsm", "contexto_json", "ultimo_mensaje_en"])
            prompt = sub.get("prompt_motivo", "Por favor detallame el motivo de tu consulta:")
            if action == "derivar_atencion_humana":
                prompt = f"🕒 *Horario de atención:* {self.config.horario_atencion}\n\n{prompt}"
            respuestas.append(self._enviar_texto(conv, prompt))
            return self._armar_resultado(conv, respuestas)

        if action == "consulta_integrada_afiliacion":
            if self.config.integracion_sistema_oficial and socio:
                estado_lbl = dict(Socio.ESTADOS_AFILIACION).get(socio.estado_afiliacion, socio.estado_afiliacion)
                texto = (
                    f"📋 *Estado de Afiliación (Consulta Validada)*\n"
                    f"• *Socio:* {socio.nombre_completo}\n"
                    f"• *Matrícula:* MP {socio.matricula} | *DNI:* {socio.dni}\n"
                    f"• *Estado:* {estado_lbl}\n"
                    f"• *Categoría:* {socio.categoria}"
                )
                respuestas.append(self._enviar_texto(conv, texto))
                respuestas.append(self._disparar_encuesta_o_continuar(conv, origen))
            else:
                conv.estado_fsm = "ESPERANDO_DETALLE_DERIVACION"
                conv.contexto_json = {**(conv.contexto_json or {}), "derivacion_sector": "SOCIOS", "derivacion_opcion": origen}
                conv.save(update_fields=["estado_fsm", "contexto_json", "ultimo_mensaje_en"])
                respuestas.append(self._enviar_texto(conv, "La consulta en línea no está disponible en este momento. Escribí un breve detalle para derivarte al área de Socios."))
            return self._armar_resultado(conv, respuestas)

        if action == "consulta_integrada_situacion":
            if self.config.integracion_sistema_oficial and socio:
                estado_lbl = dict(Socio.ESTADOS_AFILIACION).get(socio.estado_afiliacion, socio.estado_afiliacion)
                texto = (
                    f"🩺 *Situación Integral como Socio*\n"
                    f"• *Profesional:* {socio.nombre_completo} (MP {socio.matricula})\n"
                    f"• *Afiliación:* {estado_lbl} — {socio.categoria}\n"
                    f"• *Consentimiento WhatsApp:* {socio.estado_consentimiento}\n"
                    f"• *Trámite registrado:* {socio.tramite_pendiente or 'Sin trámites pendientes'}"
                )
                respuestas.append(self._enviar_texto(conv, texto))
                respuestas.append(self._disparar_encuesta_o_continuar(conv, origen))
            else:
                conv.estado_fsm = "ESPERANDO_DETALLE_DERIVACION"
                conv.contexto_json = {**(conv.contexto_json or {}), "derivacion_sector": "SOCIOS", "derivacion_opcion": origen}
                conv.save(update_fields=["estado_fsm", "contexto_json", "ultimo_mensaje_en"])
                respuestas.append(self._enviar_texto(conv, "Derivaremos tu consulta al área de Socios para confirmar tu situación actual. Escribí una breve aclaración:"))
            return self._armar_resultado(conv, respuestas)

        if action == "consulta_integrada_saldo":
            if self.config.integracion_sistema_oficial and socio:
                saldo = float(socio.saldo_pendiente)
                detalle_saldo = "$0,00 (Sin deuda registrada)" if saldo <= 0 else f"${saldo:,.2f}".replace(",", ".")
                texto = (
                    f"💳 *Estado de Cuenta / Saldo Pendiente*\n"
                    f"• *Socio:* {socio.nombre_completo} (MP {socio.matricula})\n"
                    f"• *Saldo pendiente:* {detalle_saldo}\n"
                    f"• *Último período:* {socio.ultimo_periodo_facturado}\n\n"
                    f"ℹ️ _Consulta obtenida con validación de identidad e integración oficial. Si informaste un pago reciente, su acreditación requiere verificación administrativa._"
                )
                respuestas.append(self._enviar_texto(conv, texto))
                respuestas.append(self._disparar_encuesta_o_continuar(conv, origen))
            else:
                conv.estado_fsm = "ESPERANDO_DETALLE_DERIVACION"
                conv.contexto_json = {**(conv.contexto_json or {}), "derivacion_sector": "ADMINISTRACION", "derivacion_opcion": origen}
                conv.save(update_fields=["estado_fsm", "contexto_json", "ultimo_mensaje_en"])
                respuestas.append(
                    self._enviar_texto(
                        conv,
                        "Por políticas del CMS, los saldos solo se informan con integración oficial activa. "
                        "Escribí tu consulta para derivarla al área de *Administración*.",
                    )
                )
            return self._armar_resultado(conv, respuestas)

        if action == "consulta_integrada_facturado":
            if self.config.integracion_sistema_oficial and socio:
                monto = float(socio.monto_ultima_liquidacion)
                monto_fmt = f"${monto:,.2f}".replace(",", ".")
                texto = (
                    f"🧾 *Último Importe Facturado / Liquidado*\n"
                    f"• *Período:* {socio.ultimo_periodo_facturado}\n"
                    f"• *Importe registrado:* {monto_fmt}\n\n"
                    "Si detectás una diferencia, podés elegir la opción *6 (Hablar con Administración)*."
                )
                respuestas.append(self._enviar_texto(conv, texto))
                respuestas.append(self._disparar_encuesta_o_continuar(conv, origen))
            else:
                conv.estado_fsm = "ESPERANDO_DETALLE_DERIVACION"
                conv.contexto_json = {**(conv.contexto_json or {}), "derivacion_sector": "ADMINISTRACION", "derivacion_opcion": origen}
                conv.save(update_fields=["estado_fsm", "contexto_json", "ultimo_mensaje_en"])
                respuestas.append(self._enviar_texto(conv, "Indicame el período que deseás consultar para derivarlo a Administración:"))
            return self._armar_resultado(conv, respuestas)

        if action == "consulta_integrada_tramites_convenios":
            if self.config.integracion_sistema_oficial and socio and socio.tramite_pendiente:
                texto = (
                    f"📄 *Trámite registrado en tu legajo:*\n"
                    f"• {socio.tramite_pendiente}\n\n"
                    "Si necesitás detalle específico del estado en obras sociales, escribí tu consulta y la escalamos al área de *Convenios*, o escribí *0* para volver al menú."
                )
                conv.estado_fsm = "ESPERANDO_DETALLE_DERIVACION"
                conv.contexto_json = {**(conv.contexto_json or {}), "derivacion_sector": "CONVENIOS", "derivacion_opcion": origen}
                conv.save(update_fields=["estado_fsm", "contexto_json", "ultimo_mensaje_en"])
                respuestas.append(self._enviar_texto(conv, texto))
            else:
                conv.estado_fsm = "ESPERANDO_DETALLE_DERIVACION"
                conv.contexto_json = {**(conv.contexto_json or {}), "derivacion_sector": "CONVENIOS", "derivacion_opcion": origen}
                conv.save(update_fields=["estado_fsm", "contexto_json", "ultimo_mensaje_en"])
                respuestas.append(
                    self._enviar_texto(
                        conv,
                        "No registramos un trámite pendiente en línea para tu matrícula. Indicame qué trámite o obra social querés consultar y lo escalamos a *Convenios*.",
                    )
                )
            return self._armar_resultado(conv, respuestas)

        if action == "obras_sociales_suspendidas":
            suspendidas = ObraSocialEstado.objects.filter(estado__in=["SUSPENDIDA", "LIMITADA"]).order_by("nombre")
            if suspendidas.exists():
                lineas = ["⚠️ *Obras Sociales Suspendidas o con Disponibilidad Limitada:*"]
                fecha_mas_reciente = None
                for os_item in suspendidas:
                    st = "SUSPENDIDA" if os_item.estado == "SUSPENDIDA" else "LIMITADA"
                    lineas.append(f"• *{os_item.nombre}* ({st}): {os_item.observaciones or os_item.modalidad_trabajo}")
                    if not fecha_mas_reciente or os_item.fecha_vigencia > fecha_mas_reciente:
                        fecha_mas_reciente = os_item.fecha_vigencia
                if fecha_mas_reciente:
                    lineas.append(f"\n📅 _Información validada por Convenios, vigente al {fecha_mas_reciente.strftime('%d/%m/%Y')}._")
                texto = "\n".join(lineas)
            else:
                texto = "✅ Actualmente no se registran obras sociales suspendidas en el listado vigente de Convenios."
            respuestas.append(self._enviar_texto(conv, texto))
            respuestas.append(self._disparar_encuesta_o_continuar(conv, origen))
            return self._armar_resultado(conv, respuestas)

        if action == "pedir_obra_social":
            conv.estado_fsm = "ESPERANDO_CONSULTA_OBRA_SOCIAL"
            conv.save(update_fields=["estado_fsm", "ultimo_mensaje_en"])
            respuestas.append(
                self._enviar_texto(
                    conv,
                    "Indicame el *nombre o sigla de la Obra Social* cuya modalidad de trabajo deseás consultar (ej. `IPS`, `OSDE`, `PAMI`, `Swiss Medical`, `OSECAC`):",
                )
            )
            return self._armar_resultado(conv, respuestas)

        if action == "pedir_expediente":
            conv.estado_fsm = "ESPERANDO_EXPEDIENTE"
            conv.save(update_fields=["estado_fsm", "ultimo_mensaje_en"])
            respuestas.append(
                self._enviar_texto(
                    conv,
                    "Ingresá el *número de expediente* que querés consultar (por ejemplo `CMS-2026-0001`):",
                )
            )
            return self._armar_resultado(conv, respuestas)

        respuestas.append(self._enviar_menu_principal(conv))
        return self._armar_resultado(conv, respuestas)

    # -----------------------------------------------------------------
    # RESOLUCIÓN DE DERIVACIONES RESPECTANDO VENTANA 24H DE META
    # -----------------------------------------------------------------

    def notificar_resolucion_ticket(self, ticket: DerivacionTicket, operador, detalle_resolucion: str) -> dict:
        """
        Resuelve una derivación y notifica al socio cumpliendo estrictamente Meta:
        - Ventana 24h ACTIVA -> envía respuesta directa de texto + encuesta de 3 botones.
        - Ventana 24h CERRADA (>24h) -> envía Plantilla Oficial UTILITY aprobada (sin texto libre ni encuesta paga).
        """
        conv = ticket.conversacion
        ticket.estado = "RESUELTO"
        ticket.resolucion_detalle = detalle_resolucion
        ticket.asignado_a = operador
        ticket.resuelto_en = timezone.now()

        if conv.opt_out:
            ticket.notificado_al_socio = False
            ticket.metodo_notificacion = "OMITIDO_OPT_OUT"
            ticket.save()
            return {"ok": True, "metodo": "OMITIDO_OPT_OUT", "detalle": "El socio solicitó baja (Opt-out)."}

        if conv.ventana_24h_activa:
            texto = (
                f"✅ *Actualización de Expediente `{ticket.expediente}`*\n"
                f"• *Sector:* {ticket.get_sector_display()}\n"
                f"• *Respuesta:* {detalle_resolucion}"
            )
            payload = construir_payload_texto(conv.wa_id, texto)
            ok, wamid = enviar_payload_meta(payload, dry_run=self.dry_run)
            MensajeBot.objects.create(
                conversacion=conv,
                direccion="SALIENTE",
                tipo="text",
                texto=texto,
                payload_meta=payload,
                wsp_msg_id=wamid if ok else "",
                estado_envio="sent" if ok else f"error: {wamid[:24]}",
                enviado_por_bot=False,
                operador=operador,
            )
            ticket.notificado_al_socio = ok
            ticket.metodo_notificacion = "TEXTO_24H"
            ticket.save()

            # Dentro de 24h se dispara la encuesta de 3 botones según paso 4 y 5 del PDF
            if ok:
                self._disparar_encuesta_o_continuar(conv, opcion_evaluada=f"Ticket {ticket.expediente}")

            return {"ok": ok, "metodo": "TEXTO_24H", "wamid": wamid, "encuesta_enviada": ok and self.config.encuesta_habilitada}

        # Ventana 24h CERRADA -> Usar Plantilla Oficial UTILITY (NO texto libre ni encuesta)
        nombre_plantilla = getattr(settings, "META_TEMPLATE_SEGUIMIENTO", "confirmacion_recepcion_solicitud")
        parametros = {
            "nombre": ticket.nombre_contacto or "Socio/a",
            "tramite": f"Expediente {ticket.expediente} ({ticket.get_sector_display()})",
        }
        payload = construir_payload_plantilla_utility(
            wa_id=conv.wa_id,
            nombre_plantilla=nombre_plantilla,
            parametros=parametros,
        )
        ok, wamid = enviar_payload_meta(payload, dry_run=self.dry_run)
        MensajeBot.objects.create(
            conversacion=conv,
            direccion="SALIENTE",
            tipo="template",
            texto=f"[Plantilla UTILITY: {nombre_plantilla}] Expediente {ticket.expediente} resuelto. Detalle: {detalle_resolucion}",
            payload_meta=payload,
            wsp_msg_id=wamid if ok else "",
            estado_envio="sent" if ok else f"error: {wamid[:24]}",
            enviado_por_bot=False,
            operador=operador,
        )
        ticket.notificado_al_socio = ok
        ticket.metodo_notificacion = "PLANTILLA_UTILITY"
        ticket.save()
        return {
            "ok": ok,
            "metodo": "PLANTILLA_UTILITY",
            "plantilla": nombre_plantilla,
            "wamid": wamid,
            "encuesta_enviada": False,
            "nota_meta": "Ventana 24h cerrada: se utilizó Plantilla UTILITY oficial y se omitió encuesta paga.",
        }

    def _armar_resultado(self, conv: ConversacionBot, respuestas: list[MensajeBot]) -> dict:
        return {
            "wa_id": conv.wa_id,
            "estado_fsm": conv.estado_fsm,
            "identidad_verificada": conv.identidad_verificada,
            "socio": (
                {
                    "id": conv.socio.id,
                    "nombre": conv.socio.nombre_completo,
                    "dni": conv.socio.dni,
                    "matricula": conv.socio.matricula,
                }
                if conv.socio
                else None
            ),
            "ventana_24h_activa": conv.ventana_24h_activa,
            "respuestas": [
                {
                    "id": m.id,
                    "tipo": m.tipo,
                    "texto": m.texto,
                    "payload_meta": m.payload_meta,
                    "wsp_msg_id": m.wsp_msg_id,
                    "creado_en": m.creado_en.isoformat(),
                }
                for m in respuestas
            ],
        }
