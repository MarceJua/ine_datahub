import io
import os
import re
import unicodedata
from pathlib import Path
from typing import BinaryIO
import pandas as pd
import psycopg
from dotenv import load_dotenv

load_dotenv()

DATA_DIR = Path("data/raw")

# Configuración declarativa de cuadros a ingestar (Vitales, Brechas/Salud y Tránsito)
FUENTES_CONFIG = [
    {
        "dominio": "vitales",
        "archivo": "2026110585637np6TqmXHddhgzyO1lhMwzFOyjELGCFt4.xlsx",
        "hoja": "Cuadro 1",
        "indicador": "defunciones_total",
        "unidad": "casos",
        "parser": "anual_depto",
    },
    {
        "dominio": "vitales",
        "archivo": "2026110585723znMs1GX2uHXp0Xll0m6XJg2Yogi0N7X4.xlsx",
        "hoja": "Cuadro 1",
        "indicador": "defunciones_fetales_total",
        "unidad": "casos",
        "parser": "anual_depto",
    },
    {
        "dominio": "vitales",
        "archivo": "2026110585529wPw6dQEoCgwde3Fqu1TkGLde6xlvLX9J.xlsx",
        "hoja": "Cuadro 1",
        "indicador": "nacimientos_total",
        "unidad": "casos",
        "parser": "anual_depto",
    },
    {
        "dominio": "vitales",
        "archivo": "2026110585529wPw6dQEoCgwde3Fqu1TkGLde6xlvLX9J.xlsx",
        "hoja": "Tasa bruta de natalidad",
        "indicador": "tasa_natalidad",
        "unidad": "tasa_1k",
        "parser": "anual_depto",
    },
    {
        "dominio": "brechas_salud",
        "archivo": "2026110585529wPw6dQEoCgwde3Fqu1TkGLde6xlvLX9J.xlsx",
        "hoja": "Cuadro 17",
        "indicador": "pct_partos_sin_asistencia_medica",
        "unidad": "%",
        "parser": "asistencia_partos",
    },
    {
        "dominio": "salud_privada",
        "archivo": "20250828162900PKdhtXMmr18n2L9K88eMlGn7CcctT9Rw.xlsx",
        "hoja": "Cuadro 1",
        "indicador": "atenciones_hosp_externas",
        "unidad": "atenciones",
        "parser": "anual_depto",
    },
    {
        "dominio": "salud_privada",
        "archivo": "20250828162952iZwkJLBrcyCmachhwmugKt4pf6cK8kRg.xlsx",
        "hoja": "Cuadro 1",
        "indicador": "atenciones_hosp_internas",
        "unidad": "atenciones",
        "parser": "anual_depto",
    },
    {
        "dominio": "transito",
        "archivo": "202606181018101IEXgdbH5VrBaFELy0vSCIH5OEAVcc53.xlsx",
        "hoja": "C1",
        "indicador": "accidentes_transito_total",
        "unidad": "casos",
        "parser": "anual_depto",
    },
    {
        "dominio": "transito",
        "archivo": "202606181018101IEXgdbH5VrBaFELy0vSCIH5OEAVcc53.xlsx",
        "hoja": "C8",
        "indicador": "victimas_transito_total",
        "unidad": "casos",
        "parser": "anual_depto",
    },
    {
        "dominio": "transito",
        "archivo": "202606181018101IEXgdbH5VrBaFELy0vSCIH5OEAVcc53.xlsx",
        "hoja": "C9",
        "indicador": "lesionados_transito_total",
        "unidad": "casos",
        "parser": "anual_depto",
    },
    {
        "dominio": "transito",
        "archivo": "202606181018101IEXgdbH5VrBaFELy0vSCIH5OEAVcc53.xlsx",
        "hoja": "C11",
        "indicador": "fallecidos_transito_total",
        "unidad": "casos",
        "parser": "anual_depto",
    },
    {
        "dominio": "transito",
        "archivo": "202606181018101IEXgdbH5VrBaFELy0vSCIH5OEAVcc53.xlsx",
        "hoja": "C15",
        "indicador": "tasa_fallecidos_transito_100k",
        "unidad": "tasa_100k",
        "parser": "anual_depto",
    },
]


def normalizar_texto(texto: str) -> str:
    """Quita tildes, espacios extra y convierte a minúsculas para hacer match seguro."""
    s = str(texto).strip().lower()
    s = "".join(
        c for c in unicodedata.normalize("NFD", s)
        if unicodedata.category(c) != "Mn"
    )
    return re.sub(r"\s+", " ", s)


