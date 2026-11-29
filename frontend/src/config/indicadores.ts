/**
 * Catálogo semántico y utilidades de formateo para indicadores oficiales del INE Guatemala.
 */

export type DominioIndicador =
  | 'vitales'
  | 'brechas_salud'
  | 'salud_privada'
  | 'transito'

export type GrupoIndicadorId = 'vitales' | 'salud' | 'transito'
export type ModoAgregacion = 'sum' | 'avg'

export interface IndicadorMeta {
  codigo: string
  nombre: string
  nombreCorto: string
  dominio: DominioIndicador
  grupo: GrupoIndicadorId
  unidadEtiqueta: string
  unidadCorta: string
  agregacion: ModoAgregacion
  decimales: number
}

export const ANIOS_DISPONIBLES: readonly number[] = [2021, 2022, 2023, 2024, 2025]
export const ANIO_POR_DEFECTO = 2025
export const ANIO_BASE_COMPARACION = 2021

export const CATALOGO_INDICADORES: readonly IndicadorMeta[] = [
  // Estadísticas Vitales
  {
    codigo: 'defunciones_total',
    nombre: 'Defunciones totales',
    nombreCorto: 'Defunciones',
    dominio: 'vitales',
    grupo: 'vitales',
    unidadEtiqueta: 'casos registrados',
    unidadCorta: 'casos',
    agregacion: 'sum',
    decimales: 0,
  },
  {
    codigo: 'defunciones_fetales_total',
    nombre: 'Defunciones fetales',
    nombreCorto: 'Defunciones fetales',
    dominio: 'vitales',
    grupo: 'vitales',
    unidadEtiqueta: 'casos registrados',
    unidadCorta: 'casos',
    agregacion: 'sum',
    decimales: 0,
  },
  {
    codigo: 'nacimientos_total',
    nombre: 'Nacimientos registrados',
    nombreCorto: 'Nacimientos',
    dominio: 'vitales',
    grupo: 'vitales',
    unidadEtiqueta: 'casos registrados',
    unidadCorta: 'casos',
    agregacion: 'sum',
    decimales: 0,
  },
  {
    codigo: 'tasa_natalidad',
    nombre: 'Tasa bruta de natalidad (por 1,000 hab.)',
    nombreCorto: 'Tasa de natalidad',
    dominio: 'vitales',
    grupo: 'vitales',
    unidadEtiqueta: 'por 1,000 habitantes',
    unidadCorta: 'por 1k hab.',
    agregacion: 'avg',
    decimales: 2,
  },
  // Brechas y Salud
  {
    codigo: 'pct_partos_sin_asistencia_medica',
    nombre: 'Partos sin asistencia médica (%)',
    nombreCorto: 'Partos sin asistencia médica',
    dominio: 'brechas_salud',
    grupo: 'salud',
    unidadEtiqueta: '% de nacimientos (comadrona, empírica o ninguna)',
    unidadCorta: '%',
    agregacion: 'avg',
    decimales: 2,
  },
  {
    codigo: 'atenciones_hosp_externas',
    nombre: 'Atenciones hospitalarias externas (sector privado)',
    nombreCorto: 'Atenciones externas',
    dominio: 'salud_privada',
    grupo: 'salud',
    unidadEtiqueta: 'atenciones registradas',
    unidadCorta: 'atenciones',
    agregacion: 'sum',
    decimales: 0,
  },
  {
    codigo: 'atenciones_hosp_internas',
    nombre: 'Atenciones hospitalarias internas (sector privado)',
    nombreCorto: 'Atenciones internas',
    dominio: 'salud_privada',
    grupo: 'salud',
    unidadEtiqueta: 'atenciones registradas',
    unidadCorta: 'atenciones',
    agregacion: 'sum',
    decimales: 0,
  },
  // Hechos de Tránsito
  {
    codigo: 'accidentes_transito_total',
    nombre: 'Accidentes de tránsito',
    nombreCorto: 'Accidentes',
    dominio: 'transito',
    grupo: 'transito',
    unidadEtiqueta: 'hechos registrados',
    unidadCorta: 'casos',
    agregacion: 'sum',
    decimales: 0,
  },
  {
    codigo: 'victimas_transito_total',
    nombre: 'Víctimas en hechos de tránsito',
    nombreCorto: 'Víctimas tránsito',
    dominio: 'transito',
    grupo: 'transito',
    unidadEtiqueta: 'personas',
    unidadCorta: 'casos',
    agregacion: 'sum',
    decimales: 0,
  },
  {
    codigo: 'lesionados_transito_total',
    nombre: 'Lesionados en hechos de tránsito',
    nombreCorto: 'Lesionados',
    dominio: 'transito',
    grupo: 'transito',
    unidadEtiqueta: 'personas',
    unidadCorta: 'casos',
    agregacion: 'sum',
    decimales: 0,
  },
  {
    codigo: 'fallecidos_transito_total',
    nombre: 'Fallecidos en hechos de tránsito',
    nombreCorto: 'Fallecidos tránsito',
    dominio: 'transito',
    grupo: 'transito',
    unidadEtiqueta: 'personas',
    unidadCorta: 'casos',
    agregacion: 'sum',
    decimales: 0,
  },
  {
    codigo: 'tasa_fallecidos_transito_100k',
    nombre: 'Tasa de fallecidos en tránsito (por 100 mil hab.)',
    nombreCorto: 'Tasa fallecidos / 100k',
    dominio: 'transito',
    grupo: 'transito',
    unidadEtiqueta: 'por 100 mil habitantes',
    unidadCorta: 'por 100k hab.',
    agregacion: 'avg',
    decimales: 2,
  },
] as const

