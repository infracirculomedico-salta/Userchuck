"""
Catálogo estructurado de Menús, Submenús, Reglas de Negocio y Textos del
Chatbot Institucional — Círculo Médico de Salta (CMS).

Cumple estrictamente con:
- Todos los requisitos del documento 'Propuesta de BOT institucional' (8 opciones + 41 subopciones).
- Reglas de Meta WhatsApp Cloud API:
  * List Messages: título de cada fila <= 24 caracteres, descripción <= 72 caracteres, botón <= 20 caracteres.
  * Reply Buttons: máximo 3 botones de <= 20 caracteres.
  * Exclusión obligatoria en menú 4 (Beneficios): NO Swiss Medical ni alta/baja de familiares.
"""

from bot.meta_client import MAX_LIST_ROW_DESC, MAX_LIST_ROW_TITLE

# Menú Principal (8 Opciones) — Híbrido: Lista Interactiva Meta + Respuesta numérica 1-8
MENU_PRINCIPAL = [
    {
        "num": "1",
        "id": "MAIN_1",
        "title": "1. Mi situación socio",
        "full_title": "1. Mi situación como socio",
        "description": "Afiliación, actualización de datos, ingreso o baja",
        "keywords": ["socio", "afiliacion", "afiliación", "situacion", "situación", "baja", "categoria"],
        "sector_default": "SOCIOS",
        "regla_bot": "Enviar requisitos generales. Validar identidad antes de consultar o modificar información personal.",
        "submenus": [
            {
                "num": "1",
                "id": "SUB_1_1",
                "title": "1. Estado afiliación",
                "full_title": "Consultar estado de afiliación",
                "description": "Ver estado de afiliación actual en el sistema del CMS",
                "action": "consulta_integrada_afiliacion",
                "sector": "SOCIOS",
            },
            {
                "num": "2",
                "id": "SUB_1_2",
                "title": "2. Actualizar datos",
                "full_title": "Actualizar datos personales",
                "description": "Solicitar actualización de teléfono, domicilio o email",
                "action": "derivar",
                "sector": "SOCIOS",
                "prompt_motivo": "Por favor indicame qué datos personales necesitás actualizar (ej. domicilio, email, teléfono o especialidad).",
            },
            {
                "num": "3",
                "id": "SUB_1_3",
                "title": "3. Requisitos ingreso",
                "full_title": "Conocer requisitos para asociarme",
                "description": "Documentación y condiciones generales de ingreso al CMS",
                "action": "contenido",
                "contenido_clave": "socios_requisitos_ingreso",
                "sector": "SOCIOS",
            },
            {
                "num": "4",
                "id": "SUB_1_4",
                "title": "4. Baja o categoría",
                "full_title": "Solicitar baja o cambio de categoría",
                "description": "Gestionar cambio de categoría societaria o solicitud de baja",
                "action": "derivar",
                "sector": "SOCIOS",
                "prompt_motivo": "Indicame si solicitás un cambio de categoría o una baja societaria, y una breve aclaración para el área de Socios.",
            },
            {
                "num": "5",
                "id": "SUB_1_5",
                "title": "5. Mi situación socio",
                "full_title": "Consultar mi situación como socio",
                "description": "Resumen integral de tu estado, categoría y trámites",
                "action": "consulta_integrada_situacion",
                "sector": "SOCIOS",
            },
            {
                "num": "6",
                "id": "SUB_1_6",
                "title": "6. Hablar con Socios",
                "full_title": "Hablar con el área de Socios",
                "description": "Derivar tu consulta a un operador del área de Socios",
                "action": "derivar",
                "sector": "SOCIOS",
                "prompt_motivo": "Contame brevemente el motivo de tu consulta para derivarte al área de Socios sin que repitas tus datos.",
            },
        ],
    },
    {
        "num": "2",
        "id": "MAIN_2",
        "title": "2. Cuotas y facturación",
        "full_title": "2. Cuotas, pagos y facturación",
        "description": "Deudas, medios de pago, comprobantes y pagos informados",
        "keywords": ["cuota", "cuotas", "pago", "pagos", "deuda", "saldo", "factura", "facturacion", "liquidacion"],
        "sector_default": "ADMINISTRACION",
        "regla_bot": "Mostrar saldos únicamente con validación de identidad e integración oficial. No confirmar acreditación sin verificarla.",
        "submenus": [
            {
                "num": "1",
                "id": "SUB_2_1",
                "title": "1. Deuda o saldo",
                "full_title": "Consultar deuda o saldo pendiente",
                "description": "Consulta segura de saldo pendiente (requiere integración oficial)",
                "action": "consulta_integrada_saldo",
                "sector": "ADMINISTRACION",
            },
            {
                "num": "2",
                "id": "SUB_2_2",
                "title": "2. Medios de pago",
                "full_title": "Conocer medios de pago",
                "description": "Canales habilitados, CBU institucional y débito automático",
                "action": "contenido",
                "contenido_clave": "pagos_medios_oficiales",
                "sector": "ADMINISTRACION",
            },
            {
                "num": "3",
                "id": "SUB_2_3",
                "title": "3. Factura/comprobante",
                "full_title": "Solicitar factura o comprobante",
                "description": "Pedir copia de factura o comprobante emitido",
                "action": "derivar",
                "sector": "ADMINISTRACION",
                "prompt_motivo": "Indicame el período o número de factura/comprobante que necesitás solicitar a Administración.",
            },
            {
                "num": "4",
                "id": "SUB_2_4",
                "title": "4. Informar un pago",
                "full_title": "Informar un pago realizado",
                "description": "Registrar aviso de pago (sujeto a verificación administrativa)",
                "action": "derivar_aviso_pago",
                "sector": "ADMINISTRACION",
                "prompt_motivo": (
                    "Por favor indicame fecha, monto y medio de pago utilizado (NO envíes datos de tarjetas ni claves).\n"
                    "⚠️ Recordá que este registro no confirma acreditación hasta que Administración lo verifique."
                ),
            },
            {
                "num": "5",
                "id": "SUB_2_5",
                "title": "5. Importe facturado",
                "full_title": "Consultar un importe facturado",
                "description": "Ver último importe liquidado/facturado o consultar diferencias",
                "action": "consulta_integrada_facturado",
                "sector": "ADMINISTRACION",
            },
            {
                "num": "6",
                "id": "SUB_2_6",
                "title": "6. Hablar con Admin.",
                "full_title": "Hablar con Administración",
                "description": "Derivación directa al área de Administración y Facturación",
                "action": "derivar",
                "sector": "ADMINISTRACION",
                "prompt_motivo": "Describime brevemente tu consulta para derivarla al área de Administración.",
            },
        ],
    },
    {
        "num": "3",
        "id": "MAIN_3",
        "title": "3. Convenios Obras Soc.",
        "full_title": "3. Convenios con obras sociales",
        "description": "Pase de padrón, trámites, suspendidas y modalidades",
        "keywords": ["convenio", "convenios", "obra social", "obras sociales", "padron", "padrón", "suspendida"],
        "sector_default": "CONVENIOS",
        "regla_bot": "Publicar solo información vigente y validada por Convenios con fecha de vigencia. Escalar casos particulares a Convenios.",
        "submenus": [
            {
                "num": "1",
                "id": "SUB_3_1",
                "title": "1. Trámites pendientes",
                "full_title": "Consultar trámites pendientes",
                "description": "Revisar trámites en curso o escalar consulta a Convenios",
                "action": "consulta_integrada_tramites_convenios",
                "sector": "CONVENIOS",
            },
            {
                "num": "2",
                "id": "SUB_3_2",
                "title": "2. Pase de padrón",
                "full_title": "Consultar pase de padrón",
                "description": "Información vigente de pase de padrón y derivación particular",
                "action": "contenido_con_vigencia",
                "contenido_clave": "convenios_pase_padron",
                "sector": "CONVENIOS",
            },
            {
                "num": "3",
                "id": "SUB_3_3",
                "title": "3. Obras Soc. suspend.",
                "full_title": "Conocer obras sociales suspendidas",
                "description": "Listado oficial vigente de obras sociales suspendidas/limitadas",
                "action": "obras_sociales_suspendidas",
                "sector": "CONVENIOS",
            },
            {
                "num": "4",
                "id": "SUB_3_4",
                "title": "4. Modalidad trabajo",
                "full_title": "Consultar modalidad de trabajo de una obra social",
                "description": "Consultar modalidad vigente por nombre de obra social",
                "action": "pedir_obra_social",
                "sector": "CONVENIOS",
            },
            {
                "num": "5",
                "id": "SUB_3_5",
                "title": "5. Otras consultas",
                "full_title": "Otras consultas sobre obras sociales",
                "description": "Registrar consulta particular para el área de Convenios",
                "action": "derivar",
                "sector": "CONVENIOS",
                "prompt_motivo": "Indicame la obra social y el detalle de tu consulta para escalarla al área de Convenios.",
            },
            {
                "num": "6",
                "id": "SUB_3_6",
                "title": "6. Hablar con Convenios",
                "full_title": "Hablar con Convenios",
                "description": "Derivación directa a un operador de Convenios",
                "action": "derivar",
                "sector": "CONVENIOS",
                "prompt_motivo": "Contame brevemente tu consulta para derivarte al área de Convenios.",
            },
        ],
    },
    {
        "num": "4",
        "id": "MAIN_4",
        "title": "4. Beneficios socios",
        "full_title": "4. Beneficios para socios",
        "description": "Sancor Salud, Medifé, Avalian y beneficios comerciales",
        "keywords": ["beneficio", "beneficios", "sancor", "medife", "medifé", "avalian", "prepaga", "descuento"],
        "sector_default": "ATENCION_SOCIO",
        "regla_bot": "Informar condiciones y canales oficiales aprobados. Derivar a Atención al Socio; NO incluir Swiss Medical ni alta/baja de familiares.",
        "submenus": [
            {
                "num": "1",
                "id": "SUB_4_1",
                "title": "1. Sancor Salud",
                "full_title": "Consultar beneficio con Sancor Salud",
                "description": "Condiciones y canales oficiales vigentes para Sancor Salud",
                "action": "contenido",
                "contenido_clave": "beneficio_sancor",
                "sector": "ATENCION_SOCIO",
            },
            {
                "num": "2",
                "id": "SUB_4_2",
                "title": "2. Medifé",
                "full_title": "Consultar beneficio con Medifé",
                "description": "Condiciones y canales oficiales vigentes para Medifé",
                "action": "contenido",
                "contenido_clave": "beneficio_medife",
                "sector": "ATENCION_SOCIO",
            },
            {
                "num": "3",
                "id": "SUB_4_3",
                "title": "3. Avalian",
                "full_title": "Consultar beneficio con Avalian",
                "description": "Condiciones y canales oficiales vigentes para Avalian",
                "action": "contenido",
                "contenido_clave": "beneficio_avalian",
                "sector": "ATENCION_SOCIO",
            },
            {
                "num": "4",
                "id": "SUB_4_4",
                "title": "4. Otros convenios",
                "full_title": "Otros convenios y beneficios comerciales",
                "description": "Beneficios comerciales vigentes para socios del CMS",
                "action": "contenido",
                "contenido_clave": "beneficio_comerciales",
                "sector": "ATENCION_SOCIO",
            },
            {
                "num": "5",
                "id": "SUB_4_5",
                "title": "5. Requisitos acceso",
                "full_title": "Requisitos para acceder a beneficios",
                "description": "Condiciones generales de acceso a beneficios vigentes",
                "action": "contenido",
                "contenido_clave": "beneficio_requisitos",
                "sector": "ATENCION_SOCIO",
            },
            {
                "num": "6",
                "id": "SUB_4_6",
                "title": "6. Atención al Socio",
                "full_title": "Hablar con Atención al Socio",
                "description": "Derivación a Atención al Socio por beneficios vigentes",
                "action": "derivar",
                "sector": "ATENCION_SOCIO",
                "prompt_motivo": "Indicame sobre qué beneficio querés consultar para derivarte a Atención al Socio.",
            },
        ],
    },
    {
        "num": "5",
        "id": "MAIN_5",
        "title": "5. Trámites y certif.",
        "full_title": "5. Trámites, certificados y subsidios",
        "description": "Socio activo, ingreso, praxis, mala praxis y subsidios",
        "keywords": ["tramite", "trámite", "certificado", "praxis", "mala praxis", "subsidio", "subsidios"],
        "sector_default": "ATENCION_SOCIO",
        "regla_bot": "Presentar requisitos y documentación necesaria. Registrar solicitud y derivar; NO emitir certificados ni otorgar subsidios sin validación institucional.",
        "submenus": [
            {
                "num": "1",
                "id": "SUB_5_1",
                "title": "1. Cert. socio activo",
                "full_title": "Solicitar certificado de socio activo",
                "description": "Requisitos y registro de solicitud (sujeto a validación)",
                "action": "contenido_y_derivar",
                "contenido_clave": "tramite_certificado_activo",
                "sector": "ATENCION_SOCIO",
                "prompt_motivo": "Para registrar tu solicitud de Certificado de Socio Activo, indicame ante qué entidad lo presentarás.",
            },
            {
                "num": "2",
                "id": "SUB_5_2",
                "title": "2. Doc. de ingreso",
                "full_title": "Consultar documentación para ingreso como socio",
                "description": "Listado de documentación requerida para nuevos ingresos",
                "action": "contenido",
                "contenido_clave": "socios_requisitos_ingreso",
                "sector": "ATENCION_SOCIO",
            },
            {
                "num": "3",
                "id": "SUB_5_3",
                "title": "3. Cert. de praxis",
                "full_title": "Solicitar certificado de praxis",
                "description": "Requisitos y solicitud de certificado de praxis",
                "action": "contenido_y_derivar",
                "contenido_clave": "tramite_praxis",
                "sector": "ATENCION_SOCIO",
                "prompt_motivo": "Indicame el detalle o destino de tu Certificado de Praxis para registrar la solicitud en Atención al Socio.",
            },
            {
                "num": "4",
                "id": "SUB_5_4",
                "title": "4. Mala praxis",
                "full_title": "Consulta sobre mala praxis",
                "description": "Información y derivación sobre cobertura de mala praxis",
                "action": "contenido_y_derivar",
                "contenido_clave": "tramite_mala_praxis",
                "sector": "ATENCION_SOCIO",
                "prompt_motivo": "Describime brevemente tu consulta sobre mala praxis para derivarla a Atención al Socio.",
            },
            {
                "num": "5",
                "id": "SUB_5_5",
                "title": "5. Solicitar subsidios",
                "full_title": "Solicitar subsidios",
                "description": "Requisitos y registro de solicitud (sujeto a validación)",
                "action": "contenido_y_derivar",
                "contenido_clave": "tramite_subsidios",
                "sector": "ATENCION_SOCIO",
                "prompt_motivo": "Indicame qué tipo de subsidio deseás solicitar (nacimiento, casamiento, fallecimiento, salud, etc.) para registrar tu trámite.",
            },
            {
                "num": "6",
                "id": "SUB_5_6",
                "title": "6. Atención trámites",
                "full_title": "Hablar con Atención al Socio para trámites",
                "description": "Derivación a Atención al Socio para seguimiento de trámites",
                "action": "derivar",
                "sector": "ATENCION_SOCIO",
                "prompt_motivo": "Contame qué trámite necesitás gestionar para derivarte a Atención al Socio.",
            },
        ],
    },
    {
        "num": "6",
        "id": "MAIN_6",
        "title": "6. Predios y reservas",
        "full_title": "6. Predios, sedes y reservas",
        "description": "Disponibilidad, reservas, tarifas y reglamentos",
        "keywords": ["predio", "predios", "sede", "sedes", "reserva", "reservas", "tarifa", "salon", "quincho"],
        "sector_default": "SEDES",
        "regla_bot": "No confirmar disponibilidad ni reservas sin consultar el sistema real o recibir confirmación del área responsable.",
        "submenus": [
            {
                "num": "1",
                "id": "SUB_6_1",
                "title": "1. Disponibilidad",
                "full_title": "Consultar disponibilidad",
                "description": "Consultar fechas (siempre sujeta a confirmación del área)",
                "action": "derivar_sin_confirmar_reserva",
                "sector": "SEDES",
                "prompt_motivo": "Indicame sede/predio, espacio y fecha tentativa que querés consultar. ⚠️ La disponibilidad será confirmada únicamente por el área de Sedes.",
            },
            {
                "num": "2",
                "id": "SUB_6_2",
                "title": "2. Solicitar reserva",
                "full_title": "Solicitar reserva",
                "description": "Enviar pedido de reserva (no confirmada hasta validación)",
                "action": "derivar_sin_confirmar_reserva",
                "sector": "SEDES",
                "prompt_motivo": "Indicame predio/sede, fecha, horario y cantidad estimada de personas. ⚠️ El pedido queda sujeto a confirmación del área de Reservas.",
            },
            {
                "num": "3",
                "id": "SUB_6_3",
                "title": "3. Consultar tarifas",
                "full_title": "Consultar tarifas",
                "description": "Tarifario vigente publicado para predios y salones",
                "action": "contenido_con_vigencia",
                "contenido_clave": "sedes_tarifas",
                "sector": "SEDES",
            },
            {
                "num": "4",
                "id": "SUB_6_4",
                "title": "4. Reglamento de uso",
                "full_title": "Consultar reglamento de uso",
                "description": "Normas generales de uso de predios, salones y sedes",
                "action": "contenido",
                "contenido_clave": "sedes_reglamento",
                "sector": "SEDES",
            },
            {
                "num": "5",
                "id": "SUB_6_5",
                "title": "5. Modificar/cancelar",
                "full_title": "Modificar o cancelar una reserva",
                "description": "Solicitar cambio de fecha o cancelación de reserva",
                "action": "derivar",
                "sector": "SEDES",
                "prompt_motivo": "Indicame la fecha/sede de tu reserva actual y si necesitás modificarla o cancelarla.",
            },
            {
                "num": "6",
                "id": "SUB_6_6",
                "title": "6. Inconvenientes sedes",
                "full_title": "Informar inconvenientes en instalaciones",
                "description": "Reportar incidente o urgencia en instalaciones (Prioridad Alta)",
                "action": "derivar_prioridad_alta",
                "sector": "SEDES",
                "prompt_motivo": "🚨 Describime el inconveniente y en qué predio o sede ocurrió para derivarlo con PRIORIDAD ALTA al responsable del CMS.",
            },
        ],
    },
    {
        "num": "7",
        "id": "MAIN_7",
        "title": "7. Reclamos y sugeren.",
        "full_title": "7. Reclamos, sugerencias y consultas",
        "description": "Presentar o consultar reclamo, sugerencias y consultas",
        "keywords": ["reclamo", "reclamos", "sugerencia", "sugerencias", "queja", "expediente", "urgente"],
        "sector_default": "RECLAMOS",
        "regla_bot": "Registrar número de expediente y sector responsable. Incidentes urgentes se derivan con prioridad alta.",
        "submenus": [
            {
                "num": "1",
                "id": "SUB_7_1",
                "title": "1. Presentar reclamo",
                "full_title": "Presentar un reclamo",
                "description": "Registrar nuevo reclamo y obtener número de expediente",
                "action": "derivar_reclamo",
                "sector": "RECLAMOS",
                "prompt_motivo": "Detallame tu reclamo (si es urgente indicalo en el mensaje) para generar un número de expediente y derivarlo al sector responsable.",
            },
            {
                "num": "2",
                "id": "SUB_7_2",
                "title": "2. Consultar reclamo",
                "full_title": "Consultar un reclamo existente",
                "description": "Consultar estado actual mediante número de expediente",
                "action": "pedir_expediente",
                "sector": "RECLAMOS",
            },
            {
                "num": "3",
                "id": "SUB_7_3",
                "title": "3. Enviar sugerencia",
                "full_title": "Enviar una sugerencia",
                "description": "Compartir una sugerencia para mejorar los servicios del CMS",
                "action": "derivar",
                "sector": "RECLAMOS",
                "prompt_motivo": "Escribí tu sugerencia para registrarla con número de expediente y elevarla al área correspondiente.",
            },
            {
                "num": "4",
                "id": "SUB_7_4",
                "title": "4. Otra consulta",
                "full_title": "Realizar otra consulta",
                "description": "Registrar una consulta general para Atención al Socio",
                "action": "derivar",
                "sector": "ATENCION_SOCIO",
                "prompt_motivo": "Escribí tu consulta y la derivaremos al área correspondiente.",
            },
        ],
    },
    {
        "num": "8",
        "id": "MAIN_8",
        "title": "8. Atención al Socio",
        "full_title": "8. Hablar con Atención al Socio",
        "description": "Hablar con un operador o dejar una consulta",
        "keywords": ["humano", "operador", "atencion", "atención", "persona", "asesor", "hablar"],
        "sector_default": "ATENCION_SOCIO",
        "regla_bot": "Informar los horarios efectivamente definidos y registrar el motivo, evitando que el socio repita sus datos.",
        "submenus": [
            {
                "num": "1",
                "id": "SUB_8_1",
                "title": "1. Hablar con operador",
                "full_title": "Solicitar atención de un operador",
                "description": "Solicitar atención humana directa en horario vigente",
                "action": "derivar_atencion_humana",
                "sector": "ATENCION_SOCIO",
                "prompt_motivo": "Indicame brevemente el motivo de tu consulta para que el operador te atienda directamente sin pedirte nuevamente tus datos.",
            },
            {
                "num": "2",
                "id": "SUB_8_2",
                "title": "2. Dejar consulta",
                "full_title": "Dejar una consulta para respuesta posterior",
                "description": "Dejar tu consulta registrada para seguimiento posterior",
                "action": "derivar_atencion_humana",
                "sector": "ATENCION_SOCIO",
                "prompt_motivo": "Dejame escrita tu consulta detallada. La registraremos con expediente para que Atención al Socio te responda.",
            },
            {
                "num": "3",
                "id": "SUB_8_3",
                "title": "3. Menú principal",
                "full_title": "Volver al menú principal",
                "description": "Regresar al menú general de 8 opciones",
                "action": "volver_menu",
                "sector": "ATENCION_SOCIO",
            },
        ],
    },
]