def detectar_anio(valor) -> int | None:
    """Extrae un año válido (2015-2030) desde encabezados tipo 2021, 2022.0 o '2025*'."""
    if pd.isna(valor):
        return None
    m = re.search(r"\b(20[1-3]\d)\b", str(valor).strip())
    return int(m.group(1)) if m else None


FuenteExcel = Path | str | bytes | BinaryIO


def _leer_hoja_excel(
    fuente: FuenteExcel,
    hoja: str,
    nombre_archivo: str | None = None,
) -> tuple[pd.DataFrame, str]:
    """Abre un archivo .xlsx desde disco o memoria y lee la hoja solicitada sin encabezado."""
    if isinstance(fuente, Path):
        etiqueta = nombre_archivo or fuente.name
        origen: Path | str | BinaryIO = fuente
    elif isinstance(fuente, str):
        etiqueta = nombre_archivo or Path(fuente).name
        origen = fuente
    elif isinstance(fuente, bytes):
        etiqueta = nombre_archivo or "archivo.xlsx"
        origen = io.BytesIO(fuente)
    else:
        etiqueta = nombre_archivo or getattr(fuente, "name", "archivo.xlsx")
        if hasattr(fuente, "seek"):
            fuente.seek(0)
        origen = fuente

    try:
        with pd.ExcelFile(origen, engine="openpyxl") as xl:
            hojas_disponibles = list(xl.sheet_names)
            hoja_buscada = hoja.strip()
            hoja_resuelta: str | None = None

            if hoja_buscada in hojas_disponibles:
                hoja_resuelta = hoja_buscada
            else:
                hoja_norm = normalizar_texto(hoja_buscada)
                for candidata in hojas_disponibles:
                    if normalizar_texto(candidata) == hoja_norm:
                        hoja_resuelta = candidata
                        break

            if hoja_resuelta is None:
                lista_hojas = ", ".join(hojas_disponibles) or "(sin hojas)"
                raise ValueError(
                    f"La hoja '{hoja_buscada}' no existe en {etiqueta}. "
                    f"Hojas disponibles: {lista_hojas}"
                )

            df = pd.read_excel(xl, sheet_name=hoja_resuelta, header=None)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(
            f"No se pudo leer el archivo Excel '{etiqueta}' como .xlsx válido: {exc}"
        ) from exc

    return df, etiqueta


def parsear_cuadro_anual_depto(
    filepath: FuenteExcel,
    hoja: str,
    mapa_deptos: dict[str, str],
    nombre_archivo: str | None = None,
) -> list[tuple[str, int, float]]:
    """Lee cualquier cuadro anual por departamento del INE y devuelve filas (depto_cod, anio, valor)."""
    df, etiqueta = _leer_hoja_excel(filepath, hoja, nombre_archivo=nombre_archivo)

    # 1. Detectar dinámicamente la fila de encabezados (preferencia >= 3 años; fallback >= 2)
    header_idx = None
    cols_anios: dict[int, int] = {}
    fallback_header_idx = None
    fallback_cols_anios: dict[int, int] = {}

    for idx, row in df.iterrows():
        anios_en_fila: dict[int, int] = {}
        for col_i, val in enumerate(row):
            anio = detectar_anio(val)
            if anio:
                anios_en_fila[col_i] = anio
        if len(anios_en_fila) >= 3:
            header_idx = idx
            cols_anios = anios_en_fila
            break
        if len(anios_en_fila) >= 2 and fallback_header_idx is None:
            fallback_header_idx = idx
            fallback_cols_anios = anios_en_fila

    if header_idx is None and fallback_header_idx is not None:
        header_idx = fallback_header_idx
        cols_anios = fallback_cols_anios

    if header_idx is None:
        raise ValueError(f"No se encontró fila de años en {etiqueta} [{hoja}]")

    # 2. Detectar qué columna contiene los nombres de departamentos (buscando 'guatemala' o coincidencias oficiales)
    col_depto = None
    for col_i in range(df.shape[1]):
        muestra = df.iloc[header_idx + 1 : header_idx + 15, col_i].dropna().astype(str)
        if any(normalizar_texto(v) == "guatemala" for v in muestra):
            col_depto = col_i
            break

    if col_depto is None:
        mejor_col = None
        mejor_coincidencias = 0
        for col_i in range(df.shape[1]):
            valores_col = df.iloc[header_idx + 1 :, col_i].dropna().astype(str)
            coincidencias = sum(
                1 for v in valores_col if normalizar_texto(v) in mapa_deptos
            )
            if coincidencias > mejor_coincidencias:
                mejor_coincidencias = coincidencias
                mejor_col = col_i
        if mejor_col is not None and mejor_coincidencias >= 2:
            col_depto = mejor_col

    if col_depto is None:
        raise ValueError(f"No se encontró columna de departamentos en {etiqueta} [{hoja}]")

    # 3. Extraer datos limpios (ignorando totales, república y notas al pie)
    registros: list[tuple[str, int, float]] = []
    for idx in range(header_idx + 1, len(df)):
        raw_depto = df.iloc[idx, col_depto]
        if pd.isna(raw_depto):
            continue

        depto_norm = normalizar_texto(raw_depto)
        if depto_norm not in mapa_deptos:
            continue  # Filtra 'Todos los departamentos', 'República', notas, etc.

        depto_cod = mapa_deptos[depto_norm]
        for col_i, anio in cols_anios.items():
            val = pd.to_numeric(df.iloc[idx, col_i], errors="coerce")
            if pd.notna(val):
                registros.append((depto_cod, anio, round(float(val), 2)))

    return registros


