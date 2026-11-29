import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Database,
  FileSpreadsheet,
  Loader2,
  Lock,
  LogOut,
  RotateCcw,
  ShieldCheck,
  Upload,
  X,
} from 'lucide-react'
import {
  useRef,
  useState,
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
} from 'react'
import {
  ApiError,
  adminIngestaConfirm,
  adminIngestaPreview,
  adminLogin,
  type IngestaConfirmResponse,
  type IngestaPreviewResponse,
} from '../api/client'
import { formatearValor } from '../config/indicadores'

const SESSION_STORAGE_KEY = 'ine_datahub_admin_session'

interface AdminSession {
  token: string
  usuario: string
}

function leerSesionGuardada(): AdminSession | null {
  try {
    const raw = window.sessionStorage.getItem(SESSION_STORAGE_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as Partial<AdminSession>
    if (typeof parsed.token === 'string' && typeof parsed.usuario === 'string') {
      return { token: parsed.token, usuario: parsed.usuario }
    }
    return null
  } catch {
    return null
  }
}

function guardarSesion(sesion: AdminSession | null): void {
  try {
    if (sesion) {
      window.sessionStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(sesion))
    } else {
      window.sessionStorage.removeItem(SESSION_STORAGE_KEY)
    }
  } catch {
    // Ignorar si sessionStorage no está disponible
  }
}

function formatearTamanoArchivo(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  const kb = bytes / 1024
  if (kb < 1024) return `${kb.toFixed(1)} KB`
  return `${(kb / 1024).toFixed(2)} MB`
}

