"""
Modelos de base de datos del Chatbot Institucional WhatsApp — Círculo Médico de Salta.
Soporta SQLite en desarrollo y Oracle OCI en producción.
"""

import hashlib
import secrets
from datetime import timedelta
from django.conf import settings
from django.contrib.auth.models import User
from django.db import models
from django.utils import timezone


class OperadorPerfil(models.Model):
    ROLES = [
        ("ADMIN", "Administrador General"),
        ("ATENCION_SOCIO", "Atención al Socio"),
        ("CONVENIOS", "Área de Convenios"),
        ("ADMINISTRACION", "Administración y Facturación"),
        ("SOCIOS", "Área de Socios"),
        ("SEDES", "Predios, Sedes y Reservas"),
        ("OPERADOR", "Operador General"),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="perfil_cms")
    rol = models.CharField(max_length=30, choices=ROLES, default="ATENCION_SOCIO")
    sector_asignado = models.CharField(max_length=40, blank=True, default="")
    activo = models.BooleanField(default=True)
    ultimo_acceso = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Perfil de Operador"
        verbose_name_plural = "Perfiles de Operadores"

    def __str__(self):
        return f"{self.user.username} ({self.rol})"


class ApiClientKey(models.Model):
    """Llaves de API seguras (solo se almacena el hash SHA-256, nunca texto plano)."""

    SCOPES = [
        ("READ_ONLY", "Solo Lectura"),
        ("BOT_INTEGRATION", "Integración Bot / Consultas"),
        ("FULL_ADMIN", "Administración Completa"),
    ]

    nombre = models.CharField(max_length=120)
    prefijo = models.CharField(max_length=16, db_index=True)
    key_hash = models.CharField(max_length=64, unique=True)
    scope = models.CharField(max_length=30, choices=SCOPES, default="BOT_INTEGRATION")
    creado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    activo = models.BooleanField(default=True)
    expira_en = models.DateTimeField(null=True, blank=True)
    ultimo_uso = models.DateTimeField(null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creado_en"]
        verbose_name = "API Key de Integración"
        verbose_name_plural = "API Keys de Integración"

    @classmethod
    def crear_nueva(cls, nombre: str, scope: str = "BOT_INTEGRATION", creado_por=None, dias_vigencia: int = 180):
        raw_token = f"cms_{secrets.token_urlsafe(32)}"
        prefijo = raw_token[:12]
        key_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        expira = timezone.now() + timedelta(days=dias_vigencia) if dias_vigencia else None
        obj = cls.objects.create(
            nombre=nombre,
            prefijo=prefijo,
            key_hash=key_hash,
            scope=scope,
            creado_por=creado_por,
            expira_en=expira,
        )
        return obj, raw_token

    def esta_vigente(self) -> bool:
        if not self.activo:
            return False
        if self.expira_en and timezone.now() > self.expira_en:
            return False
        return True

    def __str__(self):
        return f"{self.nombre} ({self.prefijo}...)"


class Socio(models.Model):
    """Padrón oficial de socios médicos del Círculo Médico de Salta."""

    ESTADOS_AFILIACION = [
        ("ACTIVO", "Socio Activo"),
        ("PENDIENTE", "Trámite de Ingreso Pendiente"),
        ("SUSPENDIDO", "Suspendido"),
        ("BAJA", "Dado de Baja"),
    ]

    dni = models.CharField(max_length=20, unique=True, db_index=True)
    matricula = models.CharField(max_length=20, unique=True, db_index=True)
    nombre_completo = models.CharField(max_length=160)
    email = models.EmailField(blank=True, default="")
    telefono_original = models.CharField(max_length=40, blank=True, default="")
    telefono_normalizado = models.CharField(max_length=25, blank=True, default="", db_index=True)
    estado_consentimiento = models.CharField(max_length=20, default="ACEPTO")
    estado_afiliacion = models.CharField(max_length=20, choices=ESTADOS_AFILIACION, default="ACTIVO")
    categoria = models.CharField(max_length=60, default="Socio Titular")
    saldo_pendiente = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    ultimo_periodo_facturado = models.CharField(max_length=40, blank=True, default="Noviembre 2026")
    monto_ultima_liquidacion = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    tramite_pendiente = models.CharField(max_length=160, blank=True, default="")
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre_completo"]
        verbose_name = "Socio Médico"
        verbose_name_plural = "Padrón de Socios Médicos"

    def __str__(self):
        return f"{self.nombre_completo} (MP {self.matricula} - DNI {self.dni})"


class ContenidoInstitucional(models.Model):
    """Respuestas automáticas institucionales editables por administradores con fecha de vigencia."""

    clave = models.CharField(max_length=60, unique=True, db_index=True)
    titulo = models.CharField(max_length=140)
    seccion = models.CharField(max_length=40)
    texto = models.TextField()
    fecha_vigencia = models.DateField(null=True, blank=True)
    requiere_vigencia = models.BooleanField(default=False)
    activo = models.BooleanField(default=True)
    actualizado_por = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["seccion", "clave"]
        verbose_name = "Contenido Institucional"
        verbose_name_plural = "Contenidos Institucionales"

    def __str__(self):
        return f"[{self.seccion}] {self.titulo}"


class ObraSocialEstado(models.Model):
    """Información vigente validada por el área de Convenios (pase de padrón, suspensiones, modalidades)."""

    ESTADOS = [
        ("ACTIVA", "Activa / Normal"),
        ("SUSPENDIDA", "Suspendida"),
        ("LIMITADA", "Disponibilidad Limitada"),
    ]

    codigo = models.CharField(max_length=30, unique=True)
    nombre = models.CharField(max_length=120)
    estado = models.CharField(max_length=20, choices=ESTADOS, default="ACTIVA")
    modalidad_trabajo = models.TextField(blank=True, default="")
    observaciones = models.TextField(blank=True, default="")
    fecha_vigencia = models.DateField(default=timezone.localdate)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["nombre"]
        verbose_name = "Obra Social (Convenios)"
        verbose_name_plural = "Obras Sociales (Convenios)"

    def __str__(self):
        return f"{self.nombre} ({self.estado})"


class BotConfiguracion(models.Model):
    """Parámetros globales operativos del chatbot institucional."""

    horario_atencion = models.CharField(
        max_length=200,
        default="Lunes a Viernes de 08:00 a 16:00 hs (Salta)",
    )
    integracion_sistema_oficial = models.BooleanField(
        default=True,
        help_text="Si está activa, permite consultar estado de socio y saldos validados.",
    )
    encuesta_habilitada = models.BooleanField(default=True)
    modo_dry_run_meta = models.BooleanField(
        default=True,
        help_text="En True no dispara llamadas HTTP reales a Meta al simular/probar.",
    )
    lista_blanca_activa = models.BooleanField(
        default=False,
        help_text="Si está activa, el bot solo responde por WhatsApp real a los números en lista blanca.",
    )
    lista_blanca_numeros = models.TextField(
        blank=True,
        default="",
        help_text="Teléfonos autorizados para pruebas reales (uno por línea o separados por coma, ej: +5493875123456).",
    )
    minutos_expiracion_identidad = models.PositiveIntegerField(default=120)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Configuración del Bot"
        verbose_name_plural = "Configuración del Bot"

    @classmethod
    def obtener(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj

    def obtener_lista_blanca_limpia(self) -> list[str]:
        import re
        raw = self.lista_blanca_numeros or ""
        items = re.split(r"[\n,;]+", raw)
        return [re.sub(r"\D+", "", item) for item in items if re.sub(r"\D+", "", item)]

    def numero_en_lista_blanca(self, wa_id: str) -> bool:
        """Verifica si un wa_id está autorizado (tolera +549 / 54 / últimos 10 dígitos AR)."""
        import re
        permitidos = self.obtener_lista_blanca_limpia()
        if not permitidos:
            return False
        objetivo = re.sub(r"\D+", "", wa_id or "")
        if not objetivo:
            return False
        ult10_obj = objetivo[-10:] if len(objetivo) >= 10 else objetivo
        for num in permitidos:
            if objetivo == num:
                return True
            ult10_num = num[-10:] if len(num) >= 10 else num
            if len(ult10_obj) >= 10 and ult10_obj == ult10_num:
                return True
        return False


class ConversacionBot(models.Model):
    """Sesión de conversación WhatsApp con máquina de estados (FSM) y control de ventana 24h."""

    ESTADOS_FSM = [
        ("INICIO", "Inicio / Saludo"),
        ("ESPERANDO_DNI", "Esperando DNI del Socio"),
        ("ESPERANDO_MATRICULA", "Esperando Matrícula del Socio"),
        ("NO_SOCIO_DERIVACION", "No Socio — Ofrecer Derivación"),
        ("MENU_PRINCIPAL", "Menú Principal (8 Opciones)"),
        ("SUBMENU", "Submenú de Segunda Recepción"),
        ("ESPERANDO_DETALLE_DERIVACION", "Esperando Motivo / Detalle para Derivación"),
        ("ESPERANDO_CONSULTA_OBRA_SOCIAL", "Esperando Nombre de Obra Social"),
        ("ESPERANDO_EXPEDIENTE", "Esperando Número de Expediente"),
        ("ESPERANDO_ENCUESTA", "Esperando Respuesta de Encuesta (3 Botones)"),
        ("ESPERANDO_CONTINUAR", "Ofreciendo Volver al Menú o Finalizar"),
        ("DERIVADO_HUMANO", "Derivado a Operador / Área"),
        ("OPT_OUT", "Baja de Comunicaciones (Opt-out Meta)"),
    ]

    wa_id = models.CharField(max_length=32, unique=True, db_index=True)
    wa_name = models.CharField(max_length=120, blank=True, default="")
    socio = models.ForeignKey(Socio, on_delete=models.SET_NULL, null=True, blank=True, related_name="conversaciones")
    identidad_verificada = models.BooleanField(default=False)
    verificada_en = models.DateTimeField(null=True, blank=True)
    estado_fsm = models.CharField(max_length=40, choices=ESTADOS_FSM, default="INICIO")
    menu_actual = models.CharField(max_length=20, blank=True, default="")
    subopcion_actual = models.CharField(max_length=30, blank=True, default="")
    contexto_json = models.JSONField(default=dict, blank=True)
    opt_out = models.BooleanField(default=False)
    ultimo_mensaje_entrante = models.DateTimeField(null=True, blank=True)
    ultimo_mensaje_en = models.DateTimeField(auto_now=True)
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-ultimo_mensaje_en"]
        verbose_name = "Conversación del Bot"
        verbose_name_plural = "Conversaciones del Bot"

    @property
    def ventana_24h_activa(self) -> bool:
        if not self.ultimo_mensaje_entrante:
            return False
        return (timezone.now() - self.ultimo_mensaje_entrante) < timedelta(hours=24)

    @property
    def tiempo_restante_24h(self) -> str:
        if not self.ultimo_mensaje_entrante:
            return "Cerrada"
        transcurrido = timezone.now() - self.ultimo_mensaje_entrante
        restante = timedelta(hours=24) - transcurrido
        if restante.total_seconds() <= 0:
            return "Cerrada"
        horas = int(restante.total_seconds() // 3600)
        minutos = int((restante.total_seconds() % 3600) // 60)
        return f"{horas}h {minutos}m"

    def __str__(self):
        nombre = self.socio.nombre_completo if self.socio else (self.wa_name or self.wa_id)
        return f"{nombre} ({self.wa_id}) — {self.estado_fsm}"


class MensajeBot(models.Model):
    """Historial auditable de cada mensaje entrante y saliente (incluyendo payload oficial Meta)."""

    DIRECCIONES = [
        ("ENTRANTE", "Entrante (Socio)"),
        ("SALIENTE", "Saliente (Bot / Operador)"),
    ]

    conversacion = models.ForeignKey(ConversacionBot, on_delete=models.CASCADE, related_name="mensajes")
    direccion = models.CharField(max_length=12, choices=DIRECCIONES)
    tipo = models.CharField(max_length=30, default="text")
    texto = models.TextField(blank=True, default="")
    payload_meta = models.JSONField(default=dict, blank=True)
    wsp_msg_id = models.CharField(max_length=180, blank=True, default="", db_index=True)
    estado_envio = models.CharField(max_length=30, default="recibido")
    enviado_por_bot = models.BooleanField(default=True)
    operador = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["creado_en"]
        verbose_name = "Mensaje del Bot"
        verbose_name_plural = "Mensajes del Bot"

    def __str__(self):
        return f"[{self.direccion}] {self.conversacion.wa_id}: {self.texto[:50]}"


class DerivacionTicket(models.Model):
    """Registro de derivaciones, reclamos, solicitudes y expedientes por área competente."""

    SECTORES = [
        ("ATENCION_SOCIO", "Atención al Socio"),
        ("SOCIOS", "Área de Socios"),
        ("ADMINISTRACION", "Administración y Facturación"),
        ("CONVENIOS", "Área de Convenios"),
        ("SEDES", "Predios, Sedes y Reservas"),
        ("RECLAMOS", "Reclamos y Sugerencias"),
    ]

    PRIORIDADES = [
        ("ALTA", "Prioridad Alta (Urgente)"),
        ("MEDIA", "Prioridad Media"),
        ("NORMAL", "Normal"),
    ]

    ESTADOS = [
        ("PENDIENTE", "Pendiente de Atención"),
        ("EN_GESTION", "En Gestión"),
        ("RESUELTO", "Resuelto"),
        ("CERRADO", "Cerrado"),
    ]

    expediente = models.CharField(max_length=24, unique=True, db_index=True)
    conversacion = models.ForeignKey(ConversacionBot, on_delete=models.CASCADE, related_name="tickets")
    socio = models.ForeignKey(Socio, on_delete=models.SET_NULL, null=True, blank=True, related_name="tickets")
    wa_id = models.CharField(max_length=32, db_index=True)
    nombre_contacto = models.CharField(max_length=160, blank=True, default="")
    dni_informado = models.CharField(max_length=20, blank=True, default="")
    matricula_informada = models.CharField(max_length=20, blank=True, default="")
    sector = models.CharField(max_length=30, choices=SECTORES, db_index=True)
    opcion_origen = models.CharField(max_length=120, blank=True, default="")
    prioridad = models.CharField(max_length=15, choices=PRIORIDADES, default="NORMAL", db_index=True)
    motivo = models.TextField()
    estado = models.CharField(max_length=20, choices=ESTADOS, default="PENDIENTE", db_index=True)
    resolucion_detalle = models.TextField(blank=True, default="")
    notificado_al_socio = models.BooleanField(default=False)
    metodo_notificacion = models.CharField(max_length=30, blank=True, default="")
    asignado_a = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)
    resuelto_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creado_en"]
        verbose_name = "Derivación / Expediente"
        verbose_name_plural = "Derivaciones y Expedientes"

    @classmethod
    def generar_expediente(cls) -> str:
        anio = timezone.localdate().year
        prefijo = f"CMS-{anio}-"
        ultimo = cls.objects.filter(expediente__startswith=prefijo).order_by("-id").first()
        siguiente = 1
        if ultimo:
            try:
                siguiente = int(ultimo.expediente.split("-")[-1]) + 1
            except (ValueError, IndexError):
                siguiente = cls.objects.count() + 1
        return f"{prefijo}{siguiente:04d}"

    def __str__(self):
        return f"{self.expediente} [{self.sector}] ({self.estado})"


class EncuestaSatisfaccion(models.Model):
    """Encuesta de 3 botones rápidos (Meta compliant) tras resolver una consulta."""

    CALIFICACIONES = [
        ("EXCELENTE", "Excelente"),
        ("REGULAR", "Regular"),
        ("MALA", "Mala"),
    ]

    conversacion = models.ForeignKey(ConversacionBot, on_delete=models.CASCADE, related_name="encuestas")
    socio = models.ForeignKey(Socio, on_delete=models.SET_NULL, null=True, blank=True)
    ticket = models.ForeignKey(DerivacionTicket, on_delete=models.SET_NULL, null=True, blank=True)
    calificacion = models.CharField(max_length=20, choices=CALIFICACIONES)
    opcion_evaluada = models.CharField(max_length=120, blank=True, default="")
    creada_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-creada_en"]
        verbose_name = "Encuesta de Satisfacción"
        verbose_name_plural = "Encuestas de Satisfacción"


class ApiAuditLog(models.Model):
    """Registro de auditoría de seguridad para llamadas a APIs y Webhook."""

    metodo = models.CharField(max_length=10)
    ruta = models.CharField(max_length=220, db_index=True)
    usuario = models.CharField(max_length=100, blank=True, default="anonimo")
    auth_tipo = models.CharField(max_length=30, default="ANON")
    ip_origen = models.CharField(max_length=64, blank=True, default="")
    status_code = models.PositiveSmallIntegerField(default=200)
    detalle = models.CharField(max_length=255, blank=True, default="")
    fecha = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-fecha"]
        verbose_name = "Auditoría de API"
        verbose_name_plural = "Auditoría de APIs"