def parsear_cuadro_excel_en_memoria(
    archivo: FuenteExcel,
    hoja: str,
    mapa_deptos: dict[str, str],
    nombre_archivo: str = "archivo.xlsx",
) -> list[tuple[str, int, float]]:
    """Función reutilizable para parsear cuadros anuales del INE desde memoria o ruta temporal."""
    return parsear_cuadro_anual_depto(
        archivo,
        hoja=hoja,
        mapa_deptos=mapa_deptos,
        nombre_archivo=nombre_archivo,
    )


def _valor_numerico_o_cero(val) -> float:
    """Convierte celda del INE a float; guiones '-' o NaN representan 0 según nota técnica."""
    if pd.isna(val):
        return 0.0
    texto = str(val).strip()
    if texto in {"", "-", "—", "–"}:
        return 0.0
    num = pd.to_numeric(val, errors="coerce")
    return 0.0 if pd.isna(num) else float(num)


def parsear_cuadro_asistencia_partos(
    filepath: FuenteExcel,
    hoja: str,
    mapa_deptos: dict[str, str],
    nombre_archivo: str | None = None,
) -> list[tuple[str, int, float]]:
    """Extrae totales departamentales del Cuadro 17 y calcula % de partos sin asistencia médica.

    Considera sin asistencia médica los nacimientos atendidos por:
    comadrona + empírica + ninguna, respecto al total departamental del año del cuadro.
    """
    df, etiqueta = _leer_hoja_excel(filepath, hoja, nombre_archivo=nombre_archivo)

    # 1. Detectar dinámicamente la fila de encabezado real
    header_idx = None
    col_map: dict[str, int] = {}
    for idx, row in df.iterrows():
        celdas = {
            col_i: normalizar_texto(val)
            for col_i, val in enumerate(row)
            if pd.notna(val)
        }
        valores = set(celdas.values())
        if {"total", "comadrona", "empirica", "ninguna"}.issubset(valores):
            col_depto = next(
                (i for i, v in celdas.items() if "departamento" in v), None
            )
            col_muni = next(
                (i for i, v in celdas.items() if "municipio" in v), None
            )
            if col_depto is not None and col_muni is not None:
                header_idx = idx
                col_map = {
                    "depto": col_depto,
                    "muni": col_muni,
                    "total": next(i for i, v in celdas.items() if v == "total"),
                    "comadrona": next(i for i, v in celdas.items() if v == "comadrona"),
                    "empirica": next(i for i, v in celdas.items() if v == "empirica"),
                    "ninguna": next(i for i, v in celdas.items() if v == "ninguna"),
                }
                break

    if header_idx is None:
        raise ValueError(
            f"No se encontró la fila de encabezados de asistencia en {etiqueta} [{hoja}]"
        )

    # 2. Detectar dinámicamente el año del cuadro en las filas de carátula previas al encabezado
    anio_cuadro = None
    for idx in range(header_idx):
        for val in df.iloc[idx]:
            if pd.isna(val):
                continue
            texto = normalizar_texto(val)
            m_anio = re.search(r"\bano\s+(20[1-3]\d)\b", texto)
            if m_anio:
                anio_cuadro = int(m_anio.group(1))
                break
        if anio_cuadro is not None:
            break

    if anio_cuadro is None:
        for idx in range(header_idx):
            for val in df.iloc[idx]:
                anio = detectar_anio(val)
                if anio is not None:
                    anio_cuadro = anio
                    break
            if anio_cuadro is not None:
                break

    if anio_cuadro is None:
        raise ValueError(f"No se pudo detectar el año del cuadro en {etiqueta} [{hoja}]")

    # 3. Extraer únicamente totales departamentales ('Todos los municipios') por departamento oficial
    registros: list[tuple[str, int, float]] = []
    deptos_vistos: set[str] = set()
    for idx in range(header_idx + 1, len(df)):
        raw_depto = df.iloc[idx, col_map["depto"]]
        raw_muni = df.iloc[idx, col_map["muni"]]
        if pd.isna(raw_depto) or pd.isna(raw_muni):
            continue

        depto_norm = normalizar_texto(raw_depto)
        muni_norm = normalizar_texto(raw_muni)
        if depto_norm not in mapa_deptos or muni_norm != "todos los municipios":
            continue

        depto_cod = mapa_deptos[depto_norm]
        if depto_cod in deptos_vistos:
            continue

        total = pd.to_numeric(df.iloc[idx, col_map["total"]], errors="coerce")
        if pd.isna(total) or float(total) <= 0:
            continue

        comadrona = _valor_numerico_o_cero(df.iloc[idx, col_map["comadrona"]])
        empirica = _valor_numerico_o_cero(df.iloc[idx, col_map["empirica"]])
        ninguna = _valor_numerico_o_cero(df.iloc[idx, col_map["ninguna"]])

        pct_sin_asistencia = round(
            ((comadrona + empirica + ninguna) / float(total)) * 100.0, 2
        )
        registros.append((depto_cod, anio_cuadro, pct_sin_asistencia))
        deptos_vistos.add(depto_cod)

    if not registros:
        raise ValueError(
            f"No se extrajeron totales departamentales válidos en {etiqueta} [{hoja}]"
        )

    return registros


