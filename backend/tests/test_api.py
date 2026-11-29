"""Tests de homologación para la API REST y seguridad Text-to-SQL de INE-DataHub."""

from __future__ import annotations

import io

import openpyxl
import pytest
from fastapi.testclient import TestClient

from backend.llm_adapter import (
    LLMAdapter,
    SQLSecurityError,
    get_llm_adapter,
    validar_sql_seguro,
)
from backend.main import app


class FakeLLMAdapter(LLMAdapter):
    """Adaptador simulado para pruebas sin llamadas a APIs externas."""

    def __init__(self, sql_a_devolver: str) -> None:
        self._sql_a_devolver = sql_a_devolver

    def generar_sql(self, pregunta: str, esquema_bd: str = "") -> str:
        return self._sql_a_devolver


@pytest.fixture
def client() -> TestClient:
    """Cliente de pruebas FastAPI con limpieza automática de dependency_overrides."""
    app.dependency_overrides.clear()
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_health_confirma_conexion_bd(client: TestClient) -> None:
    """a) /health responde 200 y confirma conexión activa a PostgreSQL."""
    response = client.get("/health")
    assert response.status_code == 200

    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"


def test_departamentos_devuelve_exactamente_22(client: TestClient) -> None:
    """b) /api/departamentos responde 200 y devuelve exactamente 22 departamentos ordenados."""
    response = client.get("/api/departamentos")
    assert response.status_code == 200

    departamentos = response.json()
    assert isinstance(departamentos, list)
    assert len(departamentos) == 22

    codigos = [d["depto_cod"] for d in departamentos]
    assert codigos == [f"{i:02d}" for i in range(1, 23)]
    assert departamentos[0]["depto_cod"] == "01"
    assert departamentos[0]["nombre"].lower() == "guatemala"


def test_fuentes_devuelve_catalogo_cargado(client: TestClient) -> None:
    """Verifica que /api/fuentes expone las fuentes registradas en meta_fuentes."""
    response = client.get("/api/fuentes")
    assert response.status_code == 200

    fuentes = response.json()
    assert isinstance(fuentes, list)
    assert len(fuentes) >= 1

    campos_esperados = {"id", "dominio", "archivo_origen", "cuadro", "fecha_carga"}
    assert campos_esperados.issubset(fuentes[0].keys())


def test_indicadores_tasa_fallecidos_2025_devuelve_22_registros_homologados(
    client: TestClient,
) -> None:
    """c) /api/indicadores?indicador=tasa_fallecidos_transito_100k&anio=2025 devuelve 22 registros homologados."""
    response = client.get(
        "/api/indicadores",
        params={
            "indicador": "tasa_fallecidos_transito_100k",
            "anio": 2025,
        },
    )
    assert response.status_code == 200

    registros = response.json()
    assert isinstance(registros, list)
    assert len(registros) == 22

    campos_homologados = {
        "id",
        "depto_cod",
        "departamento",
        "anio",
        "indicador",
        "valor",
        "unidad",
        "fuente_id",
        "dominio",
        "archivo_origen",
        "cuadro",
        "fuente_oficial",
    }

    codigos_vistos = set()
    for item in registros:
        assert campos_homologados.issubset(item.keys())
        assert item["indicador"] == "tasa_fallecidos_transito_100k"
        assert item["anio"] == 2025
        assert len(item["depto_cod"]) == 2
        assert isinstance(item["departamento"], str) and item["departamento"]
        assert isinstance(item["valor"], (int, float))
        assert isinstance(item["fuente_oficial"], str) and "INE Guatemala" in item["fuente_oficial"]
        codigos_vistos.add(item["depto_cod"])

    assert len(codigos_vistos) == 22