export function AdminIngesta() {
  const [sesion, setSesion] = useState<AdminSession | null>(() =>
    leerSesionGuardada(),
  )

  // Estado del formulario de login
  const [usuarioInput, setUsuarioInput] = useState<string>('')
  const [passwordInput, setPasswordInput] = useState<string>('')
  const [cargandoLogin, setCargandoLogin] = useState<boolean>(false)
  const [errorLogin, setErrorLogin] = useState<string | null>(null)

  // Estado del Paso 1 (Archivo + metadatos)
  const [archivo, setArchivo] = useState<File | null>(null)
  const [arrastrando, setArrastrando] = useState<boolean>(false)
  const [hoja, setHoja] = useState<string>('Cuadro 1')
  const [indicador, setIndicador] = useState<string>('')
  const [dominio, setDominio] = useState<string>('vitales')
  const [unidad, setUnidad] = useState<string>('casos')
  const [nombreFuente, setNombreFuente] = useState<string>('')
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  // Estado del Paso 2 (Dry-Run + confirmación)
  const [validando, setValidando] = useState<boolean>(false)
  const [confirmando, setConfirmando] = useState<boolean>(false)
  const [errorIngesta, setErrorIngesta] = useState<string | null>(null)
  const [preview, setPreview] = useState<IngestaPreviewResponse | null>(null)
  const [confirmacion, setConfirmacion] =
    useState<IngestaConfirmResponse | null>(null)

  const cerrarSesion = (mensajeAviso?: string) => {
    guardarSesion(null)
    setSesion(null)
    setPreview(null)
    setConfirmacion(null)
    setErrorIngesta(null)
    setErrorLogin(mensajeAviso ?? null)
  }

  const invalidarDryRun = () => {
    setPreview(null)
    setConfirmacion(null)
    setErrorIngesta(null)
  }

  const seleccionarArchivo = (file: File | null) => {
    if (!file) {
      setArchivo(null)
      invalidarDryRun()
      return
    }
    if (!file.name.toLowerCase().endsWith('.xlsx')) {
      setErrorIngesta('Solo se admiten archivos Excel con extensión .xlsx.')
      return
    }
    setArchivo(file)
    invalidarDryRun()
  }

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0] ?? null
    seleccionarArchivo(file)
  }

  const handleDragOver = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    if (!arrastrando) setArrastrando(true)
  }

  const handleDragLeave = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    setArrastrando(false)
  }

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault()
    setArrastrando(false)
    const file = event.dataTransfer.files?.[0] ?? null
    seleccionarArchivo(file)
  }

  const handleLogin = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!usuarioInput.trim() || !passwordInput) {
      setErrorLogin('Ingresa usuario y contraseña administrativa.')
      return
    }

    setCargandoLogin(true)
    setErrorLogin(null)
    try {
      const res = await adminLogin(usuarioInput.trim(), passwordInput)
      const nuevaSesion: AdminSession = {
        token: res.access_token,
        usuario: res.usuario,
      }
      guardarSesion(nuevaSesion)
      setSesion(nuevaSesion)
      setPasswordInput('')
    } catch (err: unknown) {
      if (err instanceof ApiError) {
        setErrorLogin(err.detail)
      } else {
        setErrorLogin('No se pudo validar el acceso administrativo.')
      }
    } finally {
      setCargandoLogin(false)
    }
  }

  const formularioCompleto = Boolean(
    archivo &&
      hoja.trim() &&
      indicador.trim() &&
      dominio.trim() &&
      unidad.trim() &&
      nombreFuente.trim(),
  )

  const handleValidarPreview = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!sesion || !archivo) return

    setValidando(true)
    setErrorIngesta(null)
    setConfirmacion(null)

    try {
      const res = await adminIngestaPreview(
        {
          archivo,
          hoja,
          indicador,
          dominio,
          unidad,
          nombre_legible_fuente: nombreFuente,
        },
        sesion.token,
      )
      setPreview(res)
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 401) {
        cerrarSesion(
          'Tu sesión administrativa expiró o el token no es válido. Inicia sesión nuevamente.',
        )
        return
      }
      setPreview(null)
      if (err instanceof ApiError) {
        setErrorIngesta(err.detail)
      } else {
        setErrorIngesta('Ocurrió un error inesperado al validar el archivo Excel.')
      }
    } finally {
      setValidando(false)
    }
  }

  const handleConfirmarCarga = async () => {
    if (!sesion || !archivo || !preview) return

    setConfirmando(true)
    setErrorIngesta(null)

    try {
      const res = await adminIngestaConfirm(
        {
          archivo,
          hoja,
          indicador,
          dominio,
          unidad,
          nombre_legible_fuente: nombreFuente,
        },
        sesion.token,
      )
      setConfirmacion(res)
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 401) {
        cerrarSesion(
          'Tu sesión administrativa expiró. Inicia sesión nuevamente para confirmar la carga.',
        )
        return
      }
      if (err instanceof ApiError) {
        setErrorIngesta(err.detail)
      } else {
        setErrorIngesta('No se pudo completar la escritura en la base de datos.')
      }
    } finally {
      setConfirmando(false)
    }
  }

  const handleReiniciarFlujo = () => {
    setArchivo(null)
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
    setIndicador('')
    setNombreFuente('')
    setPreview(null)
    setConfirmacion(null)
    setErrorIngesta(null)
  }

  // Vista 1: Formulario de autenticación institucional
  if (!sesion) {
    return (
      <div className="mx-auto max-w-md py-6">
        <section className="overflow-hidden rounded-xl border border-slate-200 bg-white">
          <div className="border-b border-slate-200 bg-[#F4F6F8] px-6 py-5">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-[#003876] text-white">
                <Lock className="h-4 w-4" aria-hidden="true" />
              </div>
              <div>
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#007BFF]">
                  Administración
                </p>
                <h1 className="font-display text-lg font-bold text-[#003876]">
                  Módulo de Ingesta Oficial
                </h1>
              </div>
            </div>
            <p className="mt-3 text-xs leading-relaxed text-[#475569]">
              Ingresa tus credenciales administrativas para validar y cargar cuadros oficiales del INE (`.xlsx`) en PostgreSQL.
            </p>
          </div>

          <form onSubmit={handleLogin} className="space-y-4 px-6 py-6">
            {errorLogin && (
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-lg border border-red-200 bg-red-50/70 p-3 text-xs text-red-800"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-700" />
                <span>{errorLogin}</span>
              </div>
            )}

            <div>
              <label
                htmlFor="admin-usuario"
                className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-[#475569]"
              >
                Usuario
              </label>
              <input
                id="admin-usuario"
                type="text"
                autoComplete="username"
                value={usuarioInput}
                onChange={(e) => setUsuarioInput(e.target.value)}
                disabled={cargandoLogin}
                placeholder="admin_ine"
                className="w-full rounded-lg border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-[#003876] placeholder:text-slate-400 focus:border-[#007BFF] focus:outline-none focus:ring-2 focus:ring-[#007BFF]/20 disabled:opacity-60"
              />
            </div>

            <div>
              <label
                htmlFor="admin-password"
                className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-[#475569]"
              >
                Contraseña
              </label>
              <input
                id="admin-password"
                type="password"
                autoComplete="current-password"
                value={passwordInput}
                onChange={(e) => setPasswordInput(e.target.value)}
                disabled={cargandoLogin}
                placeholder="••••••••••••"
                className="w-full rounded-lg border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-[#003876] placeholder:text-slate-400 focus:border-[#007BFF] focus:outline-none focus:ring-2 focus:ring-[#007BFF]/20 disabled:opacity-60"
              />
            </div>

            <button
              type="submit"
              disabled={cargandoLogin || !usuarioInput.trim() || !passwordInput}
              className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[#007BFF] px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#003876] disabled:cursor-not-allowed disabled:bg-slate-300"
            >
              {cargandoLogin ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Verificando credenciales...</span>
                </>
              ) : (
                <>
                  <ShieldCheck className="h-4 w-4" />
                  <span>Iniciar sesión</span>
                </>
              )}
            </button>
          </form>

          <footer className="border-t border-slate-200 bg-[#F4F6F8]/60 px-6 py-3 text-[11px] text-[#475569]">
            Seguridad de roles PostgreSQL: consultas públicas en{' '}
            <code className="font-mono text-[#003876]">ine_readonly</code> · ingesta autenticada en{' '}
            <code className="font-mono text-[#003876]">ine_admin</code>.
          </footer>
        </section>
      </div>
    )
  }

  // Vista 2: Panel minimalista de 2 pasos (Dry-Run + Confirmación)
  return (
    <div className="space-y-6">
      {/* Encabezado de sección y sesión */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-[#007BFF]">
            Administración · Ingesta con Dry-Run
          </p>
          <h1 className="font-display text-2xl font-bold text-[#003876]">
            Carga de Cuadros Oficiales del INE (.xlsx)
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-[#F4F6F8] px-3 py-1 text-xs font-medium text-[#003876]">
            <Database className="h-3.5 w-3.5 text-[#007BFF]" />
            <span>{sesion.usuario} · rol ine_admin</span>
          </span>
          <button
            type="button"
            onClick={() => cerrarSesion()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-[#475569] transition-colors hover:border-[#003876] hover:text-[#003876]"
          >
            <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Cerrar sesión</span>
          </button>
        </div>
      </div>

      {/* Error global del flujo de ingesta */}
      {errorIngesta && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-red-200 bg-red-50/70 p-4 text-sm text-red-900"
        >
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-red-700" />
          <div>
            <p className="font-display text-sm font-bold text-[#003876]">
              No se pudo procesar el archivo
            </p>
            <p className="mt-0.5 text-xs text-[#475569]">{errorIngesta}</p>
          </div>
        </div>
      )}

      {/* Grid de 12 columnas para los 2 pasos */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* PASO 1: Archivo + Metadatos */}
        <section className="overflow-hidden rounded-xl border border-slate-200 bg-white lg:col-span-6">
          <div className="flex items-center justify-between border-b border-slate-200 bg-[#F4F6F8] px-5 py-4">
            <div>
              <span className="inline-block rounded-full bg-[#FFD100] px-2.5 py-0.5 text-[11px] font-semibold text-[#003876]">
                Paso 1
              </span>
              <h2 className="mt-1 font-display text-base font-bold text-[#003876]">
                Archivo Excel y metadatos del cuadro
              </h2>
            </div>
          </div>

          <form onSubmit={handleValidarPreview} className="space-y-4 p-5">
            {/* Zona Drag & Drop */}
            <div>
              <span className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-[#475569]">
                Archivo oficial (.xlsx)
              </span>
              <div
                onDragOver={handleDragOver}
                onDragLeave={handleDragLeave}
                onDrop={handleDrop}
                onClick={() => fileInputRef.current?.click()}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault()
                    fileInputRef.current?.click()
                  }
                }}
                className={`flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed px-4 py-7 text-center transition-colors ${
                  arrastrando
                    ? 'border-[#007BFF] bg-[#007BFF]/[0.05]'
                    : archivo
                      ? 'border-slate-300 bg-[#F4F6F8]/70'
                      : 'border-slate-300 bg-[#F4F6F8]/40 hover:border-[#007BFF] hover:bg-[#F4F6F8]'
                }`}
              >
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".xlsx"
                  onChange={handleFileChange}
                  className="hidden"
                />

                {archivo ? (
                  <div className="flex w-full items-center justify-between gap-3 rounded-lg border border-slate-200 bg-white px-3.5 py-2.5 text-left">
                    <div className="flex min-w-0 items-center gap-3">
                      <FileSpreadsheet className="h-5 w-5 shrink-0 text-[#007BFF]" />
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold text-[#003876]">
                          {archivo.name}
                        </p>
                        <p className="text-xs text-[#475569] tabular-nums">
                          {formatearTamanoArchivo(archivo.size)} · Excel (.xlsx)
                        </p>
                      </div>
                    </div>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        seleccionarArchivo(null)
                        if (fileInputRef.current) fileInputRef.current.value = ''
                      }}
                      aria-label="Quitar archivo seleccionado"
                      className="rounded p-1 text-[#475569] hover:bg-[#F4F6F8] hover:text-[#003876]"
                    >
                      <X className="h-4 w-4" />
                    </button>
                  </div>
                ) : (
                  <>
                    <Upload className="h-6 w-6 text-[#007BFF]" aria-hidden="true" />
                    <p className="mt-2 text-sm font-semibold text-[#003876]">
                      Arrastra aquí el archivo .xlsx del INE
                    </p>
                    <p className="mt-0.5 text-xs text-[#475569]">
                      o haz clic para seleccionarlo desde tu equipo (máx. 25 MB)
                    </p>
                  </>
                )}
              </div>
            </div>

            {/* Campos de metadatos */}
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="ingesta-hoja"
                  className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-[#475569]"
                >
                  Hoja del Excel
                </label>
                <input
                  id="ingesta-hoja"
                  type="text"
                  value={hoja}
                  onChange={(e) => {
                    setHoja(e.target.value)
                    invalidarDryRun()
                  }}
                  placeholder="Ej. Cuadro 1, C1, C15"
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-[#003876] placeholder:text-slate-400 focus:border-[#007BFF] focus:outline-none focus:ring-2 focus:ring-[#007BFF]/20"
                />
              </div>

              <div>
                <label
                  htmlFor="ingesta-indicador"
                  className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-[#475569]"
                >
                  Código de indicador
                </label>
                <input
                  id="ingesta-indicador"
                  type="text"
                  value={indicador}
                  onChange={(e) => {
                    setIndicador(e.target.value)
                    invalidarDryRun()
                  }}
                  placeholder="Ej. defunciones_total"
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 font-mono text-sm text-[#003876] placeholder:font-sans placeholder:text-slate-400 focus:border-[#007BFF] focus:outline-none focus:ring-2 focus:ring-[#007BFF]/20"
                />
              </div>

              <div>
                <label
                  htmlFor="ingesta-dominio"
                  className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-[#475569]"
                >
                  Dominio
                </label>
                <input
                  id="ingesta-dominio"
                  type="text"
                  list="dominios-ine-lista"
                  value={dominio}
                  onChange={(e) => {
                    setDominio(e.target.value)
                    invalidarDryRun()
                  }}
                  placeholder="vitales"
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-[#003876] placeholder:text-slate-400 focus:border-[#007BFF] focus:outline-none focus:ring-2 focus:ring-[#007BFF]/20"
                />
                <datalist id="dominios-ine-lista">
                  <option value="vitales" />
                  <option value="brechas_salud" />
                  <option value="salud_privada" />
                  <option value="transito" />
                </datalist>
              </div>

              <div>
                <label
                  htmlFor="ingesta-unidad"
                  className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-[#475569]"
                >
                  Unidad
                </label>
                <input
                  id="ingesta-unidad"
                  type="text"
                  list="unidades-ine-lista"
                  value={unidad}
                  onChange={(e) => {
                    setUnidad(e.target.value)
                    invalidarDryRun()
                  }}
                  placeholder="casos"
                  className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-[#003876] placeholder:text-slate-400 focus:border-[#007BFF] focus:outline-none focus:ring-2 focus:ring-[#007BFF]/20"
                />
                <datalist id="unidades-ine-lista">
                  <option value="casos" />
                  <option value="tasa_100k" />
                  <option value="tasa_1k" />
                  <option value="%" />
                  <option value="atenciones" />
                </datalist>
              </div>
            </div>

            <div>
              <label
                htmlFor="ingesta-fuente"
                className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-[#475569]"
              >
                Título legible de la fuente oficial
              </label>
              <input
                id="ingesta-fuente"
                type="text"
                value={nombreFuente}
                onChange={(e) => {
                  setNombreFuente(e.target.value)
                  invalidarDryRun()
                }}
                placeholder="Ej. Estadísticas Vitales — Defunciones"
                className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-[#003876] placeholder:text-slate-400 focus:border-[#007BFF] focus:outline-none focus:ring-2 focus:ring-[#007BFF]/20"
              />
            </div>

            <button
              type="submit"
              disabled={validando || confirmando || !formularioCompleto}
              className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[#007BFF] px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#003876] disabled:cursor-not-allowed disabled:bg-slate-300"
            >
              {validando ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span>Validando archivo en memoria...</span>
                </>
              ) : (
                <span>Validar archivo (Vista previa)</span>
              )}
            </button>
          </form>
        </section>

        {/* PASO 2: Resultado del Dry-Run y Confirmación */}
        <section className="flex flex-col overflow-hidden rounded-xl border border-slate-200 bg-white lg:col-span-6">
          <div className="flex items-center justify-between border-b border-slate-200 bg-[#F4F6F8] px-5 py-4">
            <div>
              <span className="inline-block rounded-full border border-slate-200 bg-white px-2.5 py-0.5 text-[11px] font-semibold text-[#003876]">
                Paso 2
              </span>
              <h2 className="mt-1 font-display text-base font-bold text-[#003876]">
                Resultado del Dry-Run y confirmación
              </h2>
            </div>
            {preview && (
              <span className="rounded-full bg-[#FFD100] px-2.5 py-0.5 text-xs font-semibold text-[#003876] tabular-nums">
                {preview.departamentos_reconocidos}/{preview.departamentos_totales} deptos.
              </span>
            )}
          </div>

          <div className="flex-1 p-5">
            {!preview ? (
              <div className="flex h-full min-h-[280px] flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 px-6 py-10 text-center">
                <FileSpreadsheet
                  className="h-8 w-8 text-slate-300"
                  aria-hidden="true"
                />
                <p className="mt-3 font-display text-sm font-semibold text-[#003876]">
                  Sin vista previa generada
                </p>
                <p className="mt-1 max-w-sm text-xs leading-relaxed text-[#475569]">
                  Completa el Paso 1 y ejecuta la validación en memoria para inspeccionar años detectados, cobertura territorial sobre los 22 departamentos y muestra de registros antes de escribir en PostgreSQL.
                </p>
              </div>
            ) : (
              <div className="space-y-5">
                {/* Tarjetas resumen del dry-run */}
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <div className="rounded-lg border border-slate-200 bg-[#F4F6F8] p-3.5">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-[#475569]">
                      Años detectados
                    </p>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {preview.anios_detectados.map((anio) => (
                        <span
                          key={anio}
                          className="rounded-full bg-white px-2 py-0.5 text-xs font-semibold text-[#003876] ring-1 ring-slate-200 tabular-nums"
                        >
                          {anio}
                        </span>
                      ))}
                    </div>
                  </div>

                  <div className="rounded-lg border border-slate-200 bg-[#F4F6F8] p-3.5">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-[#475569]">
                      Cobertura territorial
                    </p>
                    <p className="mt-1 font-display text-xl font-bold text-[#003876] tabular-nums">
                      {preview.departamentos_reconocidos}/{preview.departamentos_totales}
                    </p>
                    <p className="text-[11px] text-[#475569]">
                      departamentos reconocidos
                    </p>
                  </div>

                  <div className="rounded-lg border border-slate-200 bg-[#F4F6F8] p-3.5">
                    <p className="text-[11px] font-semibold uppercase tracking-wider text-[#475569]">
                      Filas válidas
                    </p>
                    <p className="mt-1 font-display text-xl font-bold text-[#003876] tabular-nums">
                      {formatearValor(preview.total_filas_validas, 0)}
                    </p>
                    <p className="text-[11px] text-[#475569]">
                      listas para upsert
                    </p>
                  </div>
                </div>

                {/* Advertencias si falta algún departamento o cobertura parcial */}
                {preview.advertencias.length > 0 && (
                  <div className="rounded-lg border border-[#FFD100] bg-[#FFD100]/15 p-3.5">
                    <div className="flex items-start gap-2.5">
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#003876]" />
                      <div className="space-y-1 text-xs text-[#003876]">
                        <p className="font-semibold">Advertencias de validación</p>
                        <ul className="list-disc space-y-0.5 pl-4 text-[#475569]">
                          {preview.advertencias.map((adv, idx) => (
                            <li key={idx}>{adv}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  </div>
                )}

                {/* Tabla de muestra (primeras 5 filas) */}
                <div>
                  <div className="mb-2 flex items-center justify-between">
                    <p className="text-xs font-semibold uppercase tracking-wider text-[#475569]">
                      Muestra de datos (primeras {preview.muestra.length} filas)
                    </p>
                    <span className="font-mono text-xs text-[#007BFF]">
                      {preview.indicador}
                    </span>
                  </div>

                  <div className="overflow-x-auto rounded-lg border border-slate-200">
                    <table className="w-full border-collapse text-left text-xs">
                      <thead>
                        <tr className="border-b border-slate-200 bg-[#F4F6F8] text-[11px] font-semibold uppercase tracking-wider text-[#475569]">
                          <th className="px-3 py-2 text-right">Cód.</th>
                          <th className="px-3 py-2">Departamento</th>
                          <th className="px-3 py-2 text-right">Año</th>
                          <th className="px-3 py-2 text-right">Valor</th>
                          <th className="px-3 py-2 text-right">Unidad</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-200">
                        {preview.muestra.map((row, idx) => (
                          <tr key={`${row.depto_cod}-${row.anio}-${idx}`}>
                            <td className="px-3 py-2 text-right font-medium text-[#475569] tabular-nums">
                              {row.depto_cod}
                            </td>
                            <td className="px-3 py-2 font-medium text-[#003876]">
                              {row.departamento}
                            </td>
                            <td className="px-3 py-2 text-right text-[#475569] tabular-nums">
                              {row.anio}
                            </td>
                            <td className="px-3 py-2 text-right font-semibold text-[#003876] tabular-nums">
                              {formatearValor(
                                row.valor,
                                Number.isInteger(row.valor) ? 0 : 2,
                              )}
                            </td>
                            <td className="px-3 py-2 text-right text-[#475569]">
                              {row.unidad}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                {/* Estado de éxito tras confirmar o botón de confirmación */}
                {confirmacion ? (
                  <div className="space-y-3 rounded-xl border border-emerald-200 bg-emerald-50/70 p-4">
                    <div className="flex items-start gap-2.5">
                      <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-700" />
                      <div className="space-y-1">
                        <p className="font-display text-sm font-bold text-[#003876]">
                          Carga confirmada en base de datos
                        </p>
                        <p className="text-xs text-[#475569]">
                          Fuente registrada (#{confirmacion.fuente_id}):{' '}
                          <span className="font-medium text-[#003876]">
                            {confirmacion.archivo_origen} ({confirmacion.cuadro})
                          </span>
                        </p>
                      </div>
                    </div>

                    <div className="grid grid-cols-3 gap-2 rounded-lg border border-emerald-200/80 bg-white p-3 text-center">
                      <div>
                        <p className="text-[11px] text-[#475569]">Procesadas</p>
                        <p className="font-display text-base font-bold text-[#003876] tabular-nums">
                          {confirmacion.filas_procesadas}
                        </p>
                      </div>
                      <div>
                        <p className="text-[11px] text-[#475569]">Insertadas</p>
                        <p className="font-display text-base font-bold text-emerald-700 tabular-nums">
                          {confirmacion.filas_insertadas}
                        </p>
                      </div>
                      <div>
                        <p className="text-[11px] text-[#475569]">Actualizadas</p>
                        <p className="font-display text-base font-bold text-[#007BFF] tabular-nums">
                          {confirmacion.filas_actualizadas}
                        </p>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={handleReiniciarFlujo}
                      className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-[#003876] transition-colors hover:bg-[#F4F6F8]"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      <span>Preparar nueva carga</span>
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => void handleConfirmarCarga()}
                    disabled={confirmando}
                    className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-[#003876] px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-[#007BFF] disabled:cursor-not-allowed disabled:bg-slate-300"
                  >
                    {confirmando ? (
                      <>
                        <Loader2 className="h-4 w-4 animate-spin" />
                        <span>Escribiendo con rol ine_admin...</span>
                      </>
                    ) : (
                      <>
                        <Database className="h-4 w-4" />
                        <span>Confirmar carga en base de datos</span>
                      </>
                    )}
                  </button>
                )}
              </div>
            )}
          </div>

          {preview && (
            <footer className="border-t border-slate-200 bg-[#F4F6F8]/60 px-5 py-3 text-[11px] text-[#475569]">
              Cita oficial resultante: INE Guatemala — {preview.nombre_legible_fuente} ({preview.hoja})
            </footer>
          )}
        </section>
      </div>
    </div>
  )
}
