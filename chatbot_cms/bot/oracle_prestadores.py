"""
Conector de solo lectura hacia el padrón oficial de prestadores en Oracle (PRESTADOR + EST_SOCIO).

Columnas de PRESTADOR:
- NNRODOC   (DNI)
- NNRO_PRE  (Matrícula Profesional)
- CAPELLIDO (Apellido)
- CNOMBRES  (Nombres)
- NESTADO   (Código de estado -> FK a EST_SOCIO)
- EMAIL     (Correo electrónico)
- CTEL_TRE  (Teléfono móvil)

Tabla de estados (auto-detectada en Oracle):
- EST_SOCIO / ESTA_SOCIO: columna clave (NESTAOD / NESTADO) y descripción (CREFEST).
"""

import logging
import re
from django.db import connection

from bot.models import Socio

logger = logging.getLogger("bot.oracle_prestadores")

_ORACLE_META_CACHE: dict | None = None


def _normalizar_telefono_ar(tel: str | None) -> str:
    digs = re.sub(r"\D+", "", str(tel or ""))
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
    return str(tel or "").strip()


def _mapear_estado_afiliacion(crefest: str | None) -> str:
    txt = (crefest or "").upper()
    if "BAJA" in txt or "INACT" in txt or "FALLE" in txt:
        return "BAJA"
    if "SUSP" in txt or "INHABIL" in txt:
        return "SUSPENDIDO"
    if "PEND" in txt or "TRAM" in txt or "PROVIS" in txt:
        return "PENDIENTE"
    return "ACTIVO"


def _detectar_esquema_prestador() -> dict:
    """
    Detecta una sola vez por proceso si existe la tabla PRESTADOR en Oracle
    y cuál es el nombre exacto de la tabla de estados (EST_SOCIO vs ESTA_SOCIO)
    y su columna clave (NESTAOD vs NESTADO).
    """
    global _ORACLE_META_CACHE
    if _ORACLE_META_CACHE is not None:
        return _ORACLE_META_CACHE

    if connection.vendor != "oracle":
        _ORACLE_META_CACHE = {"disponible": False}
        return _ORACLE_META_CACHE

    try:
        with connection.cursor() as cur:
            # Verificar existencia de PRESTADOR en el esquema activo o accesible
            cur.execute(
                """
                SELECT COUNT(*) FROM all_tables
                WHERE table_name = 'PRESTADOR'
                """
            )
            tiene_prestador = (cur.fetchone()[0] or 0) > 0
            if not tiene_prestador:
                # También chequear vistas/sinónimos
                cur.execute(
                    """
                    SELECT COUNT(*) FROM all_views
                    WHERE view_name = 'PRESTADOR'
                    """
                )
                tiene_prestador = (cur.fetchone()[0] or 0) > 0

            if not tiene_prestador:
                logger.warning("Tabla/vista PRESTADOR no encontrada en Oracle; usando BOT_SOCIO.")
                _ORACLE_META_CACHE = {"disponible": False}
                return _ORACLE_META_CACHE

            # Detectar tabla de estado de socio (EST_SOCIO o ESTA_SOCIO) y columnas
            est_table = None
            est_key_col = None
            est_desc_col = None

            for candidata in ("EST_SOCIO", "ESTA_SOCIO"):
                cur.execute(
                    """
                    SELECT column_name FROM all_tab_columns
                    WHERE table_name = %s
                    """,
                    [candidata],
                )
                cols = {row[0].upper() for row in cur.fetchall()}
                if cols:
                    est_table = candidata
                    if "NESTAOD" in cols:
                        est_key_col = "NESTAOD"
                    elif "NESTADO" in cols:
                        est_key_col = "NESTADO"
                    if "CREFEST" in cols:
                        est_desc_col = "CREFEST"
                    break

            _ORACLE_META_CACHE = {
                "disponible": True,
                "est_table": est_table,
                "est_key_col": est_key_col,
                "est_desc_col": est_desc_col,
            }
            logger.info(
                "Integración Oracle PRESTADOR activa (estado=%s, key=%s, desc=%s)",
                est_table,
                est_key_col,
                est_desc_col,
            )
            return _ORACLE_META_CACHE
    except Exception as exc:
        logger.exception("Error inspeccionando PRESTADOR en Oracle: %s", exc)
        _ORACLE_META_CACHE = {"disponible": False}
        return _ORACLE_META_CACHE