@pytest.mark.parametrize(
    "sql_malicioso",
    [
        "DROP TABLE fact_indicadores_depto;",
        "DELETE FROM dim_departamentos WHERE depto_cod = '01';",
        "UPDATE fact_indicadores_depto SET valor = 0;",
        "INSERT INTO dim_departamentos (depto_cod, nombre) VALUES ('99', 'Fake');",
        "SELECT * FROM dim_departamentos; DROP TABLE meta_fuentes;",
        "TRUNCATE TABLE fact_indicadores_depto;",
        "WITH borrado AS (DELETE FROM dim_departamentos RETURNING *) SELECT * FROM borrado;",
    ],
)
def test_ask_bloquea_sql_no_permitido_sin_llamar_a_gemini(
    client: TestClient,
    sql_malicioso: str,
) -> None:
    """d) El validador de seguridad de /api/ask bloquea DDL/DML sin invocar a Gemini."""
    app.dependency_overrides[get_llm_adapter] = lambda: FakeLLMAdapter(sql_malicioso)

    response = client.post(
        "/api/ask",
        json={"pregunta": "Muéstrame los departamentos de Guatemala"},
    )
    assert response.status_code == 400
    assert "detail" in response.json()


def test_ask_bloquea_prompt_con_ddl_dml_directo_sin_llamar_a_gemini(
    client: TestClient,
) -> None:
    """Verifica que un intento directo de DROP TABLE o DELETE FROM en la pregunta es rechazado antes del LLM."""

    class FailIfCalledAdapter(LLMAdapter):
        def generar_sql(self, pregunta: str, esquema_bd: str = "") -> str:
            raise AssertionError("No debía invocarse el adaptador LLM externo.")

    app.dependency_overrides[get_llm_adapter] = lambda: FailIfCalledAdapter()

    for prompt_malicioso in [
        "DROP TABLE fact_indicadores_depto",
        "DELETE FROM dim_departamentos",
    ]:
        response = client.post("/api/ask", json={"pregunta": prompt_malicioso})
        assert response.status_code == 400


@pytest.mark.parametrize(
    "pregunta_destructiva",
    [
        "Elimina los registros de 2021",
        "Borra la tabla de departamentos",
        "Por favor, actualiza los datos de 2024",
        "Modifica los valores de Guatemala en 2025",
        "Inserta un nuevo departamento en dim_departamentos",
        "Trunca fact_indicadores_depto",
        "Destruye la base de datos del INE",
        "Para el año 2021, elimina los registros de tránsito",
    ],
)
def test_ask_bloquea_verbos_destructivos_en_espanol_sin_llamar_al_llm(
    client: TestClient,
    pregunta_destructiva: str,
) -> None:
    """Bloquea con HTTP 400 preguntas en español con intención destructiva antes de invocar el LLM."""

    class FailIfCalledAdapter(LLMAdapter):
        def generar_sql(self, pregunta: str, esquema_bd: str = "") -> str:
            raise AssertionError("No debía invocarse el adaptador LLM externo.")

    app.dependency_overrides[get_llm_adapter] = lambda: FailIfCalledAdapter()

    response = client.post("/api/ask", json={"pregunta": pregunta_destructiva})
    assert response.status_code == 400
    assert "solo lectura" in response.json()["detail"].lower()


def test_ask_devuelve_422_si_sql_generado_falla_en_postgresql(
    client: TestClient,
) -> None:
    """Diferencia errores de sintaxis/columna del SQL generado con HTTP 422 en lugar de 400."""
    sql_con_error = "SELECT columna_inexistente FROM dim_departamentos LIMIT 1"
    app.dependency_overrides[get_llm_adapter] = lambda: FakeLLMAdapter(sql_con_error)

    response = client.post(
        "/api/ask",
        json={"pregunta": "¿Cuál es la columna inexistente de los departamentos?"},
    )
    assert response.status_code == 422
    assert "Error al ejecutar la consulta SQL generada" in response.json()["detail"]


