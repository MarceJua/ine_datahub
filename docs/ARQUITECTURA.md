# Arquitectura Técnica — INE-DataHub

Este documento detalla el diseño de datos, el modelo de seguridad en capas, el catálogo oficial de indicadores del INE Guatemala y la referencia de la API REST implementada en **INE-DataHub**.

> Volver a la visión general: [README.md](../README.md)

---

## 1. Modelo de Datos Relacional

El esquema definido en [`db/init.sql`](../db/init.sql) sobre **PostgreSQL 16** separa las dimensiones geográficas oficiales del INE, la trazabilidad documental de cada cuadro y la tabla unificada de hechos departamentales.

```mermaid
erDiagram
    dim_departamentos {
        VARCHAR_2 depto_cod PK "Código oficial INE ('01'-'22')"
        VARCHAR_100 nombre UK "Nombre oficial del departamento"
    }

    dim_municipios {
        VARCHAR_4 muni_cod PK "Código oficial INE ('0101'-'2217')"
        VARCHAR_2 depto_cod FK "Referencia a dim_departamentos"
        VARCHAR_120 nombre "Nombre oficial del municipio"
    }

    meta_fuentes {
        SERIAL id PK "Identificador de carga/cuadro"
        VARCHAR_50 dominio "vitales | brechas_salud | salud_privada | transito"
        VARCHAR_255 archivo_origen "Archivo oficial o título legible INE"
        VARCHAR_100 cuadro "Nombre de hoja o cuadro (ej. Cuadro 1, C15)"
        TIMESTAMP fecha_carga "Marca temporal de última carga"
    }

    fact_indicadores_depto {
        SERIAL id PK "Identificador interno"
        INT fuente_id FK "ON DELETE CASCADE -> meta_fuentes(id)"
        VARCHAR_2 depto_cod FK "Referencia -> dim_departamentos(depto_cod)"
        INT anio "Año estadístico (2020-2025)"
        VARCHAR_150 indicador "Código normalizado en snake_case"
        NUMERIC_14_2 valor "Valor numérico redondeado a 2 decimales"
        VARCHAR_50 unidad "casos | tasa_1k | tasa_100k | % | atenciones"
    }

    dim_departamentos ||--o{ dim_municipios : "contiene"
    dim_departamentos ||--o{ fact_indicadores_depto : "agrupa"
    meta_fuentes ||--o{ fact_indicadores_depto : "respalda"
```

### Tablas e índices clave

| Tabla | Propósito | Claves e Índices Relevantes |
| :--- | :--- | :--- |
| `dim_departamentos` | Catálogo maestro de los 22 departamentos de Guatemala (`01` a `22`), normalizado a texto de 2 dígitos. | `PRIMARY KEY (depto_cod)`, `UNIQUE (nombre)` |
| `dim_municipios` | Catálogo municipal oficial (`0101` a `2217`) preparado para futuras desagregaciones municipales. | `PRIMARY KEY (muni_cod)`, `FK (depto_cod)` |
| `meta_fuentes` | Registro de procedencia (linaje de datos) para citar el dominio, archivo y cuadro exacto en cada respuesta de la API y del Consultor IA. | `PRIMARY KEY (id)` |
| `fact_indicadores_depto` | Tabla de hechos en formato largo (*long/tidy*) que unifica todos los indicadores departamentales de los distintos dominios del INE. | `idx_fact_depto_anio (depto_cod, anio)`, `idx_fact_indicador (indicador)`, `UNIQUE uq_fact_indicadores_depto_key (depto_cod, anio, indicador)` |

### ¿Por qué un esquema largo normalizado permite ingesta sin migraciones?

En lugar de crear una tabla por cada dominio o una columna por cada indicador/año (*formato ancho*), `fact_indicadores_depto` modela cada observación como la tupla `(depto_cod, anio, indicador, valor, unidad, fuente_id)`:

