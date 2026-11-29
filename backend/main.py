"""API REST de INE-DataHub con FastAPI y consultor Text-to-SQL de solo lectura."""

from __future__ import annotations

import io
import os
import re
from typing import Any

import psycopg
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware

from etl.cargar_indicadores import (
    normalizar_texto,
    parsear_cuadro_excel_en_memoria,
)

from .auth import autenticar_admin, verificar_admin
from .db import (
    check_database_connection,
    execute_readonly_query,
    get_admin_connection,
)
from .llm_adapter import (
    LLMAdapter,
    LLMProviderError,
    SQLSecurityError,
    get_llm_adapter,
    validar_pregunta_segura,
    validar_sql_seguro,
)
from .schemas import (
    AdminLoginRequest,
    AdminLoginResponse,
    AskRequest,
    AskResponse,
    DepartamentoOut,
    FuenteOut,
    HealthResponse,
    IndicadorOut,
    IngestaConfirmResponse,
    IngestaMuestraRow,
    IngestaPreviewResponse,
)

app = FastAPI(
    title="INE-DataHub API",
    description=(
        "Plataforma Analítica y Consultor IA de Datos Oficiales del "
        "Instituto Nacional de Estadística (INE) de Guatemala."
    ),
    version="0.1.0",
)

# Configuración de CORS para el frontend en Vite/React
cors_origins_env = os.getenv("CORS_ORIGINS", "http://localhost:5173")
allowed_origins = [origin.strip() for origin in cors_origins_env.split(",") if origin.strip()]
if "http://localhost:5173" not in allowed_origins:
    allowed_origins.append("http://localhost:5173")

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _normalizar_depto_cod(depto_cod: str) -> str:
    """Normaliza códigos de departamento de Guatemala al estándar INE de 2 dígitos ('01'-'22')."""
    codigo = depto_cod.strip()
    if codigo.isdigit():
        return codigo.zfill(2)
    return codigo


def _formatear_fuente_oficial(dominio: str, archivo_origen: str, cuadro: str) -> str:
    """Construye una cita oficial legible a partir de los metadatos de meta_fuentes."""
    return f"INE Guatemala — {dominio} | {archivo_origen} ({cuadro})"


def _resolver_fuente_oficial_para_sql(sql_seguro: str) -> str:
    """Obtiene la cita oficial trazable desde meta_fuentes según el contenido del SQL ejecutado."""
    sql_lower = sql_seguro.lower()
    try:
        fuentes = execute_readonly_query(
            """
            SELECT DISTINCT m.dominio, m.archivo_origen, m.cuadro, f.indicador
            FROM meta_fuentes m
            LEFT JOIN fact_indicadores_depto f ON f.fuente_id = m.id
            ORDER BY m.dominio, m.cuadro;
            """
        )
    except psycopg.Error:
        return "INE Guatemala — Base de datos oficial INE-DataHub (2021-2025)"

    coincidencias: list[str] = []
    vistas: set[tuple[str, str, str]] = set()
    for fila in fuentes:
        indicador = str(fila.get("indicador") or "").lower()
        dominio = str(fila.get("dominio") or "")
        archivo = str(fila.get("archivo_origen") or "")
        cuadro = str(fila.get("cuadro") or "")
        clave = (dominio, archivo, cuadro)

        if indicador and indicador in sql_lower and clave not in vistas:
            vistas.add(clave)
            coincidencias.append(_formatear_fuente_oficial(dominio, archivo, cuadro))

    if coincidencias:
        return "; ".join(coincidencias)

    return "INE Guatemala — Estadísticas Vitales y Hechos de Tránsito (2021-2025)"


@app.get("/health", response_model=HealthResponse, tags=["Sistema"])
def health_check() -> HealthResponse:
    """Verifica conexión activa a PostgreSQL usando el rol de solo lectura."""
    try:
        if check_database_connection():
            return HealthResponse(status="ok", database="connected")
    except psycopg.Error as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Error de conexión con PostgreSQL: {exc}",
        ) from exc

    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="No se pudo verificar la conexión a PostgreSQL.",
    )