# Palabras excluidas del menú 4 (Beneficios) según regla expresa del PDF
BENEFICIOS_EXCLUSIONES_KEYWORDS = [
    "swiss medical",
    "swiss",
    "incorporacion de familiar",
    "incorporación de familiar",
    "incorporar familiar",
    "baja de familiar",
    "agregar familiar",
    "sumar familiar",
    "dar de baja familiar",
]

# Palabras que disparan Prioridad Alta automática
URGENCIA_KEYWORDS = [
    "urgente",
    "urgencia",
    "emergencia",
    "incidente",
    "accidente",
    "corte de luz",
    "inundacion",
    "inundación",
    "grave",
    "inmediato",
]


def validar_limites_meta() -> list[str]:
    """Audita que todo el catálogo cumpla estrictamente los límites de Meta."""
    errores = []
    if len(MENU_PRINCIPAL) > 10:
        errores.append(f"Menú principal supera 10 filas ({len(MENU_PRINCIPAL)})")

    for opcion in MENU_PRINCIPAL:
        if len(opcion["title"]) > MAX_LIST_ROW_TITLE:
            errores.append(f"{opcion['id']} título '{opcion['title']}' supera {MAX_LIST_ROW_TITLE} chars")
        if len(opcion["description"]) > MAX_LIST_ROW_DESC:
            errores.append(f"{opcion['id']} descripción supera {MAX_LIST_ROW_DESC} chars")
        if len(opcion["submenus"]) > 10:
            errores.append(f"{opcion['id']} tiene más de 10 subopciones")
        for sub in opcion["submenus"]:
            if len(sub["title"]) > MAX_LIST_ROW_TITLE:
                errores.append(f"{sub['id']} título '{sub['title']}' supera {MAX_LIST_ROW_TITLE} chars")
            if len(sub["description"]) > MAX_LIST_ROW_DESC:
                errores.append(f"{sub['id']} descripción supera {MAX_LIST_ROW_DESC} chars")
    return errores


def obtener_opcion_principal(clave: str) -> dict | None:
    limpio = (clave or "").strip().lower()
    for op in MENU_PRINCIPAL:
        if limpio in (op["num"], op["id"].lower(), op["title"].lower(), op["full_title"].lower()):
            return op
    for op in MENU_PRINCIPAL:
        for kw in op.get("keywords", []):
            if kw in limpio:
                return op
    return None


def obtener_subopcion(opcion_principal: dict, clave: str) -> dict | None:
    limpio = (clave or "").strip().lower()
    for sub in opcion_principal["submenus"]:
        if limpio in (sub["num"], sub["id"].lower(), sub["title"].lower(), sub["full_title"].lower()):
            return sub
    return None