export const GRUPOS_INDICADORES: ReadonlyArray<{
  id: GrupoIndicadorId
  etiqueta: string
  items: IndicadorMeta[]
}> = [
  {
    id: 'vitales',
    etiqueta: 'Estadísticas Vitales',
    items: CATALOGO_INDICADORES.filter((item) => item.grupo === 'vitales'),
  },
  {
    id: 'salud',
    etiqueta: 'Brechas y Salud',
    items: CATALOGO_INDICADORES.filter((item) => item.grupo === 'salud'),
  },
  {
    id: 'transito',
    etiqueta: 'Hechos de Tránsito',
    items: CATALOGO_INDICADORES.filter((item) => item.grupo === 'transito'),
  },
]

const MAPA_INDICADORES = new Map<string, IndicadorMeta>(
  CATALOGO_INDICADORES.map((item) => [item.codigo, item]),
)

/** Obtiene metadatos semánticos del indicador, con fallback seguro. */
export function obtenerMetaIndicador(
  codigo: string,
  unidad?: string,
  dominio?: string,
): IndicadorMeta {
  const encontrado = MAPA_INDICADORES.get(codigo)
  if (encontrado) {
    return encontrado
  }

  const unidadLower = (unidad ?? '').toLowerCase()
  const esPorcentaje = codigo.startsWith('pct_') || unidad === '%'
  const esTasa = codigo.startsWith('tasa_') || unidadLower.includes('tasa')
  const esPromedio = esTasa || esPorcentaje

  const dominioResuelto: DominioIndicador =
    dominio === 'vitales' ||
    dominio === 'brechas_salud' ||
    dominio === 'salud_privada' ||
    dominio === 'transito'
      ? dominio
      : 'transito'

  const grupoResuelto: GrupoIndicadorId =
    dominioResuelto === 'vitales'
      ? 'vitales'
      : dominioResuelto === 'brechas_salud' || dominioResuelto === 'salud_privada'
        ? 'salud'
        : 'transito'

  return {
    codigo,
    nombre: codigo.replace(/_/g, ' '),
    nombreCorto: codigo.replace(/_/g, ' '),
    dominio: dominioResuelto,
    grupo: grupoResuelto,
    unidadEtiqueta: unidad || (esPorcentaje ? '%' : esTasa ? 'tasa' : 'casos'),
    unidadCorta: unidad || (esPorcentaje ? '%' : esTasa ? 'tasa' : 'casos'),
    agregacion: esPromedio ? 'avg' : 'sum',
    decimales: esPromedio ? 2 : 0,
  }
}

/** Formatea valores numéricos respetando precisión por tipo de indicador. */
export function formatearValor(valor: number, decimales = 0): string {
  return new Intl.NumberFormat('es-GT', {
    minimumFractionDigits: decimales,
    maximumFractionDigits: decimales,
  }).format(valor)
}

