import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, downloadPost } from '../api/client'
import { useT } from '../i18n'
import { useStore } from '../store'
import type {
  Molecule,
  SpectrumKind,
  SpectrumPreset,
  SpectrumRecommendResponse,
  SpectrumResult,
} from '../types'

// Built-in demo Gaussian 16 opt td log (2 steps: S0 absorption -> relaxed S1 chiral emission)
const DEMO_TD_LOG = ` Entering Gaussian System, Link 0=g16
 ----------------------------------------------------------------------
 #p opt td(nstates=6,root=1) cam-b3lyp Def2TZVP em=gd3bj scrf=(pcm,solvent=chloroform)
 ----------------------------------------------------------------------
    64 alpha electrons       64 beta electrons

 Excitation energies and oscillator strengths:

 Excited State   1:      Singlet-A      3.3509 eV  370.00 nm  f=0.2850  <S**2>=0.000
      64 -> 65         0.68820
 This state for optimization and/or second-order correction.

 --- Converged S1 Minimum ---

 Ground to excited state transition electric dipole moments (Au):
       state          X           Y           Z        Dip. S.      Osc.
         1         0.1200      1.5800     -0.2100      2.5549      0.1720
         2        -0.9500      0.4200      0.3800      1.2233      0.1080
         3         0.4500     -0.3100      1.6500      3.0211      0.3250
         4        -1.4200     -0.8800      0.5200      3.0612      0.3820
         5         0.6100      1.1500     -0.4400      1.8882      0.2680
         6        -0.3400      0.5200      0.8600      1.1256      0.1740

 Ground to excited state transition magnetic dipole moments (Au):
       state          X           Y           Z
         1         0.0120      0.0680     -0.0080
         2        -0.0750      0.0250      0.0180
         3         0.0220     -0.0150      0.0820
         4         0.0550      0.0420     -0.0280
         5        -0.0180     -0.0480      0.0210
         6         0.0260      0.0190      0.0320

 1/2[<0|r|b>*<b|rxl|0> + (<0|rxdel|b>*<b|r|0>)*] (Au)
 Rotatory Strengths (R) in cgs (10**-40 erg-esu-cm/Gauss)
       state          XX          YY          ZZ     R(velocity)     E-M Angle
         1         1.2000    142.5000      6.1000      51.8400       14.20
         2       -88.4000    -14.2000     -8.9000     -38.4500      156.80
         3        15.2000      8.1000    176.4000      66.9000       22.60
         4      -112.0000    -44.2000    -22.3000     -58.1200      149.30
         5       -18.5000    -74.2000     -9.1000     -34.2000      141.50
         6        12.4000     18.2000     48.6000      26.4000       31.70

 <0|r|b>*<b|rxl|0> (Au)
 Rotatory Strengths (R) in cgs (10**-40 erg-esu-cm/Gauss)
       state          XX          YY          ZZ     R(length)
         1         1.1800    144.1000      6.0000      52.1100
         2       -89.1000    -14.0000     -8.7000     -38.9200
         3        15.0000      8.3000    178.1000      67.4500
         4      -110.8000    -43.9000    -21.9000     -57.6400
         5       -18.1000    -73.6000     -8.8000     -33.8800
         6        12.1000     18.0000     48.1000      26.0500

 Excitation energies and oscillator strengths:

 Excited State   1:      Singlet-A      2.7862 eV  445.00 nm  f=0.1720  <S**2>=0.000
      64 -> 65         0.69450
      63 -> 66         0.09820
 This state for optimization and/or second-order correction.

 Excited State   2:      Singlet-A      3.5937 eV  345.00 nm  f=0.1080  <S**2>=0.000
      63 -> 65         0.67800
      64 -> 66         0.16500

 Excited State   3:      Singlet-A      4.3503 eV  285.00 nm  f=0.3250  <S**2>=0.000
      64 -> 66         0.64200
      62 -> 65         0.24100

 Excited State   4:      Singlet-A      5.0606 eV  245.00 nm  f=0.3820  <S**2>=0.000
      63 -> 66         0.61800
      64 -> 67         0.28500

 Excited State   5:      Singlet-A      5.6356 eV  220.00 nm  f=0.2680  <S**2>=0.000
      62 -> 66         0.63100

 Excited State   6:      Singlet-A      6.1992 eV  200.00 nm  f=0.1740  <S**2>=0.000
      61 -> 65         0.60500
 Normal termination of Gaussian 16
`

const SPECTRUM_TABS: { id: SpectrumKind; zh: string; en: string; ico: string; color: string }[] = [
  { id: 'uvvis', zh: 'UV-Vis 紫外-可见', en: 'UV-Vis', ico: '☀️', color: '#4f46e5' },
  { id: 'fluorescence', zh: '荧光 Fluorescence', en: 'Fluorescence', ico: '✨', color: '#059669' },
  { id: 'ecd', zh: '圆二色 CD / ECD', en: 'CD / ECD', ico: '🌀', color: '#2563eb' },
  { id: 'cpl', zh: '圆偏振发光 CPL', en: 'CPL', ico: '💫', color: '#7c3aed' },
]

const CHART_FONTS: { value: string; zh: string; en: string }[] = [
  { value: 'Arial, Helvetica, sans-serif', zh: 'Arial (论文标准)', en: 'Arial (Journal)' },
  { value: '"Times New Roman", Times, Georgia, serif', zh: 'Times New Roman', en: 'Times New Roman' },
  { value: 'Calibri, "Segoe UI", system-ui, sans-serif', zh: 'Calibri / 无衬线', en: 'Calibri / Sans' },
  { value: 'Consolas, "Courier New", ui-monospace, monospace', zh: 'Consolas (等宽)', en: 'Consolas (Mono)' },
  { value: '"Microsoft YaHei", "PingFang SC", SimHei, sans-serif', zh: '微软雅黑 / 黑体', en: 'Microsoft YaHei' },
  { value: 'SimSun, "Songti SC", "Times New Roman", serif', zh: '宋体 (SimSun)', en: 'SimSun (Serif)' },
]

const CURVE_COLORS: { id: string; zh: string; en: string; color: string }[] = [
  { id: 'black', zh: '经典黑 (Origin)', en: 'Classic Black', color: '#1f2937' },
  { id: 'signed', zh: '正蓝负红 (CD/CPL)', en: 'Blue(+) / Red(-)', color: '#1d4ed8' },
  { id: 'blue', zh: '深蓝', en: 'Navy Blue', color: '#1d4ed8' },
  { id: 'red', zh: '深红', en: 'Crimson', color: '#b91c1c' },
  { id: 'green', zh: '墨绿', en: 'Emerald', color: '#047857' },
  { id: 'purple', zh: '深紫', en: 'Violet', color: '#6d28d9' },
]

function downloadBlob(name: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}

function fmtSci(v: unknown): string {
  if (v === null || v === undefined || v === '') return '—'
  const n = Number(v)
  if (!Number.isFinite(n)) return String(v)
  if (n === 0) return '0'
  const a = Math.abs(n)
  if (a >= 1e4 || a < 1e-2) return n.toExponential(2)
  return n.toFixed(a >= 100 ? 1 : 3)
}

function niceTicksWithStep(min: number, max: number, count = 6): { ticks: number[]; minorTicks: number[]; step: number } {
  if (!Number.isFinite(min) || !Number.isFinite(max) || max <= min) {
    return { ticks: [min], minorTicks: [], step: 1 }
  }
  const rawStep = (max - min) / Math.max(1, count - 1)
  const pow = Math.pow(10, Math.floor(Math.log10(rawStep)))
  const norm = rawStep / pow
  const mult = norm < 1.5 ? 1 : norm < 3 ? 2 : norm < 7 ? 5 : 10
  const step = mult * pow
  const eps = step * 1e-6
  const start = Math.ceil((min - eps) / step) * step
  const ticks: number[] = []
  for (let v = start; v <= max + eps; v += step) {
    ticks.push(Math.abs(v) < step * 1e-9 ? 0 : Number(v.toPrecision(6)))
  }
  const half = step / 2
  const minorTicks: number[] = []
  const mStart = (ticks.length > 0 ? ticks[0] : start) - half
  for (let v = mStart; v <= max + eps; v += step) {
    if (v >= min - eps && v <= max + eps) {
      minorTicks.push(Math.abs(v) < step * 1e-9 ? 0 : Number(v.toPrecision(6)))
    }
  }
  return { ticks, minorTicks, step }
}

function formatAxisTick(v: number): string {
  const a = Math.abs(v)
  let s: string
  if (a === 0) s = '0'
  else if (a >= 1e5 || (a > 0 && a < 1e-2)) s = v.toExponential(1)
  else if (a >= 1000) s = `${(v / 1000).toFixed(a % 1000 === 0 ? 0 : 1)}k`
  else s = Number.isInteger(v) ? String(v) : v.toFixed(a < 10 ? 2 : 1)
  return s.replace('-', '−')
}

