"""Esquemas Pydantic para solicitudes y respuestas de la API INE-DataHub."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator


class HealthResponse(BaseModel):
    """Respuesta del endpoint de salud del servicio y base de datos."""

    status: str = Field(..., examples=["ok"])
    database: str = Field(..., examples=["connected"])


class DepartamentoOut(BaseModel):
    """Representación oficial de un departamento de Guatemala (código 01-22)."""

    depto_cod: str = Field(..., description="Código INE normalizado a 2 dígitos ('01'-'22').")
    nombre: str = Field(..., description="Nombre oficial del departamento.")


class FuenteOut(BaseModel):
    """Metadatos de trazabilidad de una fuente oficial del INE cargada en BD."""

    id: int
    dominio: str
    archivo_origen: str
    cuadro: str
    fecha_carga: datetime


class IndicadorOut(BaseModel):
    """Registro homologado de un indicador anual por departamento con su fuente oficial."""

    id: int
    depto_cod: str = Field(..., description="Código INE del departamento ('01'-'22').")
    departamento: str = Field(..., description="Nombre oficial del departamento.")
    anio: int = Field(..., description="Año del registro estadístico.")
    indicador: str = Field(..., description="Identificador normalizado del indicador.")
    valor: float = Field(..., description="Valor numérico del indicador.")
    unidad: str = Field(..., description="Unidad de medida (ej. 'casos', 'tasa_100k').")
    fuente_id: int
    dominio: str
    archivo_origen: str
    cuadro: str
    fuente_oficial: str = Field(..., description="Cita oficial trazable del cuadro INE.")


class AskRequest(BaseModel):
    """Solicitud en lenguaje natural para el consultor Text-to-SQL."""

    pregunta: str = Field(
        ...,
        min_length=3,
        max_length=1000,
        description="Pregunta analítica en lenguaje natural sobre los datos del INE.",
    )

    @field_validator("pregunta")
    @classmethod
    def validar_pregunta_no_vacia(cls, value: str) -> str:
        texto = value.strip()
        if len(texto) < 3:
            raise ValueError("La pregunta debe tener al menos 3 caracteres.")
        return texto


class AskResponse(BaseModel):
    """Respuesta estructurada del consultor Text-to-SQL de solo lectura."""

    pregunta: str
    sql_generado: str
    resultados: list[dict[str, Any]]
    fuente_oficial: str


class AdminLoginRequest(BaseModel):
    """Credenciales para autenticación administrativa de ingesta."""

    usuario: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=1, max_length=256)

    @field_validator("usuario")
    @classmethod
    def validar_usuario_no_vacio(cls, value: str) -> str:
        limpio = value.strip()
        if not limpio:
            raise ValueError("El usuario no puede estar vacío.")
        return limpio


class AdminLoginResponse(BaseModel):
    """Respuesta de inicio de sesión administrativo con token Bearer firmado."""

    access_token: str
    token_type: str = Field(default="bearer")
    usuario: str
    expires_in: int = Field(..., description="Vigencia del token en segundos.")


class IngestaMuestraRow(BaseModel):
    """Fila de muestra devuelta en la vista previa (dry-run) de ingesta."""

    depto_cod: str
    departamento: str
    anio: int
    valor: float
    unidad: str


class IngestaPreviewResponse(BaseModel):
    """Resultado de validación en memoria (dry-run) sin escritura en PostgreSQL."""

    archivo_nombre: str
    hoja: str
    indicador: str
    dominio: str
    unidad: str
    nombre_legible_fuente: str
    anios_detectados: list[int]
    departamentos_reconocidos: int
    departamentos_totales: int = 22
    departamentos_faltantes: list[str]
    total_filas_validas: int
    muestra: list[IngestaMuestraRow]
    advertencias: list[str]


class IngestaConfirmResponse(BaseModel):
    """Resumen de la carga idempotente ejecutada mediante el rol `ine_admin`."""

    status: str = Field(default="ok")
    fuente_id: int
    indicador: str
    dominio: str
    archivo_origen: str
    cuadro: str
    anios_cargados: list[int]
    departamentos_reconocidos: int
    filas_procesadas: int
    filas_insertadas: int
    filas_actualizadas: int
    advertencias: list[str]
