# INE-DataHub

**Plataforma Analítica Territorial y Consultor IA (Text-to-SQL) sobre Datos Oficiales del Instituto Nacional de Estadística (INE) de Guatemala.**

[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![React 19](https://img.shields.io/badge/React-19-61DAFB?style=for-the-badge&logo=react&logoColor=0B1220)](https://react.dev/)
[![TypeScript 5.8](https://img.shields.io/badge/TypeScript-5.8-3178C6?style=for-the-badge&logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Tailwind CSS 4](https://img.shields.io/badge/Tailwind_CSS-4-06B6D4?style=for-the-badge&logo=tailwindcss&logoColor=white)](https://tailwindcss.com/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)

---

## Índice

- [Resumen Ejecutivo](#resumen-ejecutivo)
- [Galería de Capturas](#galería-de-capturas)
- [Arquitectura del Sistema](#arquitectura-del-sistema)
- [Características Principales](#características-principales)
- [Estructura del Repositorio](#estructura-del-repositorio)
- [Guía Rápida de Instalación Local](#guía-rápida-de-instalación-local)
- [Pruebas Automatizadas](#pruebas-automatizadas)
- [Despliegue en la Nube](#despliegue-en-la-nube)
- [Documentación Técnica](#documentación-técnica)

---

## Resumen Ejecutivo

En Guatemala, los registros oficiales publicados por el **Instituto Nacional de Estadística (INE)** se distribuyen principalmente en libros Excel (`.xlsx`) multipestaña diseñados para lectura editorial: incluyen hojas de carátula (`Presentación`, `Contenido`, `Nota técnica`), encabezados en filas variables, notas al pie y filas de totales agregados (`República`, `Todos los departamentos`, `Todos los municipios`). Analizar brechas territoriales entre dominios —por ejemplo, cruzar el porcentaje de partos sin asistencia médica contra la cobertura hospitalaria privada o las tasas departamentales de mortalidad vial— exige horas de limpieza manual y suele introducir errores de doble conteo.

**INE-DataHub** resuelve este problema mediante una plataforma analítica end-to-end que:

1. **Ingesta y normaliza automáticamente** plantillas oficiales del INE (periodo **2020–2025**) en un modelo relacional unificado por departamento (`01`–`22`) con trazabilidad exacta a cada cuadro fuente.
2. **Visibiliza brechas y desiertos de atención** en los 22 departamentos de Guatemala mediante un explorador cartográfico interactivo, indicadores clave (KPIs) y series históricas comparativas.
3. **Democratiza el análisis SQL** a través de un **Consultor IA Text-to-SQL** de solo lectura (compatible con **Google Gemini** y **Ollama** local), blindado en múltiples capas contra inyección SQL y escritura accidental.
4. **Permite escalar el catálogo sin migraciones** gracias a un panel administrativo protegido con autenticación **HMAC-SHA256** que valida nuevos archivos `.xlsx` del INE en memoria (_Dry-Run_) antes de ejecutar una carga idempotente.

---

## Galería de Capturas

### 1. Explorador Territorial y Mapa Coroplético de Guatemala

Visualización interactiva de los 22 departamentos sobre GeoJSON oficial, tarjetas KPI con variación respecto al año base, gráfica de tendencia histórica, ranking Top 10 y tabla ordenable con exportación CSV.

![Explorador Territorial con Mapa GeoJSON de Guatemala](docs/images/01-explorador-mapa.png)

### 2. Consultor IA (Text-to-SQL de Solo Lectura)

Consultas en lenguaje natural traducidas a PostgreSQL, auditoría visible del SQL generado, tabla dinámica de resultados descargable en CSV y cita trazable al cuadro oficial del INE.

![Consultor IA Text-to-SQL](docs/images/02-consultor-ia.png)
![Consultor IA Text-to-SQL](docs/images/02-consultor-ia2.png)

### 3. Módulo de Administración — Validación Dry-Run e Ingesta Idempotente

Carga guiada de plantillas `.xlsx` del INE con detección automática de años y departamentos, vista previa en memoria sin tocar la base de datos y confirmación mediante `UPSERT` seguro.

![Módulo Administrativo Dry-Run](docs/images/03-admin-dry-run.png)

---

## Arquitectura del Sistema

INE-DataHub aplica separación estricta de privilegios entre lectura analítica (`ine_readonly`) y escritura administrativa (`ine_admin`), junto con un patrón **Adapter** para desacoplar el motor LLM del backend.

```mermaid
flowchart LR
    subgraph Cliente["Frontend (React 19 + TypeScript + Vite)"]
        UI_Exp["Explorador Territorial<br/>(d3-geo GeoJSON + Recharts)"]
        UI_IA["Consultor IA<br/>(Text-to-SQL + CSV UTF-8)"]
        UI_Admin["Panel Admin<br/>(Login + Dry-Run .xlsx)"]
    end

    subgraph API["Backend (FastAPI + Pydantic)"]
        PublicEP["Endpoints Públicos<br/>GET /health, /api/departamentos,<br/>/api/fuentes, /api/indicadores"]
        AskEP["POST /api/ask<br/>Validador Pre/Post-LLM<br/>(Anti-DDL/DML ES/EN)"]
        AdminEP["/api/admin/*<br/>Auth JWT HMAC-SHA256<br/>Dry-Run + Confirmación"]
        Adapter["LLMAdapter<br/>(Adapter Pattern)"]
    end

    subgraph LLM["Proveedores LLM"]
        Gemini["Google Gemini API<br/>(google-genai)"]
        Ollama["Ollama Local<br/>(HTTP /api/generate)"]
    end

    subgraph ETL["Pipeline ETL (Python 3.12)"]
        Scripts["Pandas + OpenPyXL<br/>cargar_catalogos.py<br/>cargar_indicadores.py"]
    end

    subgraph DB["PostgreSQL 16 (Docker)"]
        RoleRO(["Rol: ine_readonly<br/>SELECT + read_only=on<br/>timeout 10s"])
        RoleADM(["Rol: ine_admin<br/>UPSERT ON CONFLICT<br/>timeout 30s"])
        Tables[("dim_departamentos<br/>dim_municipios<br/>meta_fuentes<br/>fact_indicadores_depto")]
    end

    UI_Exp --> PublicEP
    UI_IA --> AskEP
    UI_Admin --> AdminEP

    AskEP <--> Adapter
    Adapter -. "LLM_PROVIDER=gemini" .-> Gemini
    Adapter -. "LLM_PROVIDER=ollama" .-> Ollama

    PublicEP --> RoleRO
    AskEP --> RoleRO
    AdminEP -- "Preview (catálogo)" --> RoleRO
    AdminEP -- "Confirm (UPSERT)" --> RoleADM
    Scripts --> RoleADM

    RoleRO --> Tables
    RoleADM --> Tables
```

> Para el diagrama entidad-relación completo, las reglas de seguridad en capas y la especificación de cada endpoint, consulta [docs/ARQUITECTURA.md](docs/ARQUITECTURA.md).

---

## Características Principales

- **Explorador Territorial con Mapa GeoJSON (`d3-geo` + `Recharts`):** Mapa vectorial proyectado en Mercator de los 22 departamentos de Guatemala con tooltips interactivos, filtros por dominio/indicador/año, conmutador de vista (Mapa / Top 10), serie histórica 2020–2025 y tabla departamental con búsqueda sin sensibilidad a tildes.
- **Consultor IA Text-to-SQL Seguro:** Convierte preguntas en español a consultas PostgreSQL `SELECT`/`WITH` con citas automáticas extraídas de `meta_fuentes`. Implementa defensa en profundidad: filtro regex pre-LLM (SQL e intenciones destructivas en español), validador post-LLM de 32 palabras clave prohibidas, rol `ine_readonly` y `default_transaction_read_only=on`. Intercambiable entre **Gemini** y **Ollama** mediante `LLM_PROVIDER`.
- **Módulo Administrativo con Dry-Run Idempotente:** Protegido mediante tokens Bearer firmados con **HMAC-SHA256 (JWT HS256)** sin dependencias externas. Permite subir archivos `.xlsx` del INE (hasta 25 MB), previsualizar años, cobertura departamental, muestra de filas y advertencias en memoria (`/api/admin/ingesta/preview`), y confirmar con `ON CONFLICT (depto_cod, anio, indicador) DO UPDATE` (`/api/admin/ingesta/confirm`).
- **Exportación CSV UTF-8 Compatible con Excel:** Generación 100% en cliente conforme a RFC 4180 con marca de orden de bytes **BOM UTF-8 (`\uFEFF`)** y saltos `CRLF`, garantizando la correcta visualización de tildes y `ñ` en Microsoft Excel y LibreOffice tanto en el Explorador como en los resultados del Consultor IA.
- **Suite de 26 Pruebas Automatizadas con `pytest`:** Cobertura integral de contratos REST, integridad de los 22 departamentos, bloqueo de inyección SQL en inglés y español (HTTP `400`), diferenciación de errores de ejecución PostgreSQL (HTTP `422`), aislamiento `ine_readonly`, autenticación administrativa (`401`) y validaciones de ingesta _Dry-Run_.

---

## Estructura del Repositorio

```text
ine-datahub/
├── backend/
│   ├── auth.py                # Autenticación JWT HS256 (HMAC-SHA256) para /api/admin/*
│   ├── db.py                  # Pools/conexiones separadas ine_readonly e ine_admin
│   ├── llm_adapter.py         # Adapter Pattern (Gemini / Ollama) + validadores SQL ES/EN
│   ├── main.py                # API REST FastAPI (público, /api/ask y /api/admin/*)
│   ├── schemas.py             # Contratos Pydantic v2
│   ├── requirements.txt       # Dependencias Python del backend
│   └── tests/
│       └── test_api.py        # Suite de 26 tests automatizados (pytest)
├── db/
│   └── init.sql               # Esquema PostgreSQL 16, índices y rol ine_readonly
├── etl/
│   ├── cargar_catalogos.py    # Carga de dim_departamentos (22) y dim_municipios
│   ├── cargar_indicadores.py  # Parsers dinámicos para los 12 indicadores del INE
│   └── requirements.txt       # Dependencias Python del ETL
├── frontend/
│   ├── package.json           # React 19, Vite 6, TypeScript 5.8, Tailwind 4, d3-geo, Recharts
│   └── src/
│       ├── api/client.ts      # Cliente HTTP tipado
│       ├── components/        # MapaGuatemala, KpiCard, gráficos y tablas
│       ├── config/            # Catálogo semántico y mapeo editorial de fuentes INE
│       ├── utils/csv.ts       # Exportador CSV RFC 4180 con BOM UTF-8
│       └── views/             # ExploradorTerritorial, ConsultorIA y AdminIngesta
├── docs/
│   ├── ARQUITECTURA.md        # Diseño técnico, seguridad, catálogo INE y referencia API
│   └── images/                # Capturas de pantalla de la plataforma
├── docker-compose.yml         # Servicio PostgreSQL 16 Alpine con healthcheck
├── .env.example               # Plantilla de variables de entorno
└── GEMINI.md                  # Reglas de datos INE y convenciones del proyecto
```

---

## Guía Rápida de Instalación Local

### Requisitos previos

- **Docker** y **Docker Compose**
- **Python 3.12+**
- **Node.js 20+** y **npm**
- Una API Key de Google Gemini (o una instancia local de **Ollama**)

### 1. Clonar el repositorio y configurar variables de entorno

```bash
git clone <URL_DEL_REPOSITORIO> ine-datahub
cd ine-datahub
cp .env.example .env
```

Edita `.env` con tus credenciales locales y proveedor de IA:

```dotenv
POSTGRES_USER=ine_admin
POSTGRES_PASSWORD=ine_secret_dev
POSTGRES_DB=ine_datahub
POSTGRES_PORT=5433
READONLY_PASSWORD=ine_readonly_dev

ADMIN_USER=admin_ine
ADMIN_PASSWORD=cambia_esta_clave_admin
ADMIN_TOKEN_SECRET=cambia_este_secreto_hmac_min_32_caracteres

# Proveedor Text-to-SQL: "gemini" o "ollama"
LLM_PROVIDER=gemini
GEMINI_API_KEY=tu_api_key_aqui
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.1
```

> **Nota de seguridad:** El archivo `.env` está excluido de Git (`.gitignore`). Nunca confirmes credenciales ni claves de API en el repositorio.

### 2. Levantar PostgreSQL 16 con Docker Compose

```bash
docker compose up -d
```

Al inicializarse por primera vez, el contenedor `ine_postgres` ejecuta automáticamente `db/init.sql`, creando las tablas maestras, los índices únicos y el rol restringido `ine_readonly`. Verifica que esté saludable con:

```bash
docker compose ps
```

### 3. Instalar dependencias de Python y ejecutar el pipeline ETL

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r etl/requirements.txt -r backend/requirements.txt
```

Con los archivos `.xlsx` oficiales del INE ubicados en `data/raw/`, ejecuta la carga de catálogos geográficos y los 12 indicadores:

```bash
python etl/cargar_catalogos.py
python etl/cargar_indicadores.py
```

Ambos scripts son **idempotentes** y pueden re-ejecutarse de forma segura sin generar duplicados.

### 4. Iniciar el Backend (FastAPI)

```bash
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

- Verificación de salud: `http://127.0.0.1:8000/health`
- Documentación interactiva OpenAPI (Swagger UI): `http://127.0.0.1:8000/docs`

### 5. Iniciar el Frontend (React + Vite)

En una segunda terminal:

```bash
cd frontend
npm install
npm run dev
```

La aplicación estará disponible en `http://localhost:5173`. Si el backend corre en otra URL, define `VITE_API_URL` antes de ejecutar Vite (por ejemplo en `frontend/.env.local`).

---

## Pruebas Automatizadas

Con el entorno virtual activado y PostgreSQL en ejecución, corre la suite completa de **26 tests**:

```bash
pytest -v
```

La suite valida sin consumir cuota externa del LLM (inyectando `FakeLLMAdapter`):

- Conectividad de `/health`, los 22 departamentos ordenados (`01`–`22`) y trazabilidad en `/api/fuentes` y `/api/indicadores`.
- Bloqueo preventivo (`HTTP 400`) ante payloads DDL/DML (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `TRUNCATE`, CTEs destructivas y sentencias apiladas) y verbos destructivos en español (_elimina_, _borra_, _actualiza_, _modifica_, _inserta_, _trunca_, _destruye_).
- Diferenciación de errores de ejecución SQL en PostgreSQL (`HTTP 422`) y ejecución válida con `ine_readonly`.
- Rechazo `HTTP 401` en `/api/admin/*` sin token válido, login HMAC-SHA256 y validaciones de _Dry-Run_ en memoria.

---

## Despliegue en la Nube

> **Estado:** Sección reservada para el despliegue en producción (siguiente fase).

| Componente                | Servicio / Plataforma                            | URL en Vivo         | Estado    |
| :------------------------ | :----------------------------------------------- | :------------------ | :-------- |
| **Frontend Web (SPA)**    | _Por definir (ej. Vercel / Cloudflare Pages)_    | _Próximamente_      | Pendiente |
| **Backend API (FastAPI)** | _Por definir (ej. Render / Railway / Cloud Run)_ | _Próximamente_      | Pendiente |
| **Documentación OpenAPI** | Swagger UI (`/docs`)                             | _Próximamente_      | Pendiente |
| **Base de Datos**         | PostgreSQL 16 administrado                       | _Interno (privado)_ | Pendiente |

---

## Documentación Técnica

- [**Arquitectura Técnica, Seguridad y Catálogo de Indicadores (`docs/ARQUITECTURA.md`)**](docs/ARQUITECTURA.md): Modelo entidad-relación, justificación del esquema largo normalizado, seguridad en capas (`ine_readonly`, regex ES/EN, HTTP 400 vs 422, HMAC-SHA256), catálogo oficial de los 12 indicadores del INE y referencia completa de la API REST.
- [**Reglas de Datos y Convenciones (`GEMINI.md`)**](GEMINI.md): Estándares obligatorios de limpieza de plantillas del INE Guatemala y convenciones de ingeniería del proyecto.