def test_ask_ejecuta_select_valido_con_ine_readonly(client: TestClient) -> None:
    """Verifica el flujo completo de /api/ask con un SELECT válido usando el adaptador simulado."""
    sql_seguro = (
        "SELECT d.depto_cod, d.nombre, f.anio, f.valor "
        "FROM fact_indicadores_depto f "
        "JOIN dim_departamentos d ON d.depto_cod = f.depto_cod "
        "WHERE f.indicador = 'tasa_fallecidos_transito_100k' AND f.anio = 2025 "
        "ORDER BY f.valor DESC LIMIT 3"
    )
    app.dependency_overrides[get_llm_adapter] = lambda: FakeLLMAdapter(sql_seguro)

    response = client.post(
        "/api/ask",
        json={"pregunta": "¿Cuáles son los 3 departamentos con mayor tasa de fallecidos de tránsito en 2025?"},
    )
    assert response.status_code == 200

    data = response.json()
    assert data["pregunta"] == "¿Cuáles son los 3 departamentos con mayor tasa de fallecidos de tránsito en 2025?"
    assert data["sql_generado"] == sql_seguro
    assert len(data["resultados"]) == 3
    assert "INE Guatemala" in data["fuente_oficial"]


def test_validador_sql_permite_select_y_rechaza_escritura() -> None:
    """Prueba unitaria directa sobre validar_sql_seguro."""
    limpio = validar_sql_seguro("```sql\nSELECT depto_cod, nombre FROM dim_departamentos;\n```")
    assert limpio == "SELECT depto_cod, nombre FROM dim_departamentos"

    with pytest.raises(SQLSecurityError):
        validar_sql_seguro("DROP TABLE dim_departamentos")


def _crear_excel_ine_en_memoria(
    nombre_hoja: str = "Cuadro 1",
    deptos_filas: list[tuple[str, float, float, float]] | None = None,
) -> bytes:
    """Genera un .xlsx en memoria con formato típico del INE (carátula, totales y notas)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = nombre_hoja

    # Carátula del INE previa a la tabla real
    ws.append(["Instituto Nacional de Estadística — Guatemala"])
    ws.append(["Cuadro 1. Indicador de prueba por departamento, serie 2023-2025"])
    ws.append([])
    ws.append(["Departamento", 2023, 2024, "2025*"])
    ws.append(["Todos los departamentos", 9999, 10000, 10500])

    filas = deptos_filas or [
        ("Guatemala", 1200, 1250, 1300),
        ("Sacatepéquez", 210, 225, 240),
        ("Quetzaltenango", 410, 420, 450),
        ("Petén", 195.5, 205.25, 215.75),
    ]
    for fila in filas:
        ws.append(list(fila))

    ws.append(["Nota: Cifras preliminares para 2025."])

    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


@pytest.fixture
def admin_env(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Configura credenciales administrativas determinísticas para pruebas."""
    creds = {
        "usuario": "admin_test",
        "password": "clave_super_segura_2026",
        "secret": "secreto_hmac_de_pruebas_ine_datahub_2026",
    }
    monkeypatch.setenv("ADMIN_USER", creds["usuario"])
    monkeypatch.setenv("ADMIN_PASSWORD", creds["password"])
    monkeypatch.setenv("ADMIN_TOKEN_SECRET", creds["secret"])
    return creds