@app.get("/api/departamentos", response_model=list[DepartamentoOut], tags=["Catálogos"])
def listar_departamentos() -> list[DepartamentoOut]:
    """Lista los 22 departamentos oficiales de Guatemala ordenados por `depto_cod`."""
    try:
        rows = execute_readonly_query(
            """
            SELECT depto_cod, nombre
            FROM dim_departamentos
            ORDER BY depto_cod ASC;
            """
        )
        return [DepartamentoOut(**row) for row in rows]
    except psycopg.Error as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al consultar departamentos: {exc}",
        ) from exc


@app.get("/api/fuentes", response_model=list[FuenteOut], tags=["Catálogos"])
def listar_fuentes() -> list[FuenteOut]:
    """Lista todas las fuentes oficiales del INE registradas en `meta_fuentes`."""
    try:
        rows = execute_readonly_query(
            """
            SELECT id, dominio, archivo_origen, cuadro, fecha_carga
            FROM meta_fuentes
            ORDER BY id ASC;
            """
        )
        return [FuenteOut(**row) for row in rows]
    except psycopg.Error as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al consultar fuentes oficiales: {exc}",
        ) from exc


@app.get("/api/indicadores", response_model=list[IndicadorOut], tags=["Indicadores"])
def listar_indicadores(
    indicador: str | None = Query(
        default=None,
        description="Nombre del indicador (ej. tasa_fallecidos_transito_100k).",
    ),
    depto_cod: str | None = Query(
        default=None,
        description="Código oficial del departamento ('01'-'22').",
    ),
    anio: int | None = Query(
        default=None,
        ge=2000,
        le=2100,
        description="Año del indicador (ej. 2025).",
    ),
) -> list[IndicadorOut]:
    """Devuelve indicadores departamentales homologados unidos con departamento y fuente oficial."""
    condiciones: list[str] = []
    parametros: list[Any] = []

    if indicador is not None and indicador.strip():
        condiciones.append("f.indicador = %s")
        parametros.append(indicador.strip())

    if depto_cod is not None and depto_cod.strip():
        condiciones.append("f.depto_cod = %s")
        parametros.append(_normalizar_depto_cod(depto_cod))

    if anio is not None:
        condiciones.append("f.anio = %s")
        parametros.append(anio)

    where_clause = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""

    sql = f"""
        SELECT
            f.id,
            f.depto_cod,
            d.nombre AS departamento,
            f.anio,
            f.indicador,
            f.valor,
            f.unidad,
            f.fuente_id,
            m.dominio,
            m.archivo_origen,
            m.cuadro
        FROM fact_indicadores_depto f
        INNER JOIN dim_departamentos d ON d.depto_cod = f.depto_cod
        INNER JOIN meta_fuentes m ON m.id = f.fuente_id
        {where_clause}
        ORDER BY f.anio ASC, f.depto_cod ASC, f.indicador ASC;
    """

    try:
        rows = execute_readonly_query(sql, tuple(parametros) if parametros else None)
    except psycopg.Error as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al consultar indicadores: {exc}",
        ) from exc

    resultado: list[IndicadorOut] = []
    for row in rows:
        row["fuente_oficial"] = _formatear_fuente_oficial(
            dominio=str(row["dominio"]),
            archivo_origen=str(row["archivo_origen"]),
            cuadro=str(row["cuadro"]),
        )
        resultado.append(IndicadorOut(**row))

    return resultado


@app.post("/api/ask", response_model=AskResponse, tags=["Consultor IA"])
def consultar_text_to_sql(
    payload: AskRequest,
    adapter: LLMAdapter = Depends(get_llm_adapter),
) -> AskResponse:
    """Convierte una pregunta en SQL seguro (solo SELECT), lo ejecuta con `ine_readonly` y cita la fuente."""
    try:
        pregunta_segura = validar_pregunta_segura(payload.pregunta)
    except SQLSecurityError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    try:
        sql_crudo = adapter.generar_sql(pregunta_segura)
    except LLMProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    try:
        sql_seguro = validar_sql_seguro(sql_crudo)
    except SQLSecurityError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    try:
        resultados = execute_readonly_query(sql_seguro)
    except psycopg.Error as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Error al ejecutar la consulta SQL generada: {exc}",
        ) from exc

    fuente_oficial = _resolver_fuente_oficial_para_sql(sql_seguro)

    return AskResponse(
        pregunta=pregunta_segura,
        sql_generado=sql_seguro,
        resultados=resultados,
        fuente_oficial=fuente_oficial,
    )


