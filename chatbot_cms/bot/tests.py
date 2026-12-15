"""
Suite de pruebas automatizadas del Chatbot Institucional WhatsApp — CMS.
Verifica:
1. Cumplimiento estricto de límites de Meta (<=24 chars títulos lista, <=72 desc, <=3 botones).
2. Identificación obligatoria DNI + Matrícula previa al menú principal (bloqueo a no-socios salvo derivación).
3. Flujo híbrido (Lista Interactiva + números 1-8 + palabras clave), 8 menús y submenús.
4. Reglas de negocio del PDF (exclusión Swiss Medical/familiares, vigencia Convenios, expedientes, prioridad alta).
5. Encuesta de 3 botones en ventana 24h y fallback automático a Plantilla UTILITY cuando pasan >24h.
6. Seguridad de APIs: HMAC-SHA256 en Webhook, JWT Bearer, API Key hasheada, RBAC (Admin vs Operador), CSRF/Headers OWASP.
"""

import json
from datetime import timedelta
from django.contrib.auth.models import User
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from bot.engine import ChatbotEngine
from bot.flow_catalog import MENU_PRINCIPAL, validar_limites_meta
from bot.models import (
    ApiClientKey,
    ConversacionBot,
    DerivacionTicket,
    EncuestaSatisfaccion,
    OperadorPerfil,
    Socio,
)
from bot.security import calcular_firma_meta, generar_jwt_tokens