def main():
    conn_str = (
        f"host={os.getenv('POSTGRES_HOST', 'localhost')} port={os.getenv('POSTGRES_PORT', '5433')} "
        f"dbname={os.getenv('POSTGRES_DB')} "
        f"user={os.getenv('POSTGRES_USER')} "
        f"password={os.getenv('POSTGRES_PASSWORD')}"
    )

    with psycopg.connect(conn_str) as conn:
        with conn.cursor() as cur:
            # Cargar mapa oficial desde dim_departamentos
            cur.execute("SELECT depto_cod, nombre FROM dim_departamentos;")
            mapa_deptos = {normalizar_texto(nombre): cod for cod, nombre in cur.fetchall()}

            total_filas = 0
            for cfg in FUENTES_CONFIG:
                filepath = DATA_DIR / cfg["archivo"]
                if not filepath.exists():
                    print(f"⚠️ Archivo no encontrado, saltando: {cfg['archivo']}")
                    continue

                parser_tipo = cfg.get("parser", "anual_depto")
                if parser_tipo == "asistencia_partos":
                    registros = parsear_cuadro_asistencia_partos(
                        filepath, cfg["hoja"], mapa_deptos
                    )
                else:
                    registros = parsear_cuadro_anual_depto(
                        filepath, cfg["hoja"], mapa_deptos
                    )

                # Idempotencia: limpiar carga previa del mismo cuadro si existiera
                cur.execute(
                    """
                    DELETE FROM meta_fuentes
                    WHERE dominio = %s AND archivo_origen = %s AND cuadro = %s;
                    """,
                    (cfg["dominio"], cfg["archivo"], cfg["hoja"]),
                )

                # Registrar fuente en meta_fuentes
                cur.execute(
                    """
                    INSERT INTO meta_fuentes (dominio, archivo_origen, cuadro)
                    VALUES (%s, %s, %s)
                    RETURNING id;
                    """,
                    (cfg["dominio"], cfg["archivo"], cfg["hoja"]),
                )
                fuente_id = cur.fetchone()[0]

                # Insertar hechos
                cur.executemany(
                    """
                    INSERT INTO fact_indicadores_depto (fuente_id, depto_cod, anio, indicador, valor, unidad)
                    VALUES (%s, %s, %s, %s, %s, %s);
                    """,
                    [
                        (fuente_id, depto_cod, anio, cfg["indicador"], valor, cfg["unidad"])
                        for depto_cod, anio, valor in registros
                    ],
                )
                total_filas += len(registros)
                print(f"✅ {cfg['dominio'].upper()} | {cfg['indicador']} ({cfg['hoja']}): {len(registros)} registros cargados.")

        conn.commit()
    print(f"\n🎯 Carga completada. Total de registros en fact_indicadores_depto: {total_filas}")


if __name__ == "__main__":
    main()