MAX_EXCEL_UPLOAD_BYTES = 25 * 1024 * 1024  # 25 MB
_SNAKE_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,149}$")
_DOMINIO_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,49}$")


def _validar_metadatos_ingesta(
    archivo: UploadFile,
    hoja: str,
    indicador: str,
    dominio: str,
    unidad: str,
    nombre_legible_fuente: str,
) -> tuple[bytes, str, str, str, str, str, str]:
    """Valida archivo .xlsx y metadatos antes de parsear en memoria."""
    archivo_nombre = (archivo.filename or "").strip()
    if not archivo_nombre.lower().endswith(".xlsx"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Solo se admiten archivos Excel con extensión .xlsx.",
        )

    contenido = archivo.file.read(MAX_EXCEL_UPLOAD_BYTES + 1)
    if not contenido:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El archivo Excel enviado está vacío.",
        )
    if len(contenido) > MAX_EXCEL_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="El archivo excede el tamaño máximo permitido (25 MB).",
        )

    hoja_limpia = hoja.strip()
    indicador_limpio = indicador.strip().lower()
    dominio_limpio = dominio.strip().lower()
    unidad_limpia = unidad.strip()
    fuente_limpia = nombre_legible_fuente.strip()

    if not hoja_limpia or len(hoja_limpia) > 100:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El nombre de la hoja del Excel es obligatorio (máximo 100 caracteres).",
        )
    if not _SNAKE_CODE_RE.match(indicador_limpio):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "El código de indicador debe usar formato snake_case "
                "(letras minúsculas, números y guiones bajos, ej. defunciones_total)."
            ),
        )
    if not _DOMINIO_CODE_RE.match(dominio_limpio):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "El dominio debe usar formato snake_case "
                "(ej. vitales, transito, brechas_salud, salud_privada)."
            ),
        )
    if not unidad_limpia or len(unidad_limpia) > 50:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="La unidad de medida es obligatoria (máximo 50 caracteres).",
        )
    if not fuente_limpia or len(fuente_limpia) > 255:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El título legible de la fuente es obligatorio (máximo 255 caracteres).",
        )

    return (
        contenido,
        archivo_nombre,
        hoja_limpia,
        indicador_limpio,
        dominio_limpio,
        unidad_limpia,
        fuente_limpia,
    )