def _construir_select_prestador(meta: dict) -> str:
    if meta.get("est_table") and meta.get("est_key_col") and meta.get("est_desc_col"):
        join_sql = (
            f"LEFT JOIN {meta['est_table']} e ON e.{meta['est_key_col']} = p.NESTADO"
        )
        desc_expr = f"e.{meta['est_desc_col']}"
    else:
        join_sql = ""
        desc_expr = "TO_CHAR(p.NESTADO)"

    return f"""
        SELECT
            TRIM(TO_CHAR(p.NNRODOC)) AS dni,
            TRIM(TO_CHAR(p.NNRO_PRE)) AS matricula,
            TRIM(NVL(p.CAPELLIDO, '')) AS apellido,
            TRIM(NVL(p.CNOMBRES, '')) AS nombres,
            TRIM(TO_CHAR(p.NESTADO)) AS nestado,
            TRIM(NVL({desc_expr}, TO_CHAR(p.NESTADO))) AS crefest,
            TRIM(NVL(p.EMAIL, '')) AS email,
            TRIM(NVL(TO_CHAR(p.CTEL_TRE), '')) AS telefono
        FROM PRESTADOR p
        {join_sql}
    """


def sincronizar_fila_prestador_en_socio(fila: dict) -> Socio:
    """
    Convierte una fila de PRESTADOR en un registro sincronizado de BOT_SOCIO
    para mantener las relaciones FK (conversaciones, tickets, encuestas) íntegras.
    """
    dni = re.sub(r"\D+", "", str(fila.get("dni") or ""))
    matricula = re.sub(r"\D+", "", str(fila.get("matricula") or ""))
    apellido = (fila.get("apellido") or "").strip()
    nombres = (fila.get("nombres") or "").strip()
    nombre_completo = f"{apellido} {nombres}".strip() or f"Socio MP {matricula}"
    crefest = (fila.get("crefest") or "").strip()
    estado_afiliacion = _mapear_estado_afiliacion(crefest)
    email = (fila.get("email") or "").strip()[:254]
    tel_orig = (fila.get("telefono") or "").strip()[:40]
    tel_norm = _normalizar_telefono_ar(tel_orig)[:25]

    defaults = {
        "matricula": matricula,
        "nombre_completo": nombre_completo[:160],
        "email": email,
        "telefono_original": tel_orig,
        "telefono_normalizado": tel_norm,
        "estado_afiliacion": estado_afiliacion,
        "categoria": (crefest or "Socio CMS")[:60],
    }

    # Si ya existe un Socio con misma matrícula pero distinto DNI, evitar choque de UNIQUE
    existente_mat = Socio.objects.filter(matricula=matricula).exclude(dni=dni).first()
    if existente_mat:
        existente_mat.dni = dni
        for k, v in defaults.items():
            setattr(existente_mat, k, v)
        existente_mat.save()
        return existente_mat

    socio, _ = Socio.objects.update_or_create(dni=dni, defaults=defaults)
    return socio


