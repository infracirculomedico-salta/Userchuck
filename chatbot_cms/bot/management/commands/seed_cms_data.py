"""
Comando de inicialización de datos del Chatbot Institucional — CMS.
Ejecutar con: python manage.py seed_cms_data
"""

import csv
import re
from datetime import date
from decimal import Decimal
from django.conf import settings
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from bot.models import (
    BotConfiguracion,
    ContenidoInstitucional,
    ObraSocialEstado,
    OperadorPerfil,
    Socio,
)


def normalizar_e164_ar(tel: str) -> str:
    digs = re.sub(r"\D+", "", tel or "")
    if not digs:
        return ""
    if digs.startswith("549"):
        return f"+{digs}"
    if digs.startswith("54"):
        return f"+549{digs[2:]}"
    if digs.startswith("0"):
        digs = digs[1:]
    if len(digs) >= 10:
        return f"+549{digs}"
    return tel


class Command(BaseCommand):
    help = "Precarga usuarios, socios del CSV oficial, contenidos institucionales y obras sociales."

    def handle(self, *args, **options):
        self._crear_usuarios()
        self._cargar_socios()
        self._cargar_contenidos()
        self._cargar_obras_sociales()
        BotConfiguracion.obtener()
        self.stdout.write(self.style.SUCCESS("✅ Datos iniciales del Chatbot CMS cargados correctamente."))

    def _crear_usuarios(self):
        usuarios = [
            ("admin", "admin123", "Administrador", "General CMS", "admin@cirmedsa.org.ar", "ADMIN", True),
            ("operador", "operador123", "Operador", "Atención al Socio", "atencion@cirmedsa.org.ar", "ATENCION_SOCIO", False),
            ("convenios", "convenios123", "Equipo", "Convenios CMS", "convenios@cirmedsa.org.ar", "CONVENIOS", False),
            ("administracion", "admincms123", "Equipo", "Administración", "admin_pagos@cirmedsa.org.ar", "ADMINISTRACION", False),
        ]
        for username, pwd, fn, ln, email, rol, is_super in usuarios:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "first_name": fn,
                    "last_name": ln,
                    "email": email,
                    "is_staff": is_super,
                    "is_superuser": is_super,
                },
            )
            if created:
                user.set_password(pwd)
                user.save()
            OperadorPerfil.objects.update_or_create(
                user=user,
                defaults={"rol": rol, "sector_asignado": rol, "activo": True},
            )

    def _cargar_socios(self):
        csv_path = settings.SOCIOS_CSV_DEFAULT
        if not csv_path.exists():
            return
        contenido = None
        for enc in ("utf-8-sig", "latin-1"):
            try:
                contenido = csv_path.read_text(encoding=enc)
                break
            except UnicodeDecodeError:
                continue
        if not contenido:
            return
        primera_linea = contenido.splitlines()[0] if contenido.splitlines() else ""
        delim = ";" if ";" in primera_linea else ("\t" if "\t" in primera_linea else ",")
        reader = csv.DictReader(contenido.splitlines(), delimiter=delim)
        for idx, row in enumerate(reader):
            row_up = {str(k).strip().upper(): (v or "").strip() for k, v in row.items() if k}
            dni = re.sub(r"\D+", "", row_up.get("DNI", ""))
            mat = re.sub(r"\D+", "", row_up.get("MATRICULA", ""))
            if not dni or not mat:
                continue
            monto_raw = re.sub(r"[^\d.]", "", row_up.get("MONTO", "0") or "0") or "0"
            Socio.objects.update_or_create(
                dni=dni,
                defaults={
                    "matricula": mat,
                    "nombre_completo": row_up.get("APEYNOM", ""),
                    "email": row_up.get("MAIL", ""),
                    "telefono_original": row_up.get("WHATSAPP", ""),
                    "telefono_normalizado": normalizar_e164_ar(row_up.get("WHATSAPP", "")),
                    "estado_consentimiento": row_up.get("ESTADO_CONSENTIMIENTO", "ACEPTO") or "ACEPTO",
                    "estado_afiliacion": "ACTIVO",
                    "categoria": "Socio Titular",
                    "saldo_pendiente": Decimal("24500.00") if idx % 3 == 0 else Decimal("0.00"),
                    "ultimo_periodo_facturado": row_up.get("PERIODO", "Noviembre 2026") or "Noviembre 2026",
                    "monto_ultima_liquidacion": Decimal(monto_raw),
                    "tramite_pendiente": row_up.get("TRAMITE", ""),
                },
            )

    def _cargar_contenidos(self):
        hoy = timezone.localdate()
        contenidos = [
            (
                "socios_requisitos_ingreso",
                "Requisitos Generales de Ingreso como Socio",
                "1. Mi situación como socio",
                False,
                "📋 *Requisitos Generales para Asociarse al Círculo Médico de Salta:*\n"
                "1. Título de Médico (original y copia) legalizado.\n"
                "2. Matrícula Profesional vigente emitida por el Colegio de Médicos de Salta.\n"
                "3. DNI (frente y dorso) y constancia de CUIT/AFIP.\n"
                "4. Certificado de ética profesional y seguro de mala praxis vigente.\n"
                "5. Ficha de solicitud de ingreso firmada en sede institucional.",
            ),
            (
                "pagos_medios_oficiales",
                "Medios de Pago Oficiales Publicados",
                "2. Cuotas, pagos y facturación",
                True,
                "💳 *Medios de Pago Habilitados — Círculo Médico de Salta:*\n"
                "• Débito automático por liquidación de honorarios.\n"
                "• Transferencia bancaria a cuenta institucional oficial (consultar CBU en el portal de socios).\n"
                "• Pago presencial en Tesorería (Sede Central, Urquiza 153).\n\n"
                "⚠️ *Seguridad:* Nunca envíes números de tarjeta ni claves bancarias por WhatsApp.",
            ),
            (
                "convenios_pase_padron",
                "Información Vigente sobre Pase de Padrón",
                "3. Convenios con obras sociales",
                True,
                "📑 *Pase de Padrón — Área de Convenios:*\n"
                "• Las altas y novedades de padrón se remiten mensualmente según el calendario acordado con cada obra social.\n"
                "• Para consultar el estado particular de tu alta en una obra social específica, elegí la opción *6 (Hablar con Convenios)*.",
            ),
            (
                "beneficio_sancor",
                "Beneficio Convenido: Sancor Salud",
                "4. Beneficios para socios",
                True,
                "🏥 *Beneficio Sancor Salud para Socios CMS:*\n"
                "• Planes corporativos bonificados para socios titulares activos con cuota al día.\n"
                "• Canal oficial: Atención al Socio del CMS.\n"
                "ℹ️ _Este menú informativo no gestiona incorporaciones ni bajas de familiares._",
            ),
            (
                "beneficio_medife",
                "Beneficio Convenido: Medifé",
                "4. Beneficios para socios",
                True,
                "🏥 *Beneficio Medifé para Socios CMS:*\n"
                "• Condiciones preferenciales en planes seleccionados para socios titulares activos.\n"
                "• Presentar constancia de socio activo ante el canal comercial habilitado.\n"
                "ℹ️ _Este menú no incluye gestiones de alta o baja de familiares._",
            ),
            (
                "beneficio_avalian",
                "Beneficio Convenido: Avalian",
                "4. Beneficios para socios",
                True,
                "🏥 *Beneficio Avalian para Socios CMS:*\n"
                "• Descuento institucional vigente para socios médicos con matrícula y afiliación activa.\n"
                "• Consultá las condiciones actuales por medio de Atención al Socio.\n"
                "ℹ️ _No incluye trámites de incorporación o baja de familiares._",
            ),
            (
                "beneficio_comerciales",
                "Otros Convenios y Beneficios Comerciales",
                "4. Beneficios para socios",
                True,
                "🎁 *Beneficios Comerciales Vigentes:*\n"
                "• Descuentos en hoteles, turismo, librerías médicas, indumentaria profesional y gastronomía adherida en Salta.\n"
                "• Se accede presentando credencial de socio activo del CMS.",
            ),
            (
                "beneficio_requisitos",
                "Requisitos para Acceder a Beneficios",
                "4. Beneficios para socios",
                False,
                "✅ *Requisitos Generales de Acceso a Beneficios:*\n"
                "• Ser socio activo del Círculo Médico de Salta.\n"
                "• Tener la situación societaria regularizada.\n"
                "• Presentar credencial vigente o certificado de socio activo.",
            ),
            (
                "tramite_certificado_activo",
                "Requisitos: Certificado de Socio Activo",
                "5. Trámites, certificados y subsidios",
                False,
                "📄 *Certificado de Socio Activo:*\n"
                "• Requiere afiliación activa y validación institucional por Atención al Socio.\n"
                "⚠️ _El asistente virtual registra tu solicitud; el certificado se emite únicamente tras validación administrativa._",
            ),
            (
                "tramite_praxis",
                "Requisitos: Certificado de Praxis",
                "5. Trámites, certificados y subsidios",
                False,
                "📄 *Certificado de Praxis:*\n"
                "• Requiere verificación de póliza/cobertura vigente y datos de matrícula.\n"
                "⚠️ _No se emiten certificados automáticamente por chat sin validación institucional._",
            ),
            (
                "tramite_mala_praxis",
                "Información sobre Mala Praxis",
                "5. Trámites, certificados y subsidios",
                False,
                "🛡️ *Cobertura de Mala Praxis:*\n"
                "• El Círculo Médico brinda asesoramiento y gestión de convenios de responsabilidad profesional médica.\n"
                "• Registraremos tu consulta para que Atención al Socio te informe las opciones vigentes.",
            ),
            (
                "tramite_subsidios",
                "Requisitos para Solicitud de Subsidios",
                "5. Trámites, certificados y subsidios",
                False,
                "🤝 *Subsidios Institucionales CMS:*\n"
                "• Disponibles según reglamento vigente (nacimiento, matrimonio, fallecimiento y contingencias contempladas).\n"
                "• Se requiere presentar documentación respaldatoria oficial.\n"
                "⚠️ _El bot solo registra la solicitud; ningún subsidio se otorga sin validación institucional._",
            ),
            (
                "sedes_tarifas",
                "Tarifas Publicadas de Predios y Sedes",
                "6. Predios, sedes y reservas",
                True,
                "🏡 *Tarifario Publicado — Predios y Sedes CMS:*\n"
                "• Club Médico Loma Balcón: quinchos, salones y canchas con arancel preferencial para socios.\n"
                "• Sede Social: salones de eventos y auditorio según franja horaria.\n"
                "ℹ️ _Los valores y disponibilidad definitivos se confirman al validar la reserva con el área de Sedes._",
            ),
            (
                "sedes_reglamento",
                "Reglamento de Uso de Predios y Sedes",
                "6. Predios, sedes y reservas",
                False,
                "📜 *Reglamento de Uso de Instalaciones:*\n"
                "1. Las reservas son exclusivas para socios activos (titular presente en el evento).\n"
                "2. Respetar horarios de ingreso, egreso y capacidad máxima del salón/quincho.\n"
                "3. Toda cancelación o reprogramación debe informarse al área de Sedes con antelación.",
            ),
        ]
        for clave, titulo, seccion, req_vig, texto in contenidos:
            ContenidoInstitucional.objects.update_or_create(
                clave=clave,
                defaults={
                    "titulo": titulo,
                    "seccion": seccion,
                    "requiere_vigencia": req_vig,
                    "fecha_vigencia": hoy,
                    "texto": texto,
                    "activo": True,
                },
            )

    def _cargar_obras_sociales(self):
        hoy = timezone.localdate()
        obras = [
            ("IPS", "IPS Salta (Instituto Provincial de Salud)", "ACTIVA", "Validación online obligatoria por sistema de órdenes digitales.", "Cobertura normal vigente."),
            ("OSDE", "OSDE Binario", "ACTIVA", "Autorización digital en línea con credencial activa.", "Facturación mensual según cronograma."),
            ("PAMI", "INSSJP — PAMI", "ACTIVA", "Sistema OME / receta electrónica obligatoria.", "Verificar cápita asignada antes de atender."),
            ("OSECAC", "OSECAC", "LIMITADA", "Autorización previa obligatoria en delegación para prácticas de alta complejidad.", "Demoras en autorización de prácticas programadas."),
            ("OSPRERA", "OSPRERA", "SUSPENDIDA", "Prestación momentáneamente suspendida por convenio.", "Atención particular hasta nuevo aviso de Convenios."),
        ]
        for cod, nom, est, mod, obs in obras:
            ObraSocialEstado.objects.update_or_create(
                codigo=cod,
                defaults={
                    "nombre": nom,
                    "estado": est,
                    "modalidad_trabajo": mod,
                    "observaciones": obs,
                    "fecha_vigencia": hoy,
                },
            )