def _preparar_ingesta_excel(
    archivo: UploadFile,
    hoja: str,
    indicador: str,
    dominio: str,
    unidad: str,
    nombre_legible_fuente: str,
) -> tuple[IngestaPreviewResponse, list[tuple[str, int, float]]]:
    """Parsea un Excel del INE en memoria sin escribir en BD y construye el resumen dry-run."""
    (
        contenido,
        archivo_nombre,
        hoja_limpia,
        indicador_limpio,
        dominio_limpio,
        unidad_limpia,
        fuente_limpia,
    ) = _validar_metadatos_ingesta(
        archivo=archivo,
        hoja=hoja,
        indicador=indicador,
        dominio=dominio,
        unidad=unidad,
        nombre_legible_fuente=nombre_legible_fuente,
    )

    try:
        deptos_rows = execute_readonly_query(
            "SELECT depto_cod, nombre FROM dim_departamentos ORDER BY depto_cod ASC;"
        )
    except psycopg.Error as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al cargar catálogo de departamentos: {exc}",
        ) from exc

    mapa_deptos = {
        normalizar_texto(str(row["nombre"])): str(row["depto_cod"])
        for row in deptos_rows
    }
    mapa_nombres = {
        str(row["depto_cod"]): str(row["nombre"])
        for row in deptos_rows
    }
    total_oficial = len(mapa_nombres) or 22

    try:
        registros_crudos = parsear_cuadro_excel_en_memoria(
            io.BytesIO(contenido),
            hoja=hoja_limpia,
            mapa_deptos=mapa_deptos,
            nombre_archivo=archivo_nombre,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    if not registros_crudos:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"No se detectaron registros numéricos válidos por departamento "
                f"en {archivo_nombre} [{hoja_limpia}]."
            ),
        )

    # Deduplicar por (depto_cod, anio) conservando el orden de aparición y el último valor
    advertencias: list[str] = []
    dedup_map: dict[tuple[str, int], float] = {}
    duplicados = 0
    for depto_cod, anio, valor in registros_crudos:
        clave = (depto_cod, anio)
        if clave in dedup_map:
            duplicados += 1
        dedup_map[clave] = valor

    if duplicados > 0:
        advertencias.append(
            f"Se detectaron {duplicados} fila(s) duplicadas para el mismo departamento y año; "
            "se conservará el último valor leído."
        )

    registros = [(cod, anio, val) for (cod, anio), val in dedup_map.items()]
    anios_detectados = sorted({anio for _, anio, _ in registros})
    deptos_presentes = {cod for cod, _, _ in registros}
    departamentos_faltantes = [
        mapa_nombres[cod]
        for cod in sorted(mapa_nombres)
        if cod not in deptos_presentes
    ]

    if departamentos_faltantes:
        advertencias.append(
            f"Cobertura territorial incompleta: faltan {len(departamentos_faltantes)} de "
            f"{total_oficial} departamentos ({', '.join(departamentos_faltantes)})."
        )

    # Verificar cobertura por año individual si algún año está incompleto
    for anio in anios_detectados:
        deptos_anio = {cod for cod, a, _ in registros if a == anio}
        if len(deptos_anio) < len(deptos_presentes):
            advertencias.append(
                f"El año {anio} tiene cobertura parcial ({len(deptos_anio)}/{total_oficial} departamentos)."
            )

    muestra = [
        IngestaMuestraRow(
            depto_cod=depto_cod,
            departamento=mapa_nombres.get(depto_cod, depto_cod),
            anio=anio,
            valor=valor,
            unidad=unidad_limpia,
        )
        for depto_cod, anio, valor in registros[:5]
    ]

    preview = IngestaPreviewResponse(
        archivo_nombre=archivo_nombre,
        hoja=hoja_limpia,
        indicador=indicador_limpio,
        dominio=dominio_limpio,
        unidad=unidad_limpia,
        nombre_legible_fuente=fuente_limpia,
        anios_detectados=anios_detectados,
        departamentos_reconocidos=len(deptos_presentes),
        departamentos_totales=total_oficial,
        departamentos_faltantes=departamentos_faltantes,
        total_filas_validas=len(registros),
        muestra=muestra,
        advertencias=advertencias,
    )
    return preview, registros


@app.post("/api/admin/login", response_model=AdminLoginResponse, tags=["Administración"])
def admin_login(payload: AdminLoginRequest) -> AdminLoginResponse:
    """Autentica al administrador contra `.env` y devuelve un Bearer token firmado."""
    access_token, usuario, expires_in = autenticar_admin(
        usuario=payload.usuario,
        password=payload.password,
    )
    return AdminLoginResponse(
        access_token=access_token,
        token_type="bearer",
        usuario=usuario,
        expires_in=expires_in,
    )


@app.post(
    "/api/admin/ingesta/preview",
    response_model=IngestaPreviewResponse,
    tags=["Administración"],
)
def admin_ingesta_preview(
    archivo: UploadFile = File(..., description="Archivo Excel (.xlsx) oficial del INE."),
    hoja: str = Form(..., description="Nombre de la hoja del Excel (ej. Cuadro 1, C1)."),
    indicador: str = Form(..., description="Código snake_case del indicador."),
    dominio: str = Form(..., description="Dominio estadístico (ej. vitales, transito)."),
    unidad: str = Form(..., description="Unidad de medida (ej. casos, tasa_100k, %)."),
    nombre_legible_fuente: str = Form(
        ..., description="Título editorial legible de la fuente oficial del INE."
    ),
    _admin_user: str = Depends(verificar_admin),
) -> IngestaPreviewResponse:
    """Ejecuta un dry-run en memoria de un cuadro .xlsx del INE sin modificar la BD."""
    preview, _ = _preparar_ingesta_excel(
        archivo=archivo,
        hoja=hoja,
        indicador=indicador,
        dominio=dominio,
        unidad=unidad,
        nombre_legible_fuente=nombre_legible_fuente,
    )
    return preview