export function SpectraView() {
  const { lang, tr } = useT()
  const jobs = useStore((s) => s.jobs)
  const refreshJobs = useStore((s) => s.refreshJobs)
  const moleculeList = useStore((s) => s.moleculeList)
  const currentMolecule = useStore((s) => s.currentMolecule)
  const setCurrentMolecule = useStore((s) => s.setCurrentMolecule)
  const setCurrentGjf = useStore((s) => s.setCurrentGjf)
  const setPendingSpec = useStore((s) => s.setPendingSpec)
  const setJobSubmitOpen = useStore((s) => s.setJobSubmitOpen)
  const setActiveView = useStore((s) => s.setActiveView)
  const catalog = useStore((s) => s.catalog)
  const sys = useStore((s) => s.systemInfo)
  const spectraJobId = useStore((s) => s.spectraJobId)
  const spectraTab = useStore((s) => s.spectraTab)
  const openSpectra = useStore((s) => s.openSpectra)

  const [tab, setTab] = useState<'plot' | 'recommend'>(spectraTab || 'plot')

  // -------------------- Tab 1: Read & Plot State --------------------
  const [sourceMode, setSourceMode] = useState<'job' | 'upload'>('upload')
  const [selectedJobId, setSelectedJobId] = useState<string>('')
  const [uploadContent, setUploadContent] = useState<string>('')
  const [uploadName, setUploadName] = useState<string>('')
  const [dragOver, setDragOver] = useState(false)

  const [kind, setKind] = useState<SpectrumKind>('uvvis')
  // Default to GaussView 6 standard broadening: HWHM = 0.333 eV <=> FWHM = 0.666 eV <=> sigma = 0.400 eV
  const [fwhmEv, setFwhmEv] = useState<number>(0.666)
  const [widthMode, setWidthMode] = useState<'hwhm' | 'fwhm'>('hwhm')
  const [lineshape, setLineshape] = useState<'gaussian' | 'lorentzian'>('gaussian')
  const [xUnit, setXUnit] = useState<'nm' | 'ev' | 'cm1'>('nm')
  const [xMinStr, setXMinStr] = useState<string>('')
  const [xMaxStr, setXMaxStr] = useState<string>('')
  const [shiftEv, setShiftEv] = useState<number>(0)
  const [gauge, setGauge] = useState<'velocity' | 'length'>('velocity')
  const [emitState, setEmitState] = useState<number>(1)
  const [refractiveIdx, setRefractiveIdx] = useState<number>(1.0)
  const [showSticks, setShowSticks] = useState<boolean>(false)
  const [showPeaks, setShowPeaks] = useState<boolean>(false)
  const [showGrid, setShowGrid] = useState<boolean>(false)
  const [showFill, setShowFill] = useState<boolean>(false)
  const [showTitle, setShowTitle] = useState<boolean>(false)
  const [chartWidth, setChartWidth] = useState<number>(680)
  const [chartHeight, setChartHeight] = useState<number>(520)
  const [fitWidth, setFitWidth] = useState<boolean>(false)
  const [resizing, setResizing] = useState<boolean>(false)
  const [chartFontFamily, setChartFontFamily] = useState<string>(CHART_FONTS[0].value)
  const [chartFontSize, setChartFontSize] = useState<number>(16)
  const [chartFontWeight, setChartFontWeight] = useState<string>('700')
  const [chartLineWidth, setChartLineWidth] = useState<number>(2.0)
  const [chartAxisWidth, setChartAxisWidth] = useState<number>(1.8)
  const [curveColorMode, setCurveColorMode] = useState<string>('black')

  const [sim, setSim] = useState<SpectrumResult | null>(null)
  const [plotBusy, setPlotBusy] = useState(false)
  const [plotErr, setPlotErr] = useState('')
  const [selectedState, setSelectedState] = useState<number | null>(null)
  const [hoverIdx, setHoverIdx] = useState<number | null>(null)
  const svgRef = useRef<SVGSVGElement | null>(null)

  // -------------------- Tab 2: Recommend .gjf State --------------------
  const [presets, setPresets] = useState<SpectrumPreset[]>([])
  const [recMolId, setRecMolId] = useState<string>('')
  const [recKind, setRecKind] = useState<SpectrumKind>('uvvis')
  const [recAccuracy, setRecAccuracy] = useState<'fast' | 'standard' | 'high'>('standard')
  const [recSolvent, setRecSolvent] = useState<string>('')
  const [recNstates, setRecNstates] = useState<number>(30)
  const [recRoot, setRecRoot] = useState<number>(1)
  const [recTwoStep, setRecTwoStep] = useState<boolean>(false)
  const [recCharge, setRecCharge] = useState<number>(0)
  const [recMult, setRecMult] = useState<number>(1)
  const [recMem, setRecMem] = useState<string>('8GB')
  const [recNproc, setRecNproc] = useState<number>(4)
  const [recResult, setRecResult] = useState<SpectrumRecommendResponse | null>(null)
  const [recGjf, setRecGjf] = useState<string>('')
  const [recBusy, setRecBusy] = useState(false)
  const [recErr, setRecErr] = useState('')
  const [copied, setCopied] = useState(false)

  const jobsWithLog = useMemo(() => jobs.filter((j) => Boolean(j.log_path)), [jobs])

  // Load presets and refresh jobs on mount
  useEffect(() => {
    refreshJobs()
    api
      .get<{ presets: SpectrumPreset[] }>('/spectra/presets')
      .then((r) => setPresets(r.presets || []))
      .catch(() => {})
  }, [refreshJobs])

  // Sync incoming openSpectra navigation intent
  useEffect(() => {
    setTab(spectraTab || 'plot')
    if (spectraJobId) {
      setSourceMode('job')
      setSelectedJobId(spectraJobId)
      setUploadContent('')
      setUploadName('')
    }
  }, [spectraJobId, spectraTab])

  // Default molecule for Tab 2
  useEffect(() => {
    if (currentMolecule) {
      setRecMolId(currentMolecule.id)
      setRecCharge(currentMolecule.charge)
      setRecMult(currentMolecule.multiplicity)
    } else if (!recMolId && moleculeList.length > 0) {
      setRecMolId(moleculeList[0].id)
      setRecCharge(moleculeList[0].charge)
      setRecMult(moleculeList[0].multiplicity)
    }
  }, [currentMolecule?.id, moleculeList.length])

  // Default nproc from host system info
  useEffect(() => {
    if (sys && sys.cpu_count > 2) {
      setRecNproc(Math.min(8, Math.max(2, sys.cpu_count - 2)))
    }
  }, [sys?.cpu_count])

  const buildParsePayload = useCallback(() => {
    const xMin = xMinStr.trim() === '' ? null : Number(xMinStr)
    const xMax = xMaxStr.trim() === '' ? null : Number(xMaxStr)
    return {
      content: sourceMode === 'upload' ? uploadContent : '',
      filename: sourceMode === 'upload' ? uploadName : '',
      job_id: sourceMode === 'job' ? selectedJobId : '',
      kind,
      fwhm_ev: fwhmEv,
      lineshape,
      x_unit: xUnit,
      x_min: xMin !== null && Number.isFinite(xMin) ? xMin : null,
      x_max: xMax !== null && Number.isFinite(xMax) ? xMax : null,
      n_points: 500,
      shift_ev: shiftEv,
      gauge,
      emit_state: emitState,
      refractive_index: refractiveIdx,
    }
  }, [
    sourceMode, uploadContent, uploadName, selectedJobId,
    kind, fwhmEv, lineshape, xUnit, xMinStr, xMaxStr,
    shiftEv, gauge, emitState, refractiveIdx,
  ])

  const hasSource = (sourceMode === 'upload' && uploadContent.trim().length > 0) || (sourceMode === 'job' && Boolean(selectedJobId))

  // Auto-simulate whenever source or parameters change
  useEffect(() => {
    if (!hasSource) return
    let cancelled = false
    const timer = setTimeout(async () => {
      setPlotBusy(true)
      setPlotErr('')
      try {
        const res = await api.post<SpectrumResult>('/spectra/parse', buildParsePayload())
        if (!cancelled) {
          setSim(res)
          setHoverIdx(null)
        }
      } catch (e) {
        if (!cancelled) {
          setPlotErr(e instanceof Error ? e.message : String(e))
          setSim(null)
        }
      } finally {
        if (!cancelled) setPlotBusy(false)
      }
    }, 120)
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [hasSource, buildParsePayload])

  const handleFileUpload = (file: File | null) => {
    if (!file) return
    const reader = new FileReader()
    reader.onload = () => {
      const text = typeof reader.result === 'string' ? reader.result : ''
      setSourceMode('upload')
      setSelectedJobId('')
      setUploadContent(text)
      setUploadName(file.name)
      setXMinStr('')
      setXMaxStr('')
      setSelectedState(null)
    }
    reader.readAsText(file)
  }

  const loadDemo = () => {
    setSourceMode('upload')
    setSelectedJobId('')
    setUploadContent(DEMO_TD_LOG)
    setUploadName('demo_chiral_s1_opt.log')
    setXMinStr('')
    setXMaxStr('')
    setSelectedState(null)
  }

  const exportCsv = async (what: 'curve' | 'states') => {
    if (!hasSource) return
    try {
      await downloadPost(
        '/spectra/export-csv',
        { ...buildParsePayload(), what },
        `${sim?.source_name || 'spectrum'}_${kind}_${what}.csv`,
      )
    } catch (e) {
      setPlotErr(e instanceof Error ? e.message : String(e))
    }
  }

  const exportSvg = () => {
    const svg = svgRef.current
    if (!svg) return
    const xml = new XMLSerializer().serializeToString(svg)
    downloadBlob(`${sim?.source_name || 'spectrum'}_${kind}.svg`, xml, 'image/svg+xml;charset=utf-8')
  }

  const exportPng = () => {
    const svg = svgRef.current
    if (!svg || !chart) return
    const xml = new XMLSerializer().serializeToString(svg)
    const img = new Image()
    const svgBlob = new Blob([xml], { type: 'image/svg+xml;charset=utf-8' })
    const url = URL.createObjectURL(svgBlob)
    const w = chart.W
    const h = chart.H
    img.onload = () => {
      const scale = 2
      const canvas = document.createElement('canvas')
      canvas.width = w * scale
      canvas.height = h * scale
      const ctx = canvas.getContext('2d')
      if (ctx) {
        ctx.fillStyle = '#ffffff'
        ctx.fillRect(0, 0, canvas.width, canvas.height)
        ctx.scale(scale, scale)
        ctx.drawImage(img, 0, 0, w, h)
        canvas.toBlob((pngBlob) => {
          if (pngBlob) {
            const dlUrl = URL.createObjectURL(pngBlob)
            const a = document.createElement('a')
            a.href = dlUrl
            a.download = `${sim?.source_name || 'spectrum'}_${kind}_${w}x${h}.png`
            a.click()
            URL.revokeObjectURL(dlUrl)
          }
        }, 'image/png')
      }
      URL.revokeObjectURL(url)
    }
    img.src = url
  }

  const startDragResize = (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault()
    e.stopPropagation()
    const startX = e.clientX
    const startY = e.clientY
    const startW = chartWidth
    const startH = chartHeight
    setFitWidth(false)
    setResizing(true)
    const onMove = (ev: PointerEvent) => {
      const nw = Math.max(360, Math.min(2000, Math.round(startW + (ev.clientX - startX))))
      const nh = Math.max(240, Math.min(1200, Math.round(startH + (ev.clientY - startY))))
      setChartWidth(nw)
      setChartHeight(nh)
    }
    const onUp = () => {
      setResizing(false)
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerup', onUp)
    }
    window.addEventListener('pointermove', onMove)
    window.addEventListener('pointerup', onUp)
  }

  // -------------------- Tab 2 actions --------------------
  const selectPreset = (p: SpectrumPreset) => {
    setRecKind(p.id)
    setRecNstates(p.default_nstates)
    setRecRoot(p.default_root)
    setRecTwoStep(p.default_two_step)
  }

  const generateRecommended = useCallback(async () => {
    if (!recMolId) return
    setRecBusy(true)
    setRecErr('')
    try {
      const res = await api.post<SpectrumRecommendResponse>('/spectra/recommend-gjf', {
        molecule_id: recMolId,
        spectrum_type: recKind,
        solvent: recSolvent,
        accuracy: recAccuracy,
        nstates: recNstates,
        root: recRoot,
        two_step_link1: recTwoStep,
        charge: recCharge,
        multiplicity: recMult,
        memory: recMem,
        nproc: recNproc,
      })
      setRecResult(res)
      setRecGjf(res.gjf)
    } catch (e) {
      setRecErr(e instanceof Error ? e.message : String(e))
    } finally {
      setRecBusy(false)
    }
  }, [recMolId, recKind, recSolvent, recAccuracy, recNstates, recRoot, recTwoStep, recCharge, recMult, recMem, recNproc])

  // Auto-generate when Tab 2 is active and a molecule is chosen
  useEffect(() => {
    if (tab !== 'recommend' || !recMolId) return
    const t = setTimeout(() => {
      generateRecommended()
    }, 150)
    return () => clearTimeout(t)
  }, [tab, generateRecommended, recMolId])

  const ensureMoleculeLoaded = async (): Promise<Molecule | null> => {
    if (!recMolId) return null
    if (currentMolecule?.id === recMolId) return currentMolecule
    try {
      const m = await api.get<Molecule>(`/molecules/${recMolId}`)
      setCurrentMolecule(m)
      return m
    } catch {
      return null
    }
  }

  const loadToModeling = async () => {
    await ensureMoleculeLoaded()
    setCurrentGjf(recGjf)
    if (recResult?.spec) setPendingSpec(recResult.spec)
    setActiveView('modeling')
  }

  const submitRecommendedJob = async () => {
    await ensureMoleculeLoaded()
    setCurrentGjf(recGjf)
    if (recResult?.spec) setPendingSpec(recResult.spec)
    setJobSubmitOpen(true)
  }

  // -------------------- SVG Geometry Calculations --------------------
  const chart = useMemo(() => {
    if (!sim || sim.curve.length < 2) return null
    const W = Math.max(360, Math.min(2000, Math.round(chartWidth || 680)))
    const H = Math.max(240, Math.min(1200, Math.round(chartHeight || 520)))
    const fs = Math.max(8, Math.min(28, Number(chartFontSize) || 16))
    const lw = Math.max(0.6, Math.min(6.0, Number(chartLineWidth) || 2.0))
    const aw = Math.max(0.8, Math.min(5.0, Number(chartAxisWidth) || 1.8))
    const tickFs = Math.max(8, Math.round(fs * 0.92))
    const titleFs = Math.round(fs * 1.08)
    const pad = {
      l: Math.round(44 + fs * 2.8),
      r: showSticks ? Math.round(42 + fs * 2.8) : 20,
      t: showTitle ? Math.round(18 + fs * 1.8) : 16,
      b: Math.round(30 + fs * 2.4),
    }
    const pw = Math.max(120, W - pad.l - pad.r)
    const ph = Math.max(100, H - pad.t - pad.b)
    const xTickCount = Math.max(4, Math.min(9, Math.round(pw / Math.max(80, tickFs * 5.8))))
    const yTickCount = Math.max(4, Math.min(8, Math.round(ph / Math.max(52, tickFs * 4.2))))

    const xs = sim.curve.map((p) => p.x)
    const ys = sim.curve.map((p) => p.y)
    const xMin = sim.x_min
    const xMax = sim.x_max

    // Snap Y bounds cleanly to half-step (major or minor tick) like Origin
    let yMin: number
    let yMax: number
    if (sim.signed) {
      const maxAbs = Math.max(1e-6, ...ys.map((y) => Math.abs(y)))
      const probe = niceTicksWithStep(-maxAbs * 1.12, maxAbs * 1.12, yTickCount)
      const half = probe.step / 2
      const lim = Math.ceil((maxAbs * 1.08) / half) * half
      yMax = lim
      yMin = -lim
    } else {
      const top = Math.max(1e-6, ...ys)
      const targetTop = sim.kind === 'fluorescence' ? 105 : top * 1.12
      const probe = niceTicksWithStep(0, targetTop, yTickCount)
      const half = probe.step / 2
      yMin = 0
      yMax = Math.ceil(targetTop / half) * half
    }

    const xAxis = niceTicksWithStep(xMin, xMax, xTickCount)
    const yAxis = niceTicksWithStep(yMin, yMax, yTickCount)

    const sx = (x: number) => pad.l + ((x - xMin) / Math.max(1e-9, xMax - xMin)) * pw
    const sy = (y: number) => pad.t + (1 - (y - yMin) / Math.max(1e-9, yMax - yMin)) * ph
    const yZero = sy(0)

    const pts = sim.curve.map((p) => `${sx(p.x).toFixed(2)},${sy(p.y).toFixed(2)}`)
    const linePath = `M ${pts.join(' L ')}`
    const areaPath = `M ${sx(xs[0]).toFixed(2)},${yZero.toFixed(2)} L ${pts.join(' L ')} L ${sx(xs[xs.length - 1]).toFixed(2)},${yZero.toFixed(2)} Z`

    // Secondary right Y-axis for quantitative stick scale (R_vel/R_len or f)
    const visibleSticks = sim.sticks.filter((s) => s.x >= xMin && s.x <= xMax)
    const rawStickMax = Math.max(1e-6, ...visibleSticks.map((s) => Math.abs(s.y || 0)))
    const rProbe = niceTicksWithStep(sim.signed ? -rawStickMax * 1.12 : 0, rawStickMax * 1.12, yTickCount)
    const rHalf = rProbe.step / 2
    const rMax = Math.ceil((rawStickMax * 1.08) / rHalf) * rHalf
    const rMin = sim.signed ? -rMax : 0
    const rAxis = niceTicksWithStep(rMin, rMax, yTickCount)
    const syRight = (v: number) => pad.t + (1 - (v - rMin) / Math.max(1e-9, rMax - rMin)) * ph

    const stickLines = visibleSticks.map((s) => ({
      ...s,
      px: sx(s.x),
      yEnd: syRight(s.y || 0),
    }))

    // Peak annotations (avoid horizontal collisions)
    const minPeakGap = Math.max(46, tickFs * 4.2)
    const labelPeaks: { x: number; y: number; px: number; py: number; sign: number }[] = []
    for (const pk of sim.peaks) {
      const px = sx(pk.x)
      const py = sy(pk.y)
      if (px < pad.l + 14 || px > W - pad.r - 14) continue
      if (labelPeaks.every((lp) => Math.abs(lp.px - px) > minPeakGap)) {
        labelPeaks.push({ ...pk, px, py })
      }
      if (labelPeaks.length >= 6) break
    }

    return {
      W, H, fs, tickFs, titleFs, lw, aw, pad, pw, ph, xMin, xMax, yMin, yMax, yZero,
      sx, sy, syRight, rMin, rMax,
      rTicks: rAxis.ticks,
      rMinorTicks: rAxis.minorTicks,
      linePath, areaPath, stickLines, labelPeaks,
      xTicks: xAxis.ticks,
      xMinorTicks: xAxis.minorTicks,
      yTicks: yAxis.ticks,
      yMinorTicks: yAxis.minorTicks,
    }
  }, [sim, showSticks, showTitle, chartWidth, chartHeight, chartFontSize, chartLineWidth, chartAxisWidth])

  const handleSvgMove = (e: React.MouseEvent<SVGSVGElement>) => {
    if (!chart || !sim || !svgRef.current) return
    const rect = svgRef.current.getBoundingClientRect()
    const svgX = ((e.clientX - rect.left) / rect.width) * chart.W
    if (svgX < chart.pad.l || svgX > chart.W - chart.pad.r) {
      setHoverIdx(null)
      return
    }
    const frac = (svgX - chart.pad.l) / chart.pw
    const idx = Math.max(0, Math.min(sim.curve.length - 1, Math.round(frac * (sim.curve.length - 1))))
    setHoverIdx(idx)
  }

  const hoverPt = hoverIdx !== null && sim ? sim.curve[hoverIdx] : null
  const activeTabMeta = SPECTRUM_TABS.find((t) => t.id === kind) || SPECTRUM_TABS[0]
  const activeCurveColor = (CURVE_COLORS.find((c) => c.id === curveColorMode) || CURVE_COLORS[0]).color
  const activePreset = presets.find((p) => p.id === recKind)
  const unitLabel = xUnit === 'nm' ? 'nm' : xUnit === 'ev' ? 'eV' : 'cm⁻¹'
  const yAxisTitle =
    kind === 'uvvis'
      ? 'ε (L·mol⁻¹·cm⁻¹)'
      : kind === 'fluorescence'
        ? 'Fluorescence Intensity (%)'
        : kind === 'ecd'
          ? 'Circular Dichroism Δε (L·mol⁻¹·cm⁻¹)'
          : 'CPL ΔI (L·mol⁻¹·cm⁻¹)'

  const renderKpis = () => {
    if (!sim) return null
    const h = sim.highlights || {}
    const items: { k: string; v: string; u?: string; accent?: string }[] = []

    if (sim.kind === 'uvvis') {
      items.push(
        { k: tr('最大吸收峰 λ_max', 'Absorption λ_max'), v: fmtSci(h.lambda_max_nm), u: 'nm' },
        { k: tr('最大摩尔吸光系数 ε_max', 'Peak ε_max'), v: fmtSci(h.eps_max), u: 'L·mol⁻¹·cm⁻¹' },
        { k: tr('最强跃迁态', 'Brightest State'), v: h.brightest_state ? `S${h.brightest_state} (f=${h.brightest_f})` : '—' },
        { k: tr('最低激发态 S1', 'Lowest S1'), v: h.s1_nm ? `${h.s1_nm} nm` : '—', u: h.s1_ev ? `(${h.s1_ev} eV, f=${h.s1_f})` : '' },
        { k: tr('解析激发态数', 'Parsed States'), v: String(h.n_states ?? sim.states.length) },
      )
    } else if (sim.kind === 'fluorescence') {
      items.push(
        { k: tr(`发射峰 λ_em (S${h.emit_state ?? 1})`, `Emission λ_em (S${h.emit_state ?? 1})`), v: fmtSci(h.lambda_em_nm), u: 'nm' },
        { k: tr('发射能 E_em', 'Emission Energy'), v: fmtSci(h.energy_em_ev), u: 'eV' },
        { k: tr('发射振子强度 f', 'Oscillator Strength f'), v: fmtSci(h.f_em) },
        {
          k: tr('Stokes 位移', 'Stokes Shift'),
          v: h.stokes_nm !== undefined ? `${h.stokes_nm} nm` : tr('需 opt td', 'Needs opt td'),
          u: h.stokes_cm1 !== undefined ? `(${h.stokes_cm1} cm⁻¹)` : '',
        },
        { k: tr('辐射速率 k_r', 'Radiative Rate k_r'), v: fmtSci(h.k_r_s1), u: 's⁻¹' },
        { k: tr('理论辐射寿命 τ₀', 'Radiative Lifetime τ₀'), v: h.tau_ns !== null && h.tau_ns !== undefined ? String(h.tau_ns) : '—', u: 'ns' },
      )
    } else if (sim.kind === 'ecd') {
      items.push(
        {
          k: tr('最强正 Cotton 峰 (+)', 'Strongest (+) Cotton'),
          v: h.pos_peak_x !== null && h.pos_peak_x !== undefined ? `${h.pos_peak_x} ${unitLabel}` : '—',
          u: h.pos_peak_de ? `Δε = +${Number(h.pos_peak_de).toFixed(1)}` : '',
          accent: '#2563eb',
        },
        {
          k: tr('最强负 Cotton 峰 (-)', 'Strongest (-) Cotton'),
          v: h.neg_peak_x !== null && h.neg_peak_x !== undefined ? `${h.neg_peak_x} ${unitLabel}` : '—',
          u: h.neg_peak_de ? `Δε = ${Number(h.neg_peak_de).toFixed(1)}` : '',
          accent: '#dc2626',
        },
        { k: tr('最大 |g_abs|', 'Max |g_abs|'), v: fmtSci(h.max_abs_g) },
        { k: tr('旋光规范', 'Gauge'), v: gauge === 'velocity' ? 'Velocity (R_vel)' : 'Length (R_len)' },
        { k: tr('解析激发态数', 'Parsed States'), v: String(h.n_states ?? sim.states.length) },
      )
    } else if (sim.kind === 'cpl') {
      const signStr = h.cpl_sign === '+' ? '+' : h.cpl_sign === '-' ? '-' : '0'
      items.push(
        { k: tr(`CPL 发射波长 (S${h.emit_state ?? 1})`, `CPL λ_em (S${h.emit_state ?? 1})`), v: fmtSci(h.lambda_em_nm), u: 'nm' },
        {
          k: tr('CPL 信号符号', 'CPL Sign'),
          v: signStr === '+' ? tr('+ (正信号)', '+ (Positive)') : signStr === '-' ? tr('- (负信号)', '- (Negative)') : '0',
          accent: signStr === '+' ? '#2563eb' : signStr === '-' ? '#dc2626' : undefined,
        },
        { k: tr('发光不对称因子 g_lum', 'Dissymmetry g_lum'), v: fmtSci(h.g_lum), accent: '#7c3aed' },
        { k: tr('旋光强度 R (10⁻⁴⁰ cgs)', 'Rotatory R (10⁻⁴⁰ cgs)'), v: fmtSci(gauge === 'velocity' ? h.r_vel : h.r_len) },
        { k: tr('电偶极矩 |μ| (10⁻²⁰)', 'Electric |μ| (10⁻²⁰)'), v: fmtSci(h.mu_cgs), u: 'esu·cm' },
        { k: tr('磁偶极矩 |m| (10⁻²⁰)', 'Magnetic |m| (10⁻²⁰)'), v: fmtSci(h.m_cgs), u: 'erg/G' },
        { k: tr('电-磁夹角 θ_(μ,m)', 'E-M Angle θ_(μ,m)'), v: h.em_angle_deg !== null && h.em_angle_deg !== undefined ? `${h.em_angle_deg}°` : '—' },
        { k: tr('理论辐射寿命 τ₀', 'Lifetime τ₀'), v: h.tau_ns !== null && h.tau_ns !== undefined ? String(h.tau_ns) : '—', u: 'ns' },
      )
    }

    return (
      <div className="desc-kpi-row">
        {items.map((it, i) => (
          <div key={i} className="desc-kpi">
            <div className="k">{it.k}</div>
            <div className="v" style={it.accent ? { color: it.accent } : undefined}>
              {it.v}
              {it.u && <span className="u">{it.u}</span>}
            </div>
          </div>
        ))}
      </div>
    )
  }

  return (
    <div className="card" style={{ height: '100%', width: '100%', minWidth: 0, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
      <div className="card-head">
        <span>🌈 {tr('电子光谱与手性光学光谱 (UV-Vis / 荧光 / CD / CPL)', 'Optical & Chiroptical Spectra (UV-Vis / Fluorescence / CD / CPL)')}</span>
        <div className="spacer" />
        <span className="sub">Gaussian TD-DFT</span>
      </div>

      <div className="tabs">
        <button
          className={tab === 'plot' ? 'active' : ''}
          onClick={() => { setTab('plot'); openSpectra(spectraJobId, 'plot') }}
        >
          📈 {tr('读取与绘制光谱', 'Read & Plot Spectra')}
        </button>
        <button
          className={tab === 'recommend' ? 'active' : ''}
          onClick={() => { setTab('recommend'); openSpectra(spectraJobId, 'recommend') }}
        >
          📝 {tr('按需推荐光谱 .gjf', 'Recommend Spectrum .gjf')}
        </button>
      </div>

      {/* ===================== TAB 1: READ & PLOT ===================== */}
      {tab === 'plot' && (
        <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 12, minHeight: 0 }}>
          {/* Source bar */}
          <div className="desc-toolbar">
            <div className="row" style={{ gap: 6, flexWrap: 'wrap', flex: 1 }}>
              <select
                value={sourceMode === 'job' ? selectedJobId : ''}
                onChange={(e) => {
                  const id = e.target.value
                  if (id) {
                    setSourceMode('job')
                    setSelectedJobId(id)
                    setUploadContent('')
                    setUploadName('')
                    setXMinStr('')
                    setXMaxStr('')
                    setSelectedState(null)
                  }
                }}
                style={{ minWidth: 210 }}
              >
                <option value="">
                  {jobsWithLog.length > 0
                    ? tr('从已完成任务选择 Gaussian 日志…', 'Pick a Gaussian job log…')
                    : tr('(暂无含日志的计算任务)', '(No jobs with logs yet)')}
                </option>
                {jobsWithLog.map((j) => (
                  <option key={j.id} value={j.id}>
                    {j.molecule_name} · {j.spec_label} ({j.status})
                  </option>
                ))}
              </select>

              <label
                className={`desc-upload ${dragOver ? 'dragover' : ''}`}
                onDragOver={(e) => { e.preventDefault(); setDragOver(true) }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => {
                  e.preventDefault()
                  setDragOver(false)
                  handleFileUpload(e.dataTransfer.files?.[0] || null)
                }}
              >
                <input
                  type="file"
                  accept=".log,.out,.txt"
                  style={{ display: 'none' }}
                  onChange={(e) => handleFileUpload(e.target.files?.[0] || null)}
                />
                📂 {tr('上传 / 拖入 Gaussian .log / .out', 'Upload / Drop Gaussian .log / .out')}
              </label>

              <button className="ghost sm" onClick={loadDemo} title={tr('载入内置手性 S1 优化 TD-DFT 示例日志，体验 4 种光谱', 'Load built-in chiral S1-opt TD-DFT demo log to preview all 4 spectra')}>
                ✨ {tr('示例光谱', 'Demo Log')}
              </button>
            </div>

            {sim && (
              <div className="row" style={{ gap: 6, flexWrap: 'wrap' }}>
                <span className="badge">{sim.source_name || uploadName}</span>
                {sim.is_opt_td && (
                  <span className="badge succeeded">
                    opt td ({sim.n_td_steps} {tr('步', 'steps')})
                  </span>
                )}
                {sim.has_rotatory && (
                  <span className="badge">R(vel/len) ✓</span>
                )}
              </div>
            )}
          </div>

          {/* 4 Spectrum Type Switcher Pills */}
          <div className="spec-pills">
            {SPECTRUM_TABS.map((sp) => (
              <button
                key={sp.id}
                className={`spec-pill ${kind === sp.id ? 'active' : ''}`}
                style={kind === sp.id ? { borderColor: sp.color, background: `${sp.color}14`, color: sp.color } : undefined}
                onClick={() => {
                  setKind(sp.id)
                  setXMinStr('')
                  setXMaxStr('')
                }}
              >
                <span>{sp.ico}</span>
                <span>{tr(sp.zh, sp.en)}</span>
              </button>
            ))}
          </div>

          {/* Simulation controls */}
          <div className="spec-controls">
            <label
              className="spec-ctrl"
              title={tr(
                'GaussView 默认采用半峰半宽 HWHM = 0.333 eV（等价于 FWHM = 0.666 eV、σ = 0.400 eV）；Multiwfn 常使用 FWHM = 0.35 eV',
                'GaussView defaults to HWHM = 0.333 eV (FWHM = 0.666 eV, σ = 0.400 eV); Multiwfn often uses FWHM = 0.35 eV',
              )}
            >
              <select
                value={widthMode}
                onChange={(e) => setWidthMode(e.target.value as 'hwhm' | 'fwhm')}
                style={{ width: 96 }}
              >
                <option value="hwhm">HWHM (GV)</option>
                <option value="fwhm">FWHM</option>
              </select>
              <input
                type="number"
                step="0.01"
                min="0.03"
                max={widthMode === 'hwhm' ? 1.0 : 2.0}
                value={Number((widthMode === 'hwhm' ? fwhmEv / 2 : fwhmEv).toFixed(3))}
                onChange={(e) => {
                  const v = Number(e.target.value)
                  if (!Number.isFinite(v) || v <= 0) return
                  const nextFwhm = widthMode === 'hwhm' ? v * 2 : v
                  setFwhmEv(Math.max(0.05, Math.min(2.0, Number(nextFwhm.toFixed(4)))))
                }}
                style={{ width: 68 }}
              />
              <span className="muted" style={{ fontSize: 11 }}>
                eV (σ={(fwhmEv / (2 * Math.sqrt(Math.log(2)))).toFixed(3)})
              </span>
            </label>
            <div className="row" style={{ gap: 4 }}>
              <button
                className={`sm ${Math.abs(fwhmEv - 0.666) < 0.01 ? 'primary' : 'ghost'}`}
                onClick={() => { setWidthMode('hwhm'); setFwhmEv(0.666) }}
                title={tr('切换为 GaussView 默认展宽 (HWHM = 0.333 eV, σ = 0.400 eV)', 'GaussView default broadening (HWHM = 0.333 eV, σ = 0.400 eV)')}
              >
                GaussView (0.333)
              </button>
              <button
                className={`sm ${Math.abs(fwhmEv - 0.35) < 0.01 ? 'primary' : 'ghost'}`}
                onClick={() => { setWidthMode('fwhm'); setFwhmEv(0.35) }}
                title={tr('切换为高分辨 / Multiwfn 展宽 (FWHM = 0.35 eV, σ = 0.210 eV)', 'High-resolution / Multiwfn broadening (FWHM = 0.35 eV, σ = 0.210 eV)')}
              >
                {tr('高分辨 (0.35)', 'High-Res (0.35)')}
              </button>
            </div>
            <label className="spec-ctrl">
              <span>{tr('展宽线型', 'Lineshape')}</span>
              <select value={lineshape} onChange={(e) => setLineshape(e.target.value as 'gaussian' | 'lorentzian')}>
                <option value="gaussian">Gaussian</option>
                <option value="lorentzian">Lorentzian</option>
              </select>
            </label>
            <label className="spec-ctrl">
              <span>{tr('横坐标', 'X-Axis')}</span>
              <select
                value={xUnit}
                onChange={(e) => {
                  setXUnit(e.target.value as 'nm' | 'ev' | 'cm1')
                  setXMinStr('')
                  setXMaxStr('')
                }}
              >
                <option value="nm">{tr('波长 (nm)', 'Wavelength (nm)')}</option>
                <option value="ev">{tr('能量 (eV)', 'Energy (eV)')}</option>
                <option value="cm1">{tr('波数 (cm⁻¹)', 'Wavenumber (cm⁻¹)')}</option>
              </select>
            </label>
            <label className="spec-ctrl" title={tr('与实验谱校准的整体能量平移 (eV)', 'Rigid energy calibration shift (eV)')}>
              <span>ΔE (eV)</span>
              <input
                type="number"
                step="0.05"
                min="-2"
                max="2"
                value={shiftEv}
                onChange={(e) => setShiftEv(Number(e.target.value) || 0)}
                style={{ width: 64 }}
              />
            </label>
            <label className="spec-ctrl">
              <span>X {tr('范围', 'Range')}</span>
              <div className="row" style={{ gap: 4 }}>
                <input
                  type="number"
                  placeholder={tr('自动', 'Auto')}
                  value={xMinStr}
                  onChange={(e) => setXMinStr(e.target.value)}
                  style={{ width: 64 }}
                />
                <span className="muted">–</span>
                <input
                  type="number"
                  placeholder={tr('自动', 'Auto')}
                  value={xMaxStr}
                  onChange={(e) => setXMaxStr(e.target.value)}
                  style={{ width: 64 }}
                />
              </div>
            </label>

            {(kind === 'ecd' || kind === 'cpl') && (
              <label className="spec-ctrl">
                <span>{tr('规范', 'Gauge')}</span>
                <select value={gauge} onChange={(e) => setGauge(e.target.value as 'velocity' | 'length')}>
                  <option value="velocity">{tr('速度规范 R(vel) (推荐)', 'Velocity R(vel) (Rec.)')}</option>
                  <option value="length">{tr('长度规范 R(len)', 'Length R(len)')}</option>
                </select>
              </label>
            )}

            {(kind === 'fluorescence' || kind === 'cpl') && (
              <>
                <label className="spec-ctrl">
                  <span>{tr('发射态', 'Emit State')}</span>
                  <select value={emitState} onChange={(e) => setEmitState(Number(e.target.value))}>
                    {(sim?.states || [{ state: 1 }]).slice(0, 10).map((s) => (
                      <option key={s.state} value={s.state}>S{s.state}</option>
                    ))}
                    <option value={0}>{tr('全部态叠加', 'All states')}</option>
                  </select>
                </label>
                <label className="spec-ctrl" title={tr('溶剂折射率 n（用于计算溶液辐射速率 k_r ∝ n²）', 'Solvent refractive index n (scales k_r by n²)')}>
                  <span>n</span>
                  <input
                    type="number"
                    step="0.01"
                    min="1.0"
                    max="2.5"
                    value={refractiveIdx}
                    onChange={(e) => setRefractiveIdx(Math.max(1.0, Number(e.target.value) || 1.0))}
                    style={{ width: 58 }}
                  />
                </label>
              </>
            )}

            <label className="spec-check">
              <input type="checkbox" checked={showSticks} onChange={(e) => setShowSticks(e.target.checked)} />
              <span>{tr('棒状跃迁', 'Sticks')}</span>
            </label>
            <label className="spec-check">
              <input type="checkbox" checked={showPeaks} onChange={(e) => setShowPeaks(e.target.checked)} />
              <span>{tr('峰标注', 'Peaks')}</span>
            </label>
            <label className="spec-check">
              <input type="checkbox" checked={showGrid} onChange={(e) => setShowGrid(e.target.checked)} />
              <span>{tr('网格线', 'Grid')}</span>
            </label>
            <label className="spec-check">
              <input type="checkbox" checked={showFill} onChange={(e) => setShowFill(e.target.checked)} />
              <span>{tr('阴影', 'Fill')}</span>
            </label>
            <label className="spec-check">
              <input type="checkbox" checked={showTitle} onChange={(e) => setShowTitle(e.target.checked)} />
              <span>{tr('标题', 'Title')}</span>
            </label>
          </div>

          {plotErr && <div className="err-text">{plotErr}</div>}

          {/* Warnings + quick jump to Tab 2 */}
          {sim && sim.warnings.length > 0 && (
            <div className="desc-warn">
              {sim.warnings.map((w, i) => <div key={i}>⚠ {w}</div>)}
              <div>
                <button
                  className="sm"
                  style={{ marginTop: 4 }}
                  onClick={() => {
                    const p = presets.find((x) => x.id === kind)
                    if (p) selectPreset(p)
                    else setRecKind(kind)
                    setTab('recommend')
                  }}
                >
                  📝 {tr(`去生成推荐的 ${activeTabMeta.zh} 输入文件 (.gjf) →`, `Generate Recommended ${activeTabMeta.en} .gjf →`)}
                </button>
              </div>
            </div>
          )}

          {/* Empty state */}
          {!hasSource && !plotBusy && (
            <div className="placeholder" style={{ minHeight: 280 }}>
              <div className="big">🌈</div>
              <div style={{ fontWeight: 600, color: 'var(--text)' }}>
                {tr('上传 Gaussian TD-DFT 日志 (.log / .out) 或选择已有任务', 'Upload a Gaussian TD-DFT log (.log / .out) or pick a completed job')}
              </div>
              <div className="muted" style={{ maxWidth: 520 }}>
                {tr(
                  '自动解析激发能、振子强度 f、电/磁跃迁偶极矩 (|μ|, |m|, θ)、旋光强度 R(velocity)/R(length) 与轨道跃迁贡献，一键绘制 UV-Vis、荧光、CD (ECD) 和 CPL 光谱。',
                  'Automatically extracts excitation energies, oscillator strengths f, electric/magnetic dipoles (|μ|, |m|, θ), R(velocity)/R(length), and MO contributions to plot UV-Vis, Fluorescence, CD (ECD), and CPL spectra.',
                )}
              </div>
              <div className="row" style={{ gap: 10, marginTop: 6 }}>
                <button className="primary" onClick={loadDemo}>
                  ✨ {tr('载入示例光谱体验', 'Load Demo Spectrum')}
                </button>
                <button onClick={() => setTab('recommend')}>
                  📝 {tr('还没有日志文件？按光谱推荐 .gjf →', 'Need a .gjf first? Open Input Advisor →')}
                </button>
              </div>
            </div>
          )}

          {plotBusy && !sim && (
            <div className="placeholder" style={{ minHeight: 220 }}>
              <div className="muted">{tr('正在解析并模拟光谱…', 'Parsing and simulating spectrum…')}</div>
            </div>
          )}

          {/* KPI Strip */}
          {sim && renderKpis()}

          {/* Interactive SVG Chart Card */}
          {sim && chart && (
            <div className="desc-card">
              <div className="desc-card-head">
                <span>
                  {activeTabMeta.ico} {tr(activeTabMeta.zh, activeTabMeta.en)}
                  {sim.route && <span className="muted mono" style={{ marginLeft: 8, fontWeight: 400 }}>{sim.route}</span>}
                </span>
                <div className="row" style={{ gap: 6 }}>
                  <button className="ghost sm" onClick={exportSvg}>⬇ SVG</button>
                  <button className="ghost sm" onClick={exportPng}>⬇ PNG</button>
                  <button className="ghost sm" onClick={() => exportCsv('curve')}>⬇ {tr('曲线 CSV', 'Curve CSV')}</button>
                  <button className="ghost sm" onClick={() => exportCsv('states')}>⬇ {tr('跃迁表 CSV', 'States CSV')}</button>
                </div>
              </div>

              {/* Chart size & aspect-ratio bar */}
              <div className="spec-size-bar">
                <span className="muted" style={{ fontSize: 11.5, fontWeight: 600 }}>
                  📐 {tr('谱图尺寸:', 'Chart Size:')}
                </span>
                <label className="spec-ctrl">
                  <span>{tr('宽', 'W')}</span>
                  <input
                    type="number"
                    min={360}
                    max={2000}
                    step={20}
                    value={chartWidth}
                    onChange={(e) => {
                      const v = Number(e.target.value)
                      if (Number.isFinite(v)) setChartWidth(Math.max(360, Math.min(2000, Math.round(v))))
                    }}
                    style={{ width: 66 }}
                  />
                </label>
                <span className="muted">×</span>
                <label className="spec-ctrl">
                  <span>{tr('高', 'H')}</span>
                  <input
                    type="number"
                    min={240}
                    max={1200}
                    step={20}
                    value={chartHeight}
                    onChange={(e) => {
                      const v = Number(e.target.value)
                      if (Number.isFinite(v)) setChartHeight(Math.max(240, Math.min(1200, Math.round(v))))
                    }}
                    style={{ width: 66 }}
                  />
                </label>
                <span className="muted" style={{ fontSize: 11 }}>px</span>
                <div className="row" style={{ gap: 4, flexWrap: 'wrap' }}>
                  {[
                    { zh: 'Origin 论文', en: 'Origin', w: 680, h: 520 },
                    { zh: '宽版', en: 'Wide', w: 880, h: 420 },
                    { zh: '方形', en: 'Square', w: 600, h: 600 },
                    { zh: '超宽', en: 'Banner', w: 1120, h: 420 },
                  ].map((pr) => (
                    <button
                      key={pr.en}
                      className={`sm ${chartWidth === pr.w && chartHeight === pr.h ? 'primary' : 'ghost'}`}
                      onClick={() => { setChartWidth(pr.w); setChartHeight(pr.h) }}
                      title={`${pr.w} × ${pr.h} px`}
                    >
                      {tr(pr.zh, pr.en)}
                    </button>
                  ))}
                </div>
                <label className="spec-check" style={{ marginLeft: 'auto' }} title={tr('按比例自适应面板宽度显示（导出仍保持设定像素尺寸）', 'Scale chart to fit panel width (exports still use exact W×H px)')}>
                  <input type="checkbox" checked={fitWidth} onChange={(e) => setFitWidth(e.target.checked)} />
                  <span>{tr('自适应宽', 'Fit Width')}</span>
                </label>
              </div>

              {/* Typography & stroke-weight bar */}
              <div className="spec-size-bar">
                <span className="muted" style={{ fontSize: 11.5, fontWeight: 600 }}>
                  🔤 {tr('字体与线条:', 'Font & Lines:')}
                </span>
                <label className="spec-ctrl">
                  <span>{tr('字体', 'Font')}</span>
                  <select
                    value={chartFontFamily}
                    onChange={(e) => setChartFontFamily(e.target.value)}
                    style={{ maxWidth: 158 }}
                  >
                    {CHART_FONTS.map((f) => (
                      <option key={f.value} value={f.value}>{tr(f.zh, f.en)}</option>
                    ))}
                  </select>
                </label>
                <label className="spec-ctrl">
                  <span>{tr('字号', 'Size')}</span>
                  <input
                    type="number"
                    min={8}
                    max={28}
                    step={1}
                    value={chartFontSize}
                    onChange={(e) => {
                      const v = Number(e.target.value)
                      if (Number.isFinite(v)) setChartFontSize(Math.max(8, Math.min(28, Math.round(v))))
                    }}
                    style={{ width: 54 }}
                  />
                  <span className="muted" style={{ fontSize: 11 }}>px</span>
                </label>
                <label className="spec-ctrl">
                  <span>{tr('字重', 'Weight')}</span>
                  <select value={chartFontWeight} onChange={(e) => setChartFontWeight(e.target.value)}>
                    <option value="400">{tr('常规 (400)', 'Regular (400)')}</option>
                    <option value="500">{tr('中等 (500)', 'Medium (500)')}</option>
                    <option value="600">{tr('半粗 (600)', 'SemiBold (600)')}</option>
                    <option value="700">{tr('加粗 (700)', 'Bold (700)')}</option>
                    <option value="800">{tr('特粗 (800)', 'ExtraBold (800)')}</option>
                  </select>
                </label>
                <label className="spec-ctrl" title={tr('光谱曲线线条粗细', 'Spectrum curve stroke width')}>
                  <span>{tr('曲线', 'Curve')}</span>
                  <input
                    type="number"
                    min={0.6}
                    max={6.0}
                    step={0.2}
                    value={chartLineWidth}
                    onChange={(e) => {
                      const v = Number(e.target.value)
                      if (Number.isFinite(v)) setChartLineWidth(Math.max(0.6, Math.min(6.0, Number(v.toFixed(1)))))
                    }}
                    style={{ width: 54 }}
                  />
                </label>
                <label className="spec-ctrl" title={tr('纯黑外框与刻度线粗细', 'Black box border & tick stroke width')}>
                  <span>{tr('边框', 'Axis')}</span>
                  <input
                    type="number"
                    min={0.8}
                    max={5.0}
                    step={0.2}
                    value={chartAxisWidth}
                    onChange={(e) => {
                      const v = Number(e.target.value)
                      if (Number.isFinite(v)) setChartAxisWidth(Math.max(0.8, Math.min(5.0, Number(v.toFixed(1)))))
                    }}
                    style={{ width: 54 }}
                  />
                </label>
                <label className="spec-ctrl">
                  <span>{tr('配色', 'Color')}</span>
                  <select value={curveColorMode} onChange={(e) => setCurveColorMode(e.target.value)}>
                    {CURVE_COLORS.map((c) => (
                      <option key={c.id} value={c.id}>{tr(c.zh, c.en)}</option>
                    ))}
                  </select>
                </label>
              </div>

              <div className="spec-chart-wrap">
                <div className="spec-chart-stage">
                  <div
                    className={`spec-chart-box ${resizing ? 'resizing' : ''}`}
                    style={fitWidth ? { width: '100%' } : { width: chart.W, height: chart.H }}
                  >
                    <svg
                      ref={svgRef}
                      xmlns="http://www.w3.org/2000/svg"
                      width={chart.W}
                      height={chart.H}
                      viewBox={`0 0 ${chart.W} ${chart.H}`}
                      style={
                        fitWidth
                          ? { width: '100%', height: 'auto', display: 'block', userSelect: 'none' }
                          : { width: `${chart.W}px`, height: `${chart.H}px`, display: 'block', userSelect: 'none' }
                      }
                      onMouseMove={handleSvgMove}
                      onMouseLeave={() => setHoverIdx(null)}
                    >
                  <defs>
                    <linearGradient id="specFillMain" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="0%" stopColor={activeCurveColor} stopOpacity="0.22" />
                      <stop offset="100%" stopColor={activeCurveColor} stopOpacity="0.02" />
                    </linearGradient>
                    <clipPath id="specClipPos">
                      <rect x={chart.pad.l} y={chart.pad.t} width={chart.pw} height={Math.max(0, chart.yZero - chart.pad.t)} />
                    </clipPath>
                    <clipPath id="specClipNeg">
                      <rect x={chart.pad.l} y={chart.yZero} width={chart.pw} height={Math.max(0, chart.H - chart.pad.b - chart.yZero)} />
                    </clipPath>
                    <clipPath id="specClipPlot">
                      <rect x={chart.pad.l} y={chart.pad.t} width={chart.pw} height={chart.ph} />
                    </clipPath>
                  </defs>

                  {/* Clean stark white plot background (Origin / journal publication style) */}
                  <rect x="0" y="0" width={chart.W} height={chart.H} fill="#ffffff" />

                  {/* Optional chart title (OFF by default to match journal style) */}
                  {showTitle && (
                    <text
                      x={chart.pad.l + chart.pw / 2}
                      y={Math.round(chart.titleFs * 1.15 + 4)}
                      textAnchor="middle"
                      fontSize={chart.titleFs}
                      fontWeight={chartFontWeight}
                      fill="#000000"
                      fontFamily={chartFontFamily}
                    >
                      {`${sim.source_name || 'Spectrum'} — ${kind.toUpperCase()} (HWHM ${(fwhmEv / 2).toFixed(3)} eV)`}
                    </text>
                  )}

                  {/* Optional background gridlines (OFF by default) */}
                  {showGrid && chart.yTicks.map((t, i) => (
                    <line
                      key={`yg-${i}`}
                      x1={chart.pad.l}
                      y1={chart.sy(t)}
                      x2={chart.W - chart.pad.r}
                      y2={chart.sy(t)}
                      stroke={t === 0 ? '#64748b' : '#e2e8f0'}
                      strokeWidth={t === 0 ? 1 : 0.9}
                      strokeDasharray={t === 0 ? undefined : '3,3'}
                    />
                  ))}
                  {showGrid && chart.xTicks.map((t, i) => (
                    <line
                      key={`xg-${i}`}
                      x1={chart.sx(t)}
                      y1={chart.pad.t}
                      x2={chart.sx(t)}
                      y2={chart.H - chart.pad.b}
                      stroke="#e2e8f0"
                      strokeWidth="0.9"
                      strokeDasharray="3,3"
                    />
                  ))}

                  {/* Subtle y=0 baseline only when sticks are shown on a signed spectrum */}
                  {!showGrid && sim.signed && showSticks && (
                    <line
                      x1={chart.pad.l}
                      y1={chart.yZero}
                      x2={chart.W - chart.pad.r}
                      y2={chart.yZero}
                      stroke="#94a3b8"
                      strokeWidth="0.9"
                    />
                  )}

                  {/* Curve & optional shading / sticks clipped cleanly to plot box */}
                  <g clipPath="url(#specClipPlot)">
                    {showFill && (
                      sim.signed && curveColorMode === 'signed' ? (
                        <>
                          <path d={chart.areaPath} fill="#2563eb" fillOpacity="0.14" clipPath="url(#specClipPos)" />
                          <path d={chart.areaPath} fill="#dc2626" fillOpacity="0.14" clipPath="url(#specClipNeg)" />
                        </>
                      ) : (
                        <path d={chart.areaPath} fill="url(#specFillMain)" />
                      )
                    )}

                    {/* Stick transitions */}
                    {showSticks && chart.stickLines.map((st) => {
                      const isSel = selectedState === st.state
                      const col =
                        curveColorMode === 'signed' && sim.signed
                          ? (st.y >= 0 ? '#2563eb' : '#dc2626')
                          : '#475569'
                      return (
                        <g key={`st-${st.state}`} style={{ cursor: 'pointer' }} onClick={() => setSelectedState(isSel ? null : st.state)}>
                          <line
                            x1={st.px}
                            y1={chart.yZero}
                            x2={st.px}
                            y2={st.yEnd}
                            stroke={isSel ? '#d97706' : col}
                            strokeWidth={isSel ? Math.max(2.4, chart.lw * 1.25) : Math.max(1.1, chart.lw * 0.65)}
                            strokeOpacity={isSel ? 1 : 0.72}
                          />
                        </g>
                      )
                    })}

                    {/* Main broadened curve */}
                    {sim.signed && curveColorMode === 'signed' ? (
                      <>
                        <path d={chart.linePath} fill="none" stroke="#1d4ed8" strokeWidth={chart.lw} strokeLinejoin="round" strokeLinecap="round" clipPath="url(#specClipPos)" />
                        <path d={chart.linePath} fill="none" stroke="#dc2626" strokeWidth={chart.lw} strokeLinejoin="round" strokeLinecap="round" clipPath="url(#specClipNeg)" />
                      </>
                    ) : (
                      <path d={chart.linePath} fill="none" stroke={activeCurveColor} strokeWidth={chart.lw} strokeLinejoin="round" strokeLinecap="round" />
                    )}
                  </g>

                  {/* Peak annotations (optional) */}
                  {showPeaks && chart.labelPeaks.map((pk, i) => {
                    const isNeg = pk.sign < 0
                    const col =
                      curveColorMode === 'signed' && sim.signed
                        ? (isNeg ? '#dc2626' : '#1d4ed8')
                        : '#000000'
                    const peakFs = Math.max(9, Math.round(chart.tickFs * 0.9))
                    const ty = isNeg
                      ? Math.min(chart.H - chart.pad.b - 4, pk.py + peakFs + 4)
                      : Math.max(chart.pad.t + peakFs, pk.py - 7)
                    return (
                      <g key={`pk-${i}`}>
                        <circle cx={pk.px} cy={pk.py} r={Math.max(2.2, chart.lw * 1.15)} fill={col} />
                        <text
                          x={pk.px}
                          y={ty}
                          textAnchor="middle"
                          fontSize={peakFs}
                          fontWeight={chartFontWeight}
                          fill={col}
                          fontFamily={chartFontFamily}
                        >
                          {pk.x.toFixed(1)}
                        </text>
                      </g>
                    )
                  })}

                  {/* Crisp pure-black 4-sided Origin box frame */}
                  <rect
                    x={chart.pad.l}
                    y={chart.pad.t}
                    width={chart.pw}
                    height={chart.ph}
                    fill="none"
                    stroke="#000000"
                    strokeWidth={chart.aw}
                    shapeRendering="crispEdges"
                  />

                  {/* Left Y-axis outward minor & major ticks + pure-black bold labels */}
                  {chart.yMinorTicks.map((mt, i) => (
                    <line
                      key={`ym-${i}`}
                      x1={chart.pad.l}
                      y1={chart.sy(mt)}
                      x2={chart.pad.l - 4}
                      y2={chart.sy(mt)}
                      stroke="#000000"
                      strokeWidth={Math.max(1, chart.aw * 0.85)}
                      shapeRendering="crispEdges"
                    />
                  ))}
                  {chart.yTicks.map((t, i) => (
                    <g key={`yt-${i}`}>
                      <line
                        x1={chart.pad.l}
                        y1={chart.sy(t)}
                        x2={chart.pad.l - 7}
                        y2={chart.sy(t)}
                        stroke="#000000"
                        strokeWidth={chart.aw}
                        shapeRendering="crispEdges"
                      />
                      <text
                        x={chart.pad.l - 11}
                        y={chart.sy(t) + Math.round(chart.tickFs * 0.35)}
                        textAnchor="end"
                        fontSize={chart.tickFs}
                        fontWeight={chartFontWeight}
                        fill="#000000"
                        fontFamily={chartFontFamily}
                      >
                        {formatAxisTick(t)}
                      </text>
                    </g>
                  ))}

                  {/* Bottom X-axis outward minor & major ticks + pure-black bold labels */}
                  {chart.xMinorTicks.map((mt, i) => (
                    <line
                      key={`xm-${i}`}
                      x1={chart.sx(mt)}
                      y1={chart.H - chart.pad.b}
                      x2={chart.sx(mt)}
                      y2={chart.H - chart.pad.b + 4}
                      stroke="#000000"
                      strokeWidth={Math.max(1, chart.aw * 0.85)}
                      shapeRendering="crispEdges"
                    />
                  ))}
                  {chart.xTicks.map((t, i) => (
                    <g key={`xt-${i}`}>
                      <line
                        x1={chart.sx(t)}
                        y1={chart.H - chart.pad.b}
                        x2={chart.sx(t)}
                        y2={chart.H - chart.pad.b + 7}
                        stroke="#000000"
                        strokeWidth={chart.aw}
                        shapeRendering="crispEdges"
                      />
                      <text
                        x={chart.sx(t)}
                        y={chart.H - chart.pad.b + Math.round(chart.tickFs * 1.15 + 10)}
                        textAnchor="middle"
                        fontSize={chart.tickFs}
                        fontWeight={chartFontWeight}
                        fill="#000000"
                        fontFamily={chartFontFamily}
                      >
                        {formatAxisTick(t)}
                      </text>
                    </g>
                  ))}

                  {/* Hover crosshair */}
                  {hoverPt && (
                    <g pointerEvents="none">
                      <line
                        x1={chart.sx(hoverPt.x)}
                        y1={chart.pad.t}
                        x2={chart.sx(hoverPt.x)}
                        y2={chart.H - chart.pad.b}
                        stroke="#64748b"
                        strokeWidth="1"
                        strokeDasharray="4,3"
                      />
                      <circle
                        cx={chart.sx(hoverPt.x)}
                        cy={chart.sy(hoverPt.y)}
                        r="4.5"
                        fill="#ffffff"
                        stroke={activeCurveColor}
                        strokeWidth={chart.lw}
                      />
                    </g>
                  )}

                  {/* Pure-black bold Origin axis labels */}
                  <text
                    x={chart.pad.l + chart.pw / 2}
                    y={chart.H - Math.round(chart.fs * 0.35 + 4)}
                    textAnchor="middle"
                    fontSize={chart.titleFs}
                    fontWeight={chartFontWeight}
                    fill="#000000"
                    fontFamily={chartFontFamily}
                  >
                    {xUnit === 'nm'
                      ? 'Wavelength (nm)'
                      : xUnit === 'ev'
                        ? 'Energy (eV)'
                        : 'Wavenumber (cm⁻¹)'}
                  </text>
                  <text
                    x={Math.round(chart.titleFs * 1.05 + 6)}
                    y={chart.pad.t + chart.ph / 2}
                    textAnchor="middle"
                    fontSize={chart.titleFs}
                    fontWeight={chartFontWeight}
                    fill="#000000"
                    fontFamily={chartFontFamily}
                    transform={`rotate(-90 ${Math.round(chart.titleFs * 1.05 + 6)} ${chart.pad.t + chart.ph / 2})`}
                  >
                    {yAxisTitle}
                  </text>

                  {/* Secondary Right Y-Axis for Stick Values (pure-black outward ticks matching Origin) */}
                  {showSticks && (
                    <g>
                      {chart.rMinorTicks.map((mt, i) => (
                        <line
                          key={`rym-${i}`}
                          x1={chart.W - chart.pad.r}
                          y1={chart.syRight(mt)}
                          x2={chart.W - chart.pad.r + 4}
                          y2={chart.syRight(mt)}
                          stroke="#000000"
                          strokeWidth={Math.max(1, chart.aw * 0.85)}
                          shapeRendering="crispEdges"
                        />
                      ))}
                      {chart.rTicks.map((rt, i) => (
                        <g key={`ry-${i}`}>
                          <line
                            x1={chart.W - chart.pad.r}
                            y1={chart.syRight(rt)}
                            x2={chart.W - chart.pad.r + 7}
                            y2={chart.syRight(rt)}
                            stroke="#000000"
                            strokeWidth={chart.aw}
                            shapeRendering="crispEdges"
                          />
                          <text
                            x={chart.W - chart.pad.r + 11}
                            y={chart.syRight(rt) + Math.round(chart.tickFs * 0.35)}
                            textAnchor="start"
                            fontSize={chart.tickFs}
                            fontWeight={chartFontWeight}
                            fill="#000000"
                            fontFamily={chartFontFamily}
                          >
                            {formatAxisTick(rt)}
                          </text>
                        </g>
                      ))}
                      <text
                        x={chart.W - Math.round(chart.titleFs * 1.0 + 4)}
                        y={chart.pad.t + chart.ph / 2}
                        textAnchor="middle"
                        fontSize={chart.titleFs}
                        fontWeight={chartFontWeight}
                        fill="#000000"
                        fontFamily={chartFontFamily}
                        transform={`rotate(90 ${chart.W - Math.round(chart.titleFs * 1.0 + 4)} ${chart.pad.t + chart.ph / 2})`}
                      >
                        {sim.signed
                          ? (gauge === 'velocity' ? 'R_vel (10⁻⁴⁰ cgs)' : 'R_len (10⁻⁴⁰ cgs)')
                          : 'Oscillator Strength (f)'}
                      </text>
                    </g>
                  )}
                </svg>
                    <div
                      className="spec-resize-handle"
                      onPointerDown={startDragResize}
                      title={tr('按住拖拽自由调整谱图宽高', 'Drag corner to freely resize spectrum chart')}
                    >
                      ↘
                    </div>
                  </div>
                </div>

                {/* Live cursor readout bar */}
                <div className="spec-readout">
                  {hoverPt ? (
                    <span>
                      <b>{hoverPt.x.toFixed(2)} {unitLabel}</b> · y = <b>{fmtSci(hoverPt.y)}</b> ({sim.y_unit})
                    </span>
                  ) : (
                    <span className="muted">
                      {tr('悬停曲线查看坐标 · 拖拽右下角 ↘ 可自由缩放尺寸 · 点击棒状跃迁或表格行可高亮激发态。', 'Hover curve for coordinates · Drag ↘ corner to resize · Click stick or table row to highlight state.')}
                    </span>
                  )}
                  <span className="muted mono" style={{ marginLeft: 'auto', fontSize: 11 }}>
                    {chart.W}×{chart.H} px
                  </span>
                  {selectedState !== null && (
                    <span className="badge">
                      S{selectedState} {tr('已高亮', 'highlighted')}
                    </span>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Excited States & Transitions Table */}
          {sim && sim.states.length > 0 && (
            <div className="desc-card">
              <div className="desc-card-head">
                <span>{tr('激发态跃迁明细表', 'Excited-State Transitions Table')}</span>
                <span className="muted">{sim.states.length} {tr('个激发态', 'states')}</span>
              </div>
              <div className="desc-table-wrap">
                <table className="desc-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>{tr('对称性', 'Sym')}</th>
                      <th>E (eV)</th>
                      <th>λ (nm)</th>
                      <th>ν̃ (cm⁻¹)</th>
                      <th>f</th>
                      <th>R_vel</th>
                      <th>R_len</th>
                      <th>|μ| (10⁻²⁰)</th>
                      <th>|m| (10⁻²⁰)</th>
                      <th>θ (°)</th>
                      <th>g_vel</th>
                      <th>k_r (s⁻¹)</th>
                      <th>τ₀ (ns)</th>
                      <th>{tr('主要轨道跃迁', 'Major Transitions')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sim.states.map((st) => {
                      const isSel = selectedState === st.state
                      return (
                        <tr
                          key={st.state}
                          className={isSel ? 'hg-row-active' : ''}
                          style={{ cursor: 'pointer' }}
                          onClick={() => setSelectedState(isSel ? null : st.state)}
                        >
                          <td className="mono"><b>S{st.state}</b></td>
                          <td className="mono">{st.symmetry}</td>
                          <td className="mono">{st.energy_ev.toFixed(4)}</td>
                          <td className="mono"><b>{st.wavelength_nm.toFixed(2)}</b></td>
                          <td className="mono">{st.wavenumber_cm1.toFixed(0)}</td>
                          <td className="mono">{st.f.toFixed(4)}</td>
                          <td className={`mono ${st.r_vel !== null ? (st.r_vel >= 0 ? 'charge-pos' : 'charge-neg') : ''}`}>
                            {st.r_vel !== null ? st.r_vel.toFixed(2) : '—'}
                          </td>
                          <td className={`mono ${st.r_len !== null ? (st.r_len >= 0 ? 'charge-pos' : 'charge-neg') : ''}`}>
                            {st.r_len !== null ? st.r_len.toFixed(2) : '—'}
                          </td>
                          <td className="mono">{st.mu_cgs.toFixed(1)}</td>
                          <td className="mono">{st.m_cgs !== null ? st.m_cgs.toFixed(3) : '—'}</td>
                          <td className="mono">{st.em_angle_deg !== null ? st.em_angle_deg.toFixed(1) : '—'}</td>
                          <td className={`mono ${st.g_vel !== null ? (st.g_vel >= 0 ? 'charge-pos' : 'charge-neg') : ''}`}>
                            {st.g_vel !== null ? fmtSci(st.g_vel) : '—'}
                          </td>
                          <td className="mono">{st.k_r_s1 > 0 ? fmtSci(st.k_r_s1) : '—'}</td>
                          <td className="mono">{st.tau_ns !== null ? st.tau_ns.toFixed(2) : '—'}</td>
                          <td className="mono">{st.mo_summary || '—'}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}

      {/* ===================== TAB 2: RECOMMEND .GJF ===================== */}
      {tab === 'recommend' && (
        <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 12, minHeight: 0 }}>
          {/* Step 1: Pick target spectrum */}
          <div className="spec-preset-grid">
            {(presets.length > 0 ? presets : []).map((p) => {
              const meta = SPECTRUM_TABS.find((t) => t.id === p.id)
              const active = recKind === p.id
              return (
                <div
                  key={p.id}
                  className={`spec-preset-card ${active ? 'active' : ''}`}
                  style={active && meta ? { borderColor: meta.color, boxShadow: `0 0 0 2px ${meta.color}22` } : undefined}
                  onClick={() => selectPreset(p)}
                >
                  <div className="row" style={{ gap: 6, marginBottom: 4 }}>
                    <span style={{ fontSize: 16 }}>{meta?.ico || '🌈'}</span>
                    <b style={{ fontSize: 13 }}>{lang === 'en' ? p.label_en : p.label_zh}</b>
                  </div>
                  <div className="muted" style={{ fontSize: 11.5, lineHeight: 1.45 }}>
                    {lang === 'en' ? p.summary_en : p.summary_zh}
                  </div>
                  <div className="spec-preset-out">
                    {tr('输出：', 'Outputs: ')}{lang === 'en' ? p.key_outputs_en : p.key_outputs_zh}
                  </div>
                </div>
              )
            })}
          </div>

          {/* Step 2: Molecule & options */}
          <div className="desc-card">
            <div className="desc-card-head">
              <span>{tr('目标分子与计算参数', 'Target Molecule & Parameters')}</span>
              {recResult && (
                <span className="badge succeeded">
                  {recResult.spec.label} {recResult.basis_valid ? '✓' : '⚠'}
                </span>
              )}
            </div>
            <div style={{ padding: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div className="hg-form-grid-4">
                <label className="field">
                  <span className="lbl">{tr('目标分子', 'Molecule')}</span>
                  <select
                    value={recMolId}
                    onChange={(e) => {
                      const id = e.target.value
                      setRecMolId(id)
                      const m = moleculeList.find((x) => x.id === id)
                      if (m) {
                        setRecCharge(m.charge)
                        setRecMult(m.multiplicity)
                      }
                    }}
                  >
                    {moleculeList.length === 0 && (
                      <option value="">{tr('(请先在建模页导入分子)', '(Import a molecule first)')}</option>
                    )}
                    {moleculeList.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name || m.id} ({m.formula}, {m.natoms}{tr('原子', ' atoms')})
                      </option>
                    ))}
                  </select>
                </label>

                <label className="field">
                  <span className="lbl">{tr('精度档位', 'Accuracy Tier')}</span>
                  <select value={recAccuracy} onChange={(e) => setRecAccuracy(e.target.value as 'fast' | 'standard' | 'high')}>
                    <option value="fast">{tr('快速 (Def2SVP)', 'Fast (Def2SVP)')}</option>
                    <option value="standard">{tr('标准 (推荐)', 'Standard (Recommended)')}</option>
                    <option value="high">{tr('高精度 (范围分离 / Def2TZVP)', 'High (Range-separated / Def2TZVP)')}</option>
                  </select>
                </label>

                <label className="field">
                  <span className="lbl">{tr('溶剂 (SCRF/PCM)', 'Solvent (SCRF/PCM)')}</span>
                  <select value={recSolvent} onChange={(e) => setRecSolvent(e.target.value)}>
                    <option value="">{tr('气相 (Gas)', 'Gas phase')}</option>
                    {(catalog?.solvents || []).map((s) => <option key={s} value={s}>{s}</option>)}
                  </select>
                </label>

                <label className="field">
                  <span className="lbl">
                    nstates{(recKind === 'fluorescence' || recKind === 'cpl') ? ' / root' : ''}
                  </span>
                  <div className="row">
                    <input
                      type="number"
                      min={1}
                      max={100}
                      value={recNstates}
                      onChange={(e) => setRecNstates(Math.max(1, Number(e.target.value) || 6))}
                      style={{ flex: 1 }}
                    />
                    {(recKind === 'fluorescence' || recKind === 'cpl') && (
                      <input
                        type="number"
                        min={1}
                        max={20}
                        value={recRoot}
                        onChange={(e) => setRecRoot(Math.max(1, Number(e.target.value) || 1))}
                        style={{ width: 64 }}
                        title="root="
                      />
                    )}
                  </div>
                </label>

                <label className="field">
                  <span className="lbl">{tr('电荷 / 多重度', 'Charge / Mult')}</span>
                  <div className="row">
                    <input type="number" value={recCharge} onChange={(e) => setRecCharge(parseInt(e.target.value) || 0)} style={{ flex: 1 }} />
                    <input type="number" min={1} value={recMult} onChange={(e) => setRecMult(Math.max(1, parseInt(e.target.value) || 1))} style={{ flex: 1 }} />
                  </div>
                </label>

                <label className="field">
                  <span className="lbl">%mem / %nproc</span>
                  <div className="row">
                    <input value={recMem} onChange={(e) => setRecMem(e.target.value)} style={{ flex: 1 }} />
                    <input type="number" min={1} value={recNproc} onChange={(e) => setRecNproc(Math.max(1, parseInt(e.target.value) || 1))} style={{ width: 70 }} />
                  </div>
                </label>
              </div>

              <label className="spec-twostep-toggle">
                <input
                  type="checkbox"
                  checked={recTwoStep}
                  onChange={(e) => setRecTwoStep(e.target.checked)}
                />
                <span>
                  <b>{activePreset ? (lang === 'en' ? activePreset.two_step_label_en : activePreset.two_step_label_zh) : tr('启用 --Link1-- 两步连算', 'Enable --Link1-- two-step workflow')}</b>
                </span>
              </label>

              {moleculeList.length === 0 && (
                <div className="desc-warn">
                  <div>{tr('当前分子库为空，请先前往「建模」页导入分子（或从主客体最优构型保存分子），即可一键生成对应光谱的 .gjf 输入文件。', 'No molecules saved yet. Import a molecule in Modeling first to generate a tailored spectrum .gjf.')}</div>
                  <div>
                    <button className="sm primary" onClick={() => setActiveView('modeling')}>
                      🧪 {tr('前往建模页导入分子', 'Go to Modeling')}
                    </button>
                  </div>
                </div>
              )}

              {recErr && <div className="err-text">{recErr}</div>}
            </div>
          </div>

          {/* Step 3: Workflow Guide + Editable .gjf */}
          {recResult && (
            <div className="hg-results-grid" style={{ flex: 1, minHeight: 280 }}>
              <div className="desc-card">
                <div className="desc-card-head">
                  <span>💡 {tr('推荐计算方案与要点', 'Recommended Protocol & Best Practices')}</span>
                </div>
                <div style={{ padding: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>
                  {recResult.workflow_steps.map((ws) => (
                    <div key={ws.step} className="spec-step">
                      <div className="spec-step-num">{ws.step}</div>
                      <div>
                        <div style={{ fontWeight: 600, fontSize: 12.5 }}>
                          {lang === 'en' ? ws.title_en : ws.title_zh}
                        </div>
                        <div className="muted" style={{ fontSize: 12, marginTop: 2, lineHeight: 1.45 }}>
                          {lang === 'en' ? ws.detail_en : ws.detail_zh}
                        </div>
                      </div>
                    </div>
                  ))}
                  <div className="spec-note-box">
                    {(lang === 'en' ? recResult.notes_en : recResult.notes_zh).map((n, i) => (
                      <div key={i}>• {n}</div>
                    ))}
                  </div>
                </div>
              </div>

              <div className="desc-card" style={{ display: 'flex', flexDirection: 'column', minHeight: 280 }}>
                <div className="desc-card-head">
                  <span>📄 {tr('推荐的 Gaussian .gjf 输入文件（可编辑）', 'Recommended Gaussian .gjf Input (Editable)')}</span>
                  <div className="row" style={{ gap: 6 }}>
                    <button className="ghost sm" disabled={recBusy || !recMolId} onClick={generateRecommended}>
                      🔄 {tr('重新生成', 'Regenerate')}
                    </button>
                    <button
                      className="ghost sm"
                      disabled={!recGjf}
                      onClick={() => {
                        navigator.clipboard?.writeText(recGjf)
                        setCopied(true)
                        setTimeout(() => setCopied(false), 1500)
                      }}
                    >
                      {copied ? tr('✓ 已复制', '✓ Copied') : tr('复制', 'Copy')}
                    </button>
                    <button
                      className="ghost sm"
                      disabled={!recGjf}
                      onClick={() => {
                        const m = moleculeList.find((x) => x.id === recMolId)
                        downloadBlob(`${m?.name || 'job'}_${recKind}.gjf`, recGjf, 'text/plain;charset=utf-8')
                      }}
                    >
                      ⬇ .gjf
                    </button>
                  </div>
                </div>
                <div style={{ padding: 10, flex: 1, display: 'flex', flexDirection: 'column', gap: 8, minHeight: 220 }}>
                  <textarea
                    className="gjf-text"
                    value={recGjf}
                    onChange={(e) => setRecGjf(e.target.value)}
                    spellCheck={false}
                    style={{ flex: 1, minHeight: 200 }}
                  />
                  <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
                    <button onClick={loadToModeling} disabled={!recGjf}>
                      🧪 {tr('载入到建模编辑器', 'Load into Modeling')}
                    </button>
                    <button className="primary" onClick={submitRecommendedJob} disabled={!recGjf}>
                      🚀 {tr('直接提交 Gaussian 任务', 'Submit Gaussian Job')}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