1. **Cero migraciones DDL (`ALTER TABLE`) al crecer el catálogo:** Incorporar un nuevo indicador oficial del INE o un nuevo año (por ejemplo, `2026`) no requiere modificar tablas, ORM ni contratos de la API. Basta con ingestar nuevas filas con un nuevo código `indicador` en `snake_case` y registrar su respaldo en `meta_fuentes` —exactamente lo que hace el módulo administrativo (`/api/admin/ingesta/confirm`).
2. **Convivencia limpia de horizontes temporales heterogéneos:** Las estadísticas hospitalarias privadas cubren `2020–2024`, las vitales y de tránsito `2021–2025`, y la brecha de partos sin asistencia médica (`Cuadro 17`) corresponde a `2025`. El formato largo evita matrices dispersas llenas de valores `NULL`.
3. **Idempotencia garantizada por clave natural:** El índice único compuesto `uq_fact_indicadores_depto_key (depto_cod, anio, indicador)` permite ejecutar `INSERT ... ON CONFLICT (depto_cod, anio, indicador) DO UPDATE` tanto en recargas de corrección como en actualizaciones anuales, eliminando el riesgo de duplicación de cifras.
4. **Prevención estricta de doble conteo:** El ETL (`etl/cargar_indicadores.py`) filtra dinámicamente carátulas, notas al pie y filas de totales (`República`, `Todos los departamentos`) validando cada fila contra `dim_departamentos`. Así, cualquier agregación en SQL o en el frontend opera únicamente sobre los 22 departamentos oficiales.

---

## 2. Seguridad en Capas (*Defense in Depth*)

El Consultor IA y el módulo administrativo operan bajo un modelo de seguridad multicapa donde ningún control único se asume infalible.

```mermaid
flowchart TD
    Req["Solicitud del Usuario"] --> Path{Tipo de Ruta}

    Path -- "POST /api/ask" --> L1["Capa 1: validar_pregunta_segura()<br/>Regex anti-DDL/DML (EN) + verbos destructivos (ES)"]
    L1 -- "Bloqueado" --> E400a["HTTP 400 Bad Request<br/>(sin consumir LLM)"]
    L1 -- "Permitido" --> LLM["LLMAdapter (Gemini / Ollama)"]
    LLM -- "Error proveedor" --> E503["HTTP 503 Service Unavailable"]
    LLM --> L2["Capa 2: validar_sql_seguro()<br/>Solo SELECT/WITH, sin comentarios,<br/>sin ';', 32 keywords prohibidas"]
    L2 -- "Bloqueado" --> E400b["HTTP 400 Bad Request"]
    L2 -- "Válido" --> L3["Capa 3: PostgreSQL rol ine_readonly<br/>GRANT SELECT + default_transaction_read_only=on<br/>+ statement_timeout=10000ms"]
    L3 -- "Error SQL / columna" --> E422["HTTP 422 Unprocessable Content"]
    L3 -- "Éxito" --> OK200["HTTP 200 OK + Cita Oficial"]

    Path -- "/api/admin/*" --> Auth["verificar_admin()<br/>Bearer JWT HS256 (HMAC-SHA256)<br/>hmac.compare_digest + exp"]
    Auth -- "Inválido / ausente" --> E401["HTTP 401 Unauthorized"]
    Auth -- "Válido" --> AdminOp["Preview (memoria) / Confirm (ine_admin UPSERT)"]
```

### Capa 1 — Validación preventiva del prompt (`validar_pregunta_segura`)
Antes de invocar al proveedor LLM, [`backend/llm_adapter.py`](../backend/llm_adapter.py) inspecciona la pregunta del usuario con tres expresiones regulares compiladas:
- **`FORBIDDEN_PROMPT_SQL_PATTERN` (inglés / SQL directo):** Bloquea payloads explícitos como `DROP TABLE/DATABASE/SCHEMA/VIEW/INDEX/ROLE`, `DELETE FROM`, `TRUNCATE`, `ALTER`, `INSERT INTO`, `UPDATE ... SET`, `GRANT ... TO` y `REVOKE ... FROM`.
- **`FORBIDDEN_PROMPT_ES_START_PATTERN` (español al inicio):** Bloquea peticiones que comienzan —incluso tras fórmulas de cortesía como *"por favor"*, *"puedes"*, *"podrías"*, *"quiero que"*— con verbos destructivos o mutadores (*elimina/eliminar*, *borra/borrar*, *actualiza/actualizar*, *modifica/modificar*, *inserta/insertar*, *trunca/truncar*, *destruye/destruir*).
- **`FORBIDDEN_PROMPT_ES_INTENT_PATTERN` (español en cualquier posición):** Detecta intención destructiva dirigida a objetos de datos (*registros, datos, filas, tablas, base de datos, valores, indicadores, departamentos, municipios, fuentes, cifras, esquemas, columnas, catálogos, `fact_*`, `dim_*`, `meta_*`*) aunque aparezca después de contexto previo (ej. *"Para el año 2021, elimina los registros de tránsito"*).