@app.post(
    "/api/admin/ingesta/confirm",
    response_model=IngestaConfirmResponse,
    tags=["Administración"],
)
def admin_ingesta_confirm(
    archivo: UploadFile = File(..., description="Archivo Excel (.xlsx) oficial del INE."),
    hoja: str = Form(..., description="Nombre de la hoja del Excel (ej. Cuadro 1, C1)."),
    indicador: str = Form(..., description="Código snake_case del indicador."),
    dominio: str = Form(..., description="Dominio estadístico (ej. vitales, transito)."),
    unidad: str = Form(..., description="Unidad de medida (ej. casos, tasa_100k, %)."),
    nombre_legible_fuente: str = Form(
        ..., description="Título editorial legible de la fuente oficial del INE."
    ),
    _admin_user: str = Depends(verificar_admin),
) -> IngestaConfirmResponse:
    """Ejecuta carga idempotente (`ON CONFLICT DO UPDATE`) usando el rol `ine_admin`."""
    preview, registros = _preparar_ingesta_excel(
        archivo=archivo,
        hoja=hoja,
        indicador=indicador,
        dominio=dominio,
        unidad=unidad,
        nombre_legible_fuente=nombre_legible_fuente,
    )

    try:
        with get_admin_connection() as conn:
            with conn.cursor() as cur:
                # Garantizar índice único natural para UPSERT idempotente
                cur.execute(
                    """
                    CREATE UNIQUE INDEX IF NOT EXISTS uq_fact_indicadores_depto_key
                    ON fact_indicadores_depto (depto_cod, anio, indicador);
                    """
                )

                # Registrar o actualizar trazabilidad en meta_fuentes
                cur.execute(
                    """
                    SELECT id
                    FROM meta_fuentes
                    WHERE dominio = %s AND archivo_origen = %s AND cuadro = %s
                    ORDER BY id DESC
                    LIMIT 1;
                    """,
                    (preview.dominio, preview.nombre_legible_fuente, preview.hoja),
                )
                existente = cur.fetchone()
                if existente:
                    cur.execute(
                        """
                        UPDATE meta_fuentes
                        SET fecha_carga = CURRENT_TIMESTAMP
                        WHERE id = %s
                        RETURNING id;
                        """,
                        (existente["id"],),
                    )
                else:
                    cur.execute(
                        """
                        INSERT INTO meta_fuentes (dominio, archivo_origen, cuadro)
                        VALUES (%s, %s, %s)
                        RETURNING id;
                        """,
                        (preview.dominio, preview.nombre_legible_fuente, preview.hoja),
                    )
                fuente_row = cur.fetchone()
                if not fuente_row:
                    raise RuntimeError("No se pudo registrar el origen en meta_fuentes.")
                fuente_id = int(fuente_row["id"])

                filas_insertadas = 0
                filas_actualizadas = 0
                for depto_cod, anio, valor in registros:
                    cur.execute(
                        """
                        INSERT INTO fact_indicadores_depto (
                            fuente_id, depto_cod, anio, indicador, valor, unidad
                        )
                        VALUES (%s, %s, %s, %s, %s, %s)
                        ON CONFLICT (depto_cod, anio, indicador)
                        DO UPDATE SET
                            valor = EXCLUDED.valor,
                            unidad = EXCLUDED.unidad,
                            fuente_id = EXCLUDED.fuente_id
                        RETURNING (xmax = 0) AS insertado;
                        """,
                        (
                            fuente_id,
                            depto_cod,
                            anio,
                            preview.indicador,
                            valor,
                            preview.unidad,
                        ),
                    )
                    res_row = cur.fetchone()
                    if res_row and res_row.get("insertado"):
                        filas_insertadas += 1
                    else:
                        filas_actualizadas += 1
    except psycopg.Error as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Error al escribir indicadores en PostgreSQL con rol ine_admin: {exc}",
        ) from exc

    return IngestaConfirmResponse(
        status="ok",
        fuente_id=fuente_id,
        indicador=preview.indicador,
        dominio=preview.dominio,
        archivo_origen=preview.nombre_legible_fuente,
        cuadro=preview.hoja,
        anios_cargados=preview.anios_detectados,
        departamentos_reconocidos=preview.departamentos_reconocidos,
        filas_procesadas=len(registros),
        filas_insertadas=filas_insertadas,
        filas_actualizadas=filas_actualizadas,
        advertencias=preview.advertencias,
    )