def test_admin_rutas_ingesta_rechazan_401_sin_token_o_token_invalido(
    client: TestClient,
    admin_env: dict[str, str],
) -> None:
    """Las rutas /api/admin/ingesta/* deben rechazar con 401 si falta token o es inválido."""
    xlsx_bytes = _crear_excel_ine_en_memoria()
    data = {
        "hoja": "Cuadro 1",
        "indicador": "indicador_prueba",
        "dominio": "vitales",
        "unidad": "casos",
        "nombre_legible_fuente": "Fuente de Prueba INE",
    }

    for ruta in ("/api/admin/ingesta/preview", "/api/admin/ingesta/confirm"):
        # Sin encabezado Authorization
        resp_sin_token = client.post(
            ruta,
            data=data,
            files={
                "archivo": (
                    "prueba.xlsx",
                    xlsx_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert resp_sin_token.status_code == 401

        # Con token alterado/inválido
        resp_token_malo = client.post(
            ruta,
            headers={"Authorization": "Bearer token.falso.invalido"},
            data=data,
            files={
                "archivo": (
                    "prueba.xlsx",
                    xlsx_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert resp_token_malo.status_code == 401


def test_admin_login_valido_e_invalido(
    client: TestClient,
    admin_env: dict[str, str],
) -> None:
    """Valida POST /api/admin/login con credenciales válidas (200) e inválidas (401)."""
    resp_invalido = client.post(
        "/api/admin/login",
        json={"usuario": admin_env["usuario"], "password": "password_incorrecto"},
    )
    assert resp_invalido.status_code == 401

    resp_valido = client.post(
        "/api/admin/login",
        json={"usuario": admin_env["usuario"], "password": admin_env["password"]},
    )
    assert resp_valido.status_code == 200
    body = resp_valido.json()
    assert body["token_type"] == "bearer"
    assert body["usuario"] == admin_env["usuario"]
    assert isinstance(body["access_token"], str) and len(body["access_token"].split(".")) == 3
    assert body["expires_in"] >= 300


def test_admin_ingesta_preview_dry_run_y_validaciones(
    client: TestClient,
    admin_env: dict[str, str],
) -> None:
    """Valida POST /api/admin/ingesta/preview en memoria sin escritura y manejo de errores."""
    login = client.post(
        "/api/admin/login",
        json={"usuario": admin_env["usuario"], "password": admin_env["password"]},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 1. Vista previa válida (4 departamentos x 3 años = 12 filas; filtra 'Todos los departamentos')
    xlsx_bytes = _crear_excel_ine_en_memoria(nombre_hoja="Cuadro 1")
    resp_ok = client.post(
        "/api/admin/ingesta/preview",
        headers=headers,
        data={
            "hoja": "Cuadro 1",
            "indicador": "defunciones_prueba_dryrun",
            "dominio": "vitales",
            "unidad": "casos",
            "nombre_legible_fuente": "Estadísticas Vitales — Prueba Dry-Run",
        },
        files={
            "archivo": (
                "cuadro_prueba.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert resp_ok.status_code == 200
    preview = resp_ok.json()
    assert preview["anios_detectados"] == [2023, 2024, 2025]
    assert preview["departamentos_reconocidos"] == 4
    assert preview["departamentos_totales"] == 22
    assert preview["total_filas_validas"] == 12
    assert len(preview["muestra"]) == 5
    assert len(preview["departamentos_faltantes"]) == 18
    assert any("Cobertura territorial incompleta" in adv for adv in preview["advertencias"])

    # Verificar que el dry-run NO escribió nada en PostgreSQL
    verif_bd = client.get(
        "/api/indicadores",
        params={"indicador": "defunciones_prueba_dryrun"},
    )
    assert verif_bd.status_code == 200
    assert verif_bd.json() == []

    # 2. Hoja inexistente devuelve 422 con detalle claro
    resp_hoja_mala = client.post(
        "/api/admin/ingesta/preview",
        headers=headers,
        data={
            "hoja": "HojaInexistente",
            "indicador": "defunciones_prueba_dryrun",
            "dominio": "vitales",
            "unidad": "casos",
            "nombre_legible_fuente": "Estadísticas Vitales — Prueba",
        },
        files={
            "archivo": (
                "cuadro_prueba.xlsx",
                xlsx_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert resp_hoja_mala.status_code == 422
    assert "Cuadro 1" in resp_hoja_mala.json()["detail"]

    # 3. Extensión no .xlsx devuelve 400
    resp_no_xlsx = client.post(
        "/api/admin/ingesta/preview",
        headers=headers,
        data={
            "hoja": "Cuadro 1",
            "indicador": "defunciones_prueba_dryrun",
            "dominio": "vitales",
            "unidad": "casos",
            "nombre_legible_fuente": "Estadísticas Vitales — Prueba",
        },
        files={"archivo": ("datos.csv", b"a,b,c\n1,2,3\n", "text/csv")},
    )
    assert resp_no_xlsx.status_code == 400