def buscar_prestador_por_dni_matricula(dni: str, matricula: str) -> Socio | None:
    """
    Valida DNI + Matrícula en tiempo real contra PRESTADOR (Oracle).
    Si Oracle no está activo (ej. desarrollo local en SQLite), consulta BOT_SOCIO.
    """
    dni_clean = re.sub(r"\D+", "", dni or "")
    mat_clean = re.sub(r"\D+", "", matricula or "")
    if not dni_clean or not mat_clean:
        return None

    meta = _detectar_esquema_prestador()
    if meta.get("disponible"):
        try:
            sql = (
                _construir_select_prestador(meta)
                + """
                WHERE REGEXP_REPLACE(TRIM(TO_CHAR(p.NNRODOC)), '[^0-9]', '') = %s
                  AND REGEXP_REPLACE(TRIM(TO_CHAR(p.NNRO_PRE)), '[^0-9]', '') = %s
                FETCH FIRST 1 ROWS ONLY
                """
            )
            with connection.cursor() as cur:
                cur.execute(sql, [dni_clean, mat_clean])
                row = cur.fetchone()
            if row:
                fila = {
                    "dni": row[0],
                    "matricula": row[1],
                    "apellido": row[2],
                    "nombres": row[3],
                    "nestado": row[4],
                    "crefest": row[5],
                    "email": row[6],
                    "telefono": row[7],
                }
                return sincronizar_fila_prestador_en_socio(fila)
            # Si Oracle PRESTADOR está activo y no figura, devolver None (salvo que exista manualmente en BOT_SOCIO)
            return Socio.objects.filter(dni=dni_clean, matricula=mat_clean).first()
        except Exception as exc:
            logger.exception("Error consultando PRESTADOR en Oracle: %s", exc)

    return Socio.objects.filter(dni=dni_clean, matricula=mat_clean).first()


def listar_prestadores_oracle(busqueda: str = "", limite: int = 100) -> tuple[list[dict], str]:
    """
    Lista prestadores en vivo desde PRESTADOR + EST_SOCIO en Oracle para el panel web.
    Retorna (lista_dicts, fuente_datos).
    """
    meta = _detectar_esquema_prestador()
    if not meta.get("disponible"):
        return [], "BOT_SOCIO"

    try:
        base_sql = _construir_select_prestador(meta)
        params = []
        where_sql = ""
        q = (busqueda or "").strip()
        if q:
            like_q = f"%{q.upper()}%"
            where_sql = """
                WHERE UPPER(NVL(p.CAPELLIDO, '') || ' ' || NVL(p.CNOMBRES, '')) LIKE %s
                   OR TRIM(TO_CHAR(p.NNRODOC)) LIKE %s
                   OR TRIM(TO_CHAR(p.NNRO_PRE)) LIKE %s
                   OR UPPER(NVL(TO_CHAR(p.CTEL_TRE), '')) LIKE %s
            """
            params = [like_q, like_q, like_q, like_q]

        sql = (
            base_sql
            + where_sql
            + " ORDER BY p.CAPELLIDO, p.CNOMBRES FETCH FIRST %s ROWS ONLY"
        )
        params.append(int(limite))

        with connection.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()

        resultados = []
        for idx, r in enumerate(rows, start=1):
            dni_val = re.sub(r"\D+", "", str(r[0] or ""))
            mat_val = re.sub(r"\D+", "", str(r[1] or ""))
            nombre = f"{(r[2] or '').strip()} {(r[3] or '').strip()}".strip()
            crefest = (r[5] or r[4] or "").strip()
            resultados.append(
                {
                    "id": idx,
                    "dni": dni_val,
                    "matricula": mat_val,
                    "nombre_completo": nombre,
                    "email": (r[6] or "").strip(),
                    "telefono_normalizado": _normalizar_telefono_ar(r[7]),
                    "estado_afiliacion": _mapear_estado_afiliacion(crefest),
                    "categoria": crefest or f"Estado {r[4]}",
                    "estado_consentimiento": "ORACLE",
                    "saldo_pendiente": 0.0,
                    "monto_ultima_liquidacion": 0.0,
                    "ultimo_periodo_facturado": "-",
                    "tramite_pendiente": "",
                }
            )
        return resultados, f"ORACLE: PRESTADOR + {meta.get('est_table') or 'NESTADO'}"
    except Exception as exc:
        logger.exception("Error listando PRESTADOR en Oracle: %s", exc)
        return [], "BOT_SOCIO"
