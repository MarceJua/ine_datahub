/**
 * Utilitario 100% cliente para generación y descarga de archivos CSV (RFC 4180)
 * con BOM UTF-8 (`\uFEFF`) para correcta visualización de tildes y ñ en Excel.
 */

const UTF8_BOM = '\uFEFF'

/** Escapa un valor individual según RFC 4180 (comillas dobles, comas y saltos de línea). */
export function escaparCeldaCsv(valor: unknown): string {
  if (valor === null || valor === undefined) {
    return ''
  }

  if (typeof valor === 'number' && !Number.isFinite(valor)) {
    return ''
  }

  const texto = String(valor)
  if (/[",\r\n]/.test(texto)) {
    return `"${texto.replace(/"/g, '""')}"`
  }

  return texto
}

/** Construye una cadena CSV completa con BOM UTF-8 y saltos de línea CRLF. */
export function generarContenidoCsv(
  encabezados: readonly string[],
  filas: ReadonlyArray<ReadonlyArray<unknown>>,
): string {
  const lineaEncabezados = encabezados.map(escaparCeldaCsv).join(',')
  const lineasDatos = filas.map((fila) => fila.map(escaparCeldaCsv).join(','))
  return `${UTF8_BOM}${[lineaEncabezados, ...lineasDatos].join('\r\n')}\r\n`
}

/** Normaliza un nombre de archivo seguro con extensión `.csv`. */
export function sanitizarNombreArchivoCsv(nombreBase: string): string {
  const sinExtension = nombreBase.replace(/\.csv$/i, '').trim()
  const limpio = sinExtension
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '_')
    .replace(/^_+|_+$/g, '')
    .replace(/_+/g, '_')

  return `${limpio || 'datos_ine'}.csv`
}

/** Genera un Blob UTF-8 con BOM y dispara la descarga directa del archivo `.csv`. */
export function descargarCsv(
  nombreArchivo: string,
  encabezados: readonly string[],
  filas: ReadonlyArray<ReadonlyArray<unknown>>,
): void {
  const contenido = generarContenidoCsv(encabezados, filas)
  const blob = new Blob([contenido], { type: 'text/csv;charset=utf-8;' })
  const url = URL.createObjectURL(blob)

  const enlace = document.createElement('a')
  enlace.href = url
  enlace.download = sanitizarNombreArchivoCsv(nombreArchivo)
  enlace.style.display = 'none'
  document.body.appendChild(enlace)
  enlace.click()
  document.body.removeChild(enlace)

  // Liberar el ObjectURL en el siguiente tick
  window.setTimeout(() => URL.revokeObjectURL(url), 0)
}

/** Exporta dinámicamente cualquier arreglo de objetos JSON devuelto por la API. */
export function descargarRegistrosCsv(
  nombreArchivo: string,
  registros: ReadonlyArray<Record<string, unknown>>,
  opciones?: {
    columnas?: readonly string[]
    formatearEncabezado?: (clave: string) => string
  },
): void {
  if (registros.length === 0) {
    return
  }

  const columnas =
    opciones?.columnas && opciones.columnas.length > 0
      ? [...opciones.columnas]
      : Object.keys(registros[0])

  const encabezados = columnas.map((clave) =>
    opciones?.formatearEncabezado ? opciones.formatearEncabezado(clave) : clave,
  )

  const filas = registros.map((registro) =>
    columnas.map((clave) => registro[clave]),
  )

  descargarCsv(nombreArchivo, encabezados, filas)
}