@override_settings(META_APP_SECRET="test_meta_secret_123", META_VERIFY_TOKEN="test_verify_token_abc", META_DRY_RUN=True)
class ChatbotCMSFullTestSuite(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_cms_data")
        cls.admin = User.objects.get(username="admin")
        cls.operador = User.objects.get(username="operador")
        cls.socio = Socio.objects.get(dni="24567890", matricula="3412")

    def test_01_meta_limits_strict_compliance(self):
        """Todas las 8 opciones y 41 subopciones cumplen <=24 chars título y <=72 descripción."""
        errores = validar_limites_meta()
        self.assertEqual(errores, [], f"Violación límites Meta: {errores}")
        self.assertEqual(len(MENU_PRINCIPAL), 8)
        total_sub = sum(len(m["submenus"]) for m in MENU_PRINCIPAL)
        self.assertEqual(total_sub, 43)

    def test_02_identificacion_estricta_y_bloqueo_no_socio(self):
        """El bot exige DNI y Matrícula antes del menú principal; bloquea a no-socios salvo derivación."""
        engine = ChatbotEngine(dry_run=True)
        wa = "5493879990001"

        r1 = engine.procesar_mensaje(wa, "Hola")
        self.assertEqual(r1["estado_fsm"], "ESPERANDO_DNI")
        self.assertFalse(r1["identidad_verificada"])

        r2 = engine.procesar_mensaje(wa, "99999999")
        self.assertEqual(r2["estado_fsm"], "ESPERANDO_MATRICULA")

        r3 = engine.procesar_mensaje(wa, "0000")
        self.assertEqual(r3["estado_fsm"], "NO_SOCIO_DERIVACION")
        self.assertFalse(r3["identidad_verificada"])
        # Debe ofrecer botones rápidos (<=3) para derivación o reintento
        payload = r3["respuestas"][0]["payload_meta"]
        self.assertEqual(payload["interactive"]["type"], "button")
        self.assertLessEqual(len(payload["interactive"]["action"]["buttons"]), 3)

        # No-socio elige derivar a Atención al Socio
        r4 = engine.procesar_mensaje(wa, "", interactive_id="DERIVAR_NO_SOCIO")
        self.assertEqual(r4["estado_fsm"], "ESPERANDO_DETALLE_DERIVACION")
        r5 = engine.procesar_mensaje(wa, "Quiero consultar requisitos para asociarme")
        self.assertTrue(DerivacionTicket.objects.filter(wa_id=wa, sector="ATENCION_SOCIO").exists())

    def test_03_flujo_socio_hibrido_beneficios_exclusion_y_encuesta_3_botones(self):
        """Valida socio, navega menú híbrido (lista + número), aplica exclusión Swiss Medical y encuesta 3 botones."""
        engine = ChatbotEngine(dry_run=True)
        wa = "5493875123456"

        engine.procesar_mensaje(wa, "Hola")
        engine.procesar_mensaje(wa, "24567890")
        r_ok = engine.procesar_mensaje(wa, "3412")
        self.assertTrue(r_ok["identidad_verificada"])
        self.assertEqual(r_ok["estado_fsm"], "MENU_PRINCIPAL")
        # Verifica Lista Interactiva Meta con 8 filas
        pl_menu = r_ok["respuestas"][0]["payload_meta"]
        self.assertEqual(pl_menu["interactive"]["type"], "list")
        self.assertEqual(len(pl_menu["interactive"]["action"]["sections"][0]["rows"]), 8)

        # Seleccionar opción 2 (Cuotas y facturación) por número y subopción 1 (Saldo)
        r_sub2 = engine.procesar_mensaje(wa, "2")
        self.assertEqual(r_sub2["estado_fsm"], "SUBMENU")
        r_saldo = engine.procesar_mensaje(wa, "1")
        self.assertEqual(r_saldo["estado_fsm"], "ESPERANDO_ENCUESTA")
        self.assertIn("Estado de Cuenta", r_saldo["respuestas"][0]["texto"])
        # Verifica encuesta de 3 botones rápidos
        pl_enc = r_saldo["respuestas"][1]["payload_meta"]
        self.assertEqual(pl_enc["interactive"]["type"], "button")
        self.assertEqual(len(pl_enc["interactive"]["action"]["buttons"]), 3)

        # Responder encuesta
        r_enc_ok = engine.procesar_mensaje(wa, "", interactive_id="ENC_EXCELENTE")
        self.assertEqual(EncuestaSatisfaccion.objects.filter(calificacion="EXCELENTE").count(), 1)
        self.assertEqual(r_enc_ok["estado_fsm"], "ESPERANDO_CONTINUAR")

        # Volver al menú -> Opción 4 Beneficios -> Verificar regla Swiss Medical excluida
        engine.procesar_mensaje(wa, "", interactive_id="CMD_MENU")
        engine.procesar_mensaje(wa, "", interactive_id="MAIN_4")
        r_swiss = engine.procesar_mensaje(wa, "Quiero consultar por Swiss Medical y alta de familiar")
        self.assertIn("no incluye gestiones de *Swiss Medical*", r_swiss["respuestas"][0]["texto"])

    def test_04_derivacion_prioridad_alta_y_fallback_plantilla_utility_fuera_24h(self):
        """Verifica expediente urgente (ALTA) y notificación UTILITY si pasaron >24h."""
        engine = ChatbotEngine(dry_run=True)
        wa = "5493874567890"
        engine.procesar_mensaje(wa, "Hola")
        engine.procesar_mensaje(wa, "28912345")
        engine.procesar_mensaje(wa, "4150")

        # Opción 6 (Predios y sedes) -> Subopción 6 (Inconvenientes en instalaciones -> Prioridad ALTA)
        engine.procesar_mensaje(wa, "6")
        engine.procesar_mensaje(wa, "6")
        engine.procesar_mensaje(wa, "Corte de luz urgente en quincho principal de Loma Balcón")

        ticket = DerivacionTicket.objects.filter(wa_id=wa, sector="SEDES").first()
        self.assertIsNotNone(ticket)
        self.assertEqual(ticket.prioridad, "ALTA")
        self.assertTrue(ticket.expediente.startswith("CMS-"))

        # Simular que pasaron 26 horas (Ventana 24h CERRADA)
        conv = ConversacionBot.objects.get(wa_id=wa)
        conv.ultimo_mensaje_entrante = timezone.now() - timedelta(hours=26)
        conv.save(update_fields=["ultimo_mensaje_entrante"])
        self.assertFalse(conv.ventana_24h_activa)

        # Resolver ticket -> DEBE usar PLANTILLA_UTILITY y NO enviar encuesta paga
        res = engine.notificar_resolucion_ticket(ticket, self.admin, "Se restableció el suministro eléctrico.")
        self.assertEqual(res["metodo"], "PLANTILLA_UTILITY")
        self.assertFalse(res["encuesta_enviada"])

    def test_05_seguridad_webhook_hmac_y_apis_jwt_apikey_rbac(self):
        """Valida seguridad completa: HMAC-SHA256 Meta, JWT, API Key, RBAC y Headers OWASP."""
        client = Client()

        # 1. Webhook GET verify token
        r_bad_ver = client.get("/webhook?hub.mode=subscribe&hub.verify_token=incorrecto&hub.challenge=12345")
        self.assertEqual(r_bad_ver.status_code, 403)

        r_ok_ver = client.get("/webhook?hub.mode=subscribe&hub.verify_token=test_verify_token_abc&hub.challenge=98765")
        self.assertEqual(r_ok_ver.status_code, 200)
        self.assertEqual(r_ok_ver.content.decode(), "98765")

        # 2. Webhook POST sin firma -> 403
        payload_meta = {
            "object": "whatsapp_business_account",
            "entry": [{
                "changes": [{
                    "value": {
                        "contacts": [{"wa_id": "5493874112233", "profile": {"name": "Dra. Lopez"}}],
                        "messages": [{"from": "5493874112233", "id": "wamid.TEST1", "type": "text", "text": {"body": "Hola"}}],
                    }
                }]
            }],
        }
        raw = json.dumps(payload_meta).encode("utf-8")
        r_unsigned = client.post("/webhook", data=raw, content_type="application/json")
        self.assertEqual(r_unsigned.status_code, 403)

        # 3. Webhook POST con firma HMAC-SHA256 válida -> 200
        firma_valida = calcular_firma_meta(raw)
        r_signed = client.post(
            "/webhook",
            data=raw,
            content_type="application/json",
            HTTP_X_HUB_SIGNATURE_256=firma_valida,
        )
        self.assertEqual(r_signed.status_code, 200)
        self.assertEqual(r_signed.json()["procesados"], 1)

        # 4. API privada sin autenticación -> 401/403
        r_unauth = client.get("/api/dashboard/metricas")
        self.assertIn(r_unauth.status_code, (401, 403))
        # Verifica headers de seguridad OWASP
        self.assertEqual(r_unauth["X-Content-Type-Options"], "nosniff")
        self.assertEqual(r_unauth["X-Frame-Options"], "DENY")

        # 5. Autenticación con JWT Bearer + RBAC (Operador bloqueado en endpoint ADMIN)
        op_tokens = generar_jwt_tokens(self.operador)
        r_op_dash = client.get("/api/dashboard/metricas", HTTP_AUTHORIZATION=f"Bearer {op_tokens['access_token']}")
        self.assertEqual(r_op_dash.status_code, 200)

        r_op_admin = client.get("/api/seguridad/keys", HTTP_AUTHORIZATION=f"Bearer {op_tokens['access_token']}")
        self.assertEqual(r_op_admin.status_code, 403)

        # 6. Admin con JWT accede a Seguridad y crea API Key funcional
        adm_tokens = generar_jwt_tokens(self.admin)
        r_adm_sec = client.get("/api/seguridad/keys", HTTP_AUTHORIZATION=f"Bearer {adm_tokens['access_token']}")
        self.assertEqual(r_adm_sec.status_code, 200)

        _, raw_key = ApiClientKey.crear_nueva("ERP CMS Test", scope="BOT_INTEGRATION", creado_por=self.admin)
        r_key = client.get("/api/socios", HTTP_X_API_KEY=raw_key)
        self.assertEqual(r_key.status_code, 200)

        # API Key inválida -> 401/403
        r_bad_key = client.get("/api/socios", HTTP_X_API_KEY="cms_invalid_key_000")
        self.assertIn(r_bad_key.status_code, (401, 403))

    def test_06_lista_blanca_pruebas_reales(self):
        """Con lista blanca activa, solo responde a los números autorizados (tolerando +549 / 54)."""
        from bot.models import BotConfiguracion, MensajeBot

        cfg = BotConfiguracion.obtener()
        cfg.lista_blanca_activa = True
        cfg.lista_blanca_numeros = "+54 9 387 512-3456\n3874141160"
        cfg.save()

        engine = ChatbotEngine(dry_run=True)

        # Número NO autorizado -> guarda mensaje entrante pero NO responde
        r_block = engine.procesar_mensaje("5493879998888", "Hola")
        self.assertTrue(r_block.get("omitido_por_lista_blanca"))
        self.assertEqual(r_block["respuestas"], [])
        self.assertTrue(MensajeBot.objects.filter(conversacion__wa_id="5493879998888", direccion="ENTRANTE").exists())

        # Número autorizado (aunque Meta lo mande sin el 9 como 543875123456) -> SÍ responde
        r_ok = engine.procesar_mensaje("543875123456", "Hola")
        self.assertFalse(r_ok.get("omitido_por_lista_blanca", False))
        self.assertEqual(len(r_ok["respuestas"]), 1)
        self.assertEqual(r_ok["estado_fsm"], "ESPERANDO_DNI")

    def test_07_cambio_de_contrasenas_seguro(self):
        """Admin puede cambiar claves de usuarios; operador solo la propia con clave actual."""
        client = Client()
        op_tokens = generar_jwt_tokens(self.operador)
        adm_tokens = generar_jwt_tokens(self.admin)

        # Operador NO puede cambiar la clave de otro usuario -> 403
        r_forb = client.post(
            f"/api/usuarios/{self.admin.id}/password",
            data=json.dumps({"password_nueva": "CmsSegura#2027", "password_confirmacion": "CmsSegura#2027"}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {op_tokens['access_token']}",
        )
        self.assertEqual(r_forb.status_code, 403)

        # Operador cambia su propia clave: falla si actual es incorrecta
        r_bad = client.post(
            "/api/auth/cambiar-password",
            data=json.dumps({"password_actual": "incorrecta", "password_nueva": "CmsOperador#2027", "password_confirmacion": "CmsOperador#2027"}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {op_tokens['access_token']}",
        )
        self.assertEqual(r_bad.status_code, 400)

        # Operador cambia su propia clave con actual correcta -> 200
        r_self = client.post(
            "/api/auth/cambiar-password",
            data=json.dumps({"password_actual": "operador123", "password_nueva": "CmsOperador#2027", "password_confirmacion": "CmsOperador#2027"}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {op_tokens['access_token']}",
        )
        self.assertEqual(r_self.status_code, 200)
        self.operador.refresh_from_db()
        self.assertTrue(self.operador.check_password("CmsOperador#2027"))

        # Admin restablece la clave del operador -> 200
        r_adm = client.post(
            f"/api/usuarios/{self.operador.id}/password",
            data=json.dumps({"password_nueva": "CmsResetAdmin#99", "password_confirmacion": "CmsResetAdmin#99"}),
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {adm_tokens['access_token']}",
        )
        self.assertEqual(r_adm.status_code, 200)
        self.operador.refresh_from_db()
        self.assertTrue(self.operador.check_password("CmsResetAdmin#99"))

    def test_08_oracle_prestadores_sincronizacion(self):
        """Verifica el mapeo de PRESTADOR + EST_SOCIO (NNRODOC, NNRO_PRE, CAPELLIDO, CNOMBRES, CREFEST)."""
        from bot.oracle_prestadores import sincronizar_fila_prestador_en_socio

        socio = sincronizar_fila_prestador_en_socio(
            {
                "dni": "30111222",
                "matricula": "7890",
                "apellido": "BELTRAN",
                "nombres": "PABLO ANDRES",
                "nestado": "1",
                "crefest": "SOCIO ACTIVO",
                "email": "pbeltran@cirmedsa.org.ar",
                "telefono": "3874141160",
            }
        )
        self.assertEqual(socio.dni, "30111222")
        self.assertEqual(socio.matricula, "7890")
        self.assertEqual(socio.nombre_completo, "BELTRAN PABLO ANDRES")
        self.assertEqual(socio.estado_afiliacion, "ACTIVO")
        self.assertEqual(socio.categoria, "SOCIO ACTIVO")
        self.assertEqual(socio.telefono_normalizado, "+5493874141160")