Si cualquiera coincide, se lanza `SQLSecurityError` y la API responde **HTTP 400** sin consumir cuota ni llamar al LLM.

### Capa 2 — Validación estricta del SQL generado (`validar_sql_seguro`)
Toda sentencia devuelta por Gemini u Ollama pasa por cinco reglas obligatorias antes de tocar PostgreSQL:
1. Limpieza de envoltorios Markdown (` ```sql ... ``` `) y rechazo de cadenas vacías.
2. Prohibición absoluta de comentarios SQL (`--`, `/*`, `*/`) para impedir evasión de filtros.
3. Prohibición de consultas apiladas (*stacked queries*): se permite a lo sumo un `;` al final; cualquier `;` intermedio es rechazado.
4. Inicio obligatorio con `SELECT` o `WITH` (y si inicia con `WITH`, debe incluir `SELECT`).
5. Bloqueo por límite de palabra (`\b...\b`, insensible a mayúsculas) de **32 palabras clave prohibidas**: `DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `TRUNCATE`, `CREATE`, `REPLACE`, `MERGE`, `GRANT`, `REVOKE`, `EXECUTE`, `EXEC`, `CALL`, `COPY`, `DO`, `SET`, `RESET`, `VACUUM`, `ANALYZE`, `CLUSTER`, `LOCK`, `COMMIT`, `ROLLBACK`, `SAVEPOINT`, `PREPARE`, `DEALLOCATE`, `LISTEN`, `NOTIFY`, `LOAD`, `IMPORT`, `INTO`.

### Capa 3 — Aislamiento de roles y parámetros de sesión en PostgreSQL
Definido en [`db/init.sql`](../db/init.sql) y [`backend/db.py`](../backend/db.py):
- **Rol `ine_readonly`:** Utilizado por todos los endpoints públicos, `/api/ask` y la lectura de catálogos en `/api/admin/ingesta/preview`. En PostgreSQL posee únicamente `CONNECT`, `USAGE ON SCHEMA public` y `SELECT` sobre tablas.
- **Refuerzo en el DSN de solo lectura:** Cada conexión fuerza a nivel de sesión:
  ```text
  options='-c default_transaction_read_only=on -c statement_timeout=10000'
  ```
  Esto impide cualquier mutación incluso ante un fallo hipotético de permisos y corta consultas costosas o maliciosas a los **10 segundos**.
- **Rol `ine_admin`:** Restringido exclusivamente al pipeline ETL y al endpoint autenticado `POST /api/admin/ingesta/confirm`, con `statement_timeout=30000` (30 segundos) para cargas masivas.

### Diferenciación semántica de códigos HTTP (`400` vs `422` y otros)

| Código HTTP | Semántica en INE-DataHub | Casos Concretos |
| :--- | :--- | :--- |
| **`400 Bad Request`** | **Violación de política de seguridad o metadatos de entrada inválidos.** | Prompt con SQL/verbos destructivos; SQL generado no-`SELECT` o con keywords prohibidas; archivo subido no `.xlsx` o vacío; código `indicador`/`dominio` fuera de `snake_case`. |
| **`422 Unprocessable Content`** | **Entrada permitida por seguridad, pero semánticamente no procesable.** | El SQL generado pasó las reglas de solo lectura, pero falló al ejecutarse en PostgreSQL (`psycopg.Error`, ej. columna inexistente); validación Pydantic de cuerpo JSON; hoja Excel inexistente o sin registros válidos del INE en ingesta. |
| **`401 Unauthorized`** | **Fallo de autenticación administrativa.** | Credenciales incorrectas en `/api/admin/login`, cabecera `Authorization: Bearer` ausente, firma HMAC inválida o token expirado. |
| **`413 Content Too Large`** | **Límite de tamaño excedido.** | Archivo `.xlsx` superior a **25 MB** (`MAX_EXCEL_UPLOAD_BYTES`). |
| **`503 Service Unavailable`** | **Dependencia externa o configuración faltante.** | PostgreSQL inaccesible en `/health`, `GEMINI_API_KEY` ausente o error del proveedor LLM, o variables `ADMIN_*` no definidas en `.env`. |

### Autenticación administrativa HMAC-SHA256 (`/api/admin/*`)
Implementada en [`backend/auth.py`](../backend/auth.py) usando únicamente la biblioteca estándar de Python (`hmac`, `hashlib`, `base64`, `json`, `time`), evitando dependencias externas de JWT:
- **Emisión (`POST /api/admin/login`):** Compara `usuario` y `password` contra `ADMIN_USER` y `ADMIN_PASSWORD` de `.env` mediante **`hmac.compare_digest`** (comparación en tiempo constante resistente a *timing attacks*). Emite un token **JWT `HS256`** con claims `sub`, `role: "admin"`, `iat` y `exp` (vigencia configurable con `ADMIN_TOKEN_TTL_SECONDS`, mínimo 300 s, valor por defecto **8 horas / 28,800 s**).
- **Verificación (`verificar_admin`):** Dependencia de FastAPI (`HTTPBearer`) aplicada a `/api/admin/ingesta/preview` y `/api/admin/ingesta/confirm`. Recalcula la firma `HMAC-SHA256` con `ADMIN_TOKEN_SECRET`, valida en tiempo constante con `hmac.compare_digest`, verifica `alg == "HS256"`, `role == "admin"`, `sub` no vacío y `exp > now`.

---

## 3. Catálogo Oficial de Indicadores Cargados (12 Indicadores)

Todos los indicadores provienen de publicaciones oficiales del **INE Guatemala**, configurados declarativamente en [`etl/cargar_indicadores.py`](../etl/cargar_indicadores.py) y homologados en [`frontend/src/config/indicadores.ts`](../frontend/src/config/indicadores.ts).

| # | Código (`indicador`) | Nombre Legible | Dominio | Unidad | Periodo | Parser ETL | Fuente Oficial INE (Cuadro / Hoja) |
| :-: | :--- | :--- | :--- | :--- | :---: | :--- | :--- |
| 1 | `defunciones_total` | Defunciones totales | `vitales` | `casos` | 2021–2025 | `anual_depto` | Estadísticas Vitales — Defunciones (`Cuadro 1`) |
| 2 | `defunciones_fetales_total` | Defunciones fetales | `vitales` | `casos` | 2021–2025 | `anual_depto` | Estadísticas Vitales — Defunciones Fetales (`Cuadro 1`) |
| 3 | `nacimientos_total` | Nacimientos registrados | `vitales` | `casos` | 2021–2025 | `anual_depto` | Estadísticas Vitales — Nacimientos (`Cuadro 1`) |
| 4 | `tasa_natalidad` | Tasa bruta de natalidad (por 1,000 hab.) | `vitales` | `tasa_1k` | 2021–2025 | `anual_depto` | Estadísticas Vitales — Nacimientos (`Tasa bruta de natalidad`) |
| 5 | `pct_partos_sin_asistencia_medica` | Partos sin asistencia médica (%) | `brechas_salud` | `%` | 2025 | `asistencia_partos` | Estadísticas Vitales — Nacimientos (`Cuadro 17`) |
| 6 | `atenciones_hosp_externas` | Atenciones hospitalarias externas (sector privado) | `salud_privada` | `atenciones` | 2020–2024 | `anual_depto` | Estadísticas Hospitalarias Privadas — Servicios Externos (`Cuadro 1`) |
| 7 | `atenciones_hosp_internas` | Atenciones hospitalarias internas (sector privado) | `salud_privada` | `atenciones` | 2020–2024 | `anual_depto` | Estadísticas Hospitalarias Privadas — Servicios Internos (`Cuadro 1`) |
| 8 | `accidentes_transito_total` | Accidentes de tránsito | `transito` | `casos` | 2021–2025 | `anual_depto` | Hechos de Tránsito (`C1`) |
| 9 | `victimas_transito_total` | Víctimas en hechos de tránsito | `transito` | `casos` | 2021–2025 | `anual_depto` | Hechos de Tránsito (`C8`) |
| 10 | `lesionados_transito_total` | Lesionados en hechos de tránsito | `transito` | `casos` | 2021–2025 | `anual_depto` | Hechos de Tránsito (`C9`) |
| 11 | `fallecidos_transito_total` | Fallecidos en hechos de tránsito | `transito` | `casos` | 2021–2025 | `anual_depto` | Hechos de Tránsito (`C11`) |
| 12 | `tasa_fallecidos_transito_100k` | Tasa de fallecidos en tránsito (por 100 mil hab.) | `transito` | `tasa_100k` | 2021–2025 | `anual_depto` | Hechos de Tránsito (`C15`) |

### Notas metodológicas del ETL
- **Detección dinámica de encabezados (`parsear_cuadro_anual_depto`):** Escanea la hoja hasta localizar la fila con columnas de años válidos (`2015`–`2030`, tolerando sufijos como `2025*` o flotantes `2022.0`) y ubica automáticamente la columna de departamentos comparando texto normalizado sin tildes contra `dim_departamentos`.
- **Cálculo de brecha obstétrica (`parsear_cuadro_asistencia_partos`):** En el `Cuadro 17` de Nacimientos, selecciona exclusivamente las filas agregadas departamentales (`Todos los municipios`) para cada uno de los 22 departamentos, interpreta los guiones (`-`, `—`, `–`) como `0` según nota técnica del INE y calcula:
  $$\text{pct\_partos\_sin\_asistencia\_medica} = \frac{\text{comadrona} + \text{empírica} + \text{ninguna}}{\text{total}} \times 100$$
- **Correspondencia de archivos fuente oficiales (`data/raw/`):**
  - `2026110585637np6TqmXHddhgzyO1lhMwzFOyjELGCFt4.xlsx` → Defunciones
  - `2026110585723znMs1GX2uHXp0Xll0m6XJg2Yogi0N7X4.xlsx` → Defunciones Fetales
  - `2026110585529wPw6dQEoCgwde3Fqu1TkGLde6xlvLX9J.xlsx` → Nacimientos (`Cuadro 1`, `Tasa bruta de natalidad` y `Cuadro 17`)
  - `20250828162900PKdhtXMmr18n2L9K88eMlGn7CcctT9Rw.xlsx` → Hospitalarias Privadas — Servicios Externos
  - `20250828162952iZwkJLBrcyCmachhwmugKt4pf6cK8kRg.xlsx` → Hospitalarias Privadas — Servicios Internos
  - `202606181018101IEXgdbH5VrBaFELy0vSCIH5OEAVcc53.xlsx` → Hechos de Tránsito (`C1`, `C8`, `C9`, `C11`, `C15`)
  - `20260618101911hk9xzLjtlLyIqA5fF0FY3udjjRUQlTkq.xlsx` → Diccionario de variables para catálogos geográficos (`dim_departamentos` y `dim_municipios`)

---

## 4. Referencia Rápida de Endpoints de la API REST

Base URL local por defecto: `http://127.0.0.1:8000` (especificación OpenAPI interactiva disponible en `/docs`).

### Resumen de rutas

| Método | Ruta | Autenticación | Rol BD | Descripción |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/health` | Pública | `ine_readonly` | Verifica disponibilidad del servicio y conexión a PostgreSQL (`SELECT 1`). |
| `GET` | `/api/departamentos` | Pública | `ine_readonly` | Devuelve los 22 departamentos oficiales de Guatemala ordenados por `depto_cod` (`01`–`22`). |
| `GET` | `/api/fuentes` | Pública | `ine_readonly` | Lista los registros de trazabilidad cargados en `meta_fuentes`. |
| `GET` | `/api/indicadores` | Pública | `ine_readonly` | Consulta registros homologados de `fact_indicadores_depto` unidos con departamento y cita oficial. |
| `POST` | `/api/ask` | Pública | `ine_readonly` | Traduce una pregunta en lenguaje natural a SQL `SELECT` validado, la ejecuta y cita la fuente oficial. |
| `POST` | `/api/admin/login` | Credenciales `.env` | — | Valida usuario/contraseña administrativa y emite un Bearer JWT `HS256`. |
| `POST` | `/api/admin/ingesta/preview` | `Bearer <token>` | `ine_readonly` | **Dry-Run en memoria:** parsea un `.xlsx` del INE, reporta años, cobertura, muestra de 5 filas y advertencias sin escribir en BD. |
| `POST` | `/api/admin/ingesta/confirm` | `Bearer <token>` | `ine_admin` | Ejecuta el `UPSERT` idempotente (`ON CONFLICT DO UPDATE`) en `fact_indicadores_depto` y actualiza `meta_fuentes`. |

### Detalle de parámetros y ejemplos

#### `GET /api/indicadores`
Parámetros de consulta (*query params*, todos opcionales):
- `indicador`: código en `snake_case` (ej. `tasa_fallecidos_transito_100k`).
- `depto_cod`: código departamental; normaliza automáticamente entradas como `1` a `'01'`.
- `anio`: entero entre `2000` y `2100` (ej. `2025`).

```bash
curl "http://127.0.0.1:8000/api/indicadores?indicador=pct_partos_sin_asistencia_medica&anio=2025"
```

#### `POST /api/ask`
Cuerpo JSON (`AskRequest`, `pregunta` de 3 a 1000 caracteres):

```bash
curl -X POST "http://127.0.0.1:8000/api/ask" \
  -H "Content-Type: application/json" \
  -d '{"pregunta": "¿Cuáles fueron los 5 departamentos con mayor tasa de fallecidos en tránsito en 2025?"}'
```

Respuesta (`AskResponse`):
```json
{
  "pregunta": "¿Cuáles fueron los 5 departamentos con mayor tasa de fallecidos en tránsito en 2025?",
  "sql_generado": "SELECT d.nombre AS departamento, f.valor FROM fact_indicadores_depto f JOIN dim_departamentos d ON d.depto_cod = f.depto_cod WHERE f.indicador = 'tasa_fallecidos_transito_100k' AND f.anio = 2025 ORDER BY f.valor DESC LIMIT 5",
  "resultados": [
    { "departamento": "El Progreso", "valor": 29.55 }
  ],
  "fuente_oficial": "INE Guatemala — transito | 202606181018101IEXgdbH5VrBaFELy0vSCIH5OEAVcc53.xlsx (C15)"
}
```

#### Flujo administrativo: Login → Dry-Run → Confirmación

1. **Autenticación (`POST /api/admin/login`):**
   ```bash
   curl -X POST "http://127.0.0.1:8000/api/admin/login" \
     -H "Content-Type: application/json" \
     -d '{"usuario": "admin_ine", "password": "tu_password_admin"}'
   ```
2. **Vista previa sin escritura (`POST /api/admin/ingesta/preview`):**
   Recibe `multipart/form-data` con los campos `archivo` (`.xlsx`, máx. 25 MB), `hoja`, `indicador`, `dominio`, `unidad` y `nombre_legible_fuente`, junto a la cabecera `Authorization: Bearer <token>`.
   ```bash
   curl -X POST "http://127.0.0.1:8000/api/admin/ingesta/preview" \
     -H "Authorization: Bearer <TOKEN>" \
     -F "archivo=@data/raw/archivo_ine.xlsx" \
     -F "hoja=Cuadro 1" \
     -F "indicador=matrimonios_total" \
     -F "dominio=vitales" \
     -F "unidad=casos" \
     -F "nombre_legible_fuente=Estadísticas Vitales — Matrimonios"
   ```
3. **Confirmación idempotente (`POST /api/admin/ingesta/confirm`):**
   Acepta exactamente el mismo `multipart/form-data` y `Bearer <token>`, ejecuta la transacción con `ine_admin` y devuelve el conteo exacto de `filas_procesadas`, `filas_insertadas` y `filas_actualizadas` (determinado mediante `RETURNING (xmax = 0) AS insertado` en PostgreSQL).