/** Formatea valor junto con su unidad corta (pegando '%' sin espacio). */
export function formatearValorConUnidad(
  valor: number,
  meta: Pick<IndicadorMeta, 'decimales' | 'unidadCorta'>,
): string {
  const numero = formatearValor(valor, meta.decimales)
  if (meta.unidadCorta === '%') {
    return `${numero}%`
  }
  return `${numero} ${meta.unidadCorta}`
}

/** Formatea valores compactos para ejes de gráficas (ej. 12.5k, 1.1M). */
export function formatearEjeCompacto(valor: number, decimales = 0): string {
  if (decimales > 0) {
    return new Intl.NumberFormat('es-GT', {
      minimumFractionDigits: 0,
      maximumFractionDigits: decimales,
    }).format(valor)
  }
  if (Math.abs(valor) >= 1_000_000) {
    return `${new Intl.NumberFormat('es-GT', {
      maximumFractionDigits: 1,
    }).format(valor / 1_000_000)}M`
  }
  if (Math.abs(valor) >= 1000) {
    return `${new Intl.NumberFormat('es-GT', {
      maximumFractionDigits: 1,
    }).format(valor / 1000)}k`
  }
  return new Intl.NumberFormat('es-GT', {
    maximumFractionDigits: 0,
  }).format(valor)
}

/** Formatea variaciones porcentuales con signo explícito. */
export function formatearVariacion(porcentaje: number | null): string {
  if (porcentaje === null || Number.isNaN(porcentaje) || !Number.isFinite(porcentaje)) {
    return 'N/D'
  }
  const signo = porcentaje > 0 ? '+' : ''
  return `${signo}${new Intl.NumberFormat('es-GT', {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  }).format(porcentaje)}%`
}

/** Normaliza texto eliminando tildes y mayúsculas para búsqueda departamental. */
export function normalizarBusqueda(texto: string): string {
  return texto
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim()
}

/** Mapa oficial de archivos .xlsx con hash del INE a títulos editoriales legibles. */
const TITULOS_ARCHIVOS_INE: Readonly<Record<string, string>> = {
  '2026110585637np6TqmXHddhgzyO1lhMwzFOyjELGCFt4.xlsx':
    'Estadísticas Vitales — Defunciones',
  '2026110585723znMs1GX2uHXp0Xll0m6XJg2Yogi0N7X4.xlsx':
    'Estadísticas Vitales — Defunciones Fetales',
  '2026110585529wPw6dQEoCgwde3Fqu1TkGLde6xlvLX9J.xlsx':
    'Estadísticas Vitales — Nacimientos',
  '20250828162900PKdhtXMmr18n2L9K88eMlGn7CcctT9Rw.xlsx':
    'Estadísticas Hospitalarias Privadas — Servicios Externos',
  '20250828162952iZwkJLBrcyCmachhwmugKt4pf6cK8kRg.xlsx':
    'Estadísticas Hospitalarias Privadas — Servicios Internos',
  '202606181018101IEXgdbH5VrBaFELy0vSCIH5OEAVcc53.xlsx': 'Hechos de Tránsito',
}

const DOMINIOS_CRUDOS_RE =
  /(INE Guatemala\s*[—-]\s*)(?:salud_privada|brechas_salud|vitales|transito)\s*\|\s*/gi

/**
 * Reemplaza los nombres con hash de archivos oficiales del INE y limpia el prefijo
 * técnico de dominio (`vitales`, `transito`, `brechas_salud`, `salud_privada`),
 * conservando siempre el número de cuadro al final.
 */
export function formatearFuenteOficial(fuente: string): string {
  const texto = (fuente || '').trim()
  if (!texto) return 'INE Guatemala'

  return texto
    .split(/\s*;\s*/)
    .map((parte) => {
      let limpia = parte.trim().replace(DOMINIOS_CRUDOS_RE, '$1')
      limpia = limpia.replace(
        /^(?:salud_privada|brechas_salud|vitales|transito)\s*\|\s*/i,
        '',
      )
      for (const [archivo, titulo] of Object.entries(TITULOS_ARCHIVOS_INE)) {
        if (limpia.includes(archivo)) {
          limpia = limpia.split(archivo).join(titulo)
        }
      }
      return limpia
    })
    .filter(Boolean)
    .join('; ')
}
