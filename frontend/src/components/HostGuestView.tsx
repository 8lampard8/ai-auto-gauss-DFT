import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../api/client'
import { useT } from '../i18n'
import { useStore } from '../store'
import type {
  GuestPreset,
  HostGuestCompareResult,
  HostGuestPose,
  HostGuestRun,
  HostGuestRunSummary,
  Molecule,
  SshProfile,
} from '../types'
import { MoleculeViewer } from './MoleculeViewer'

function readFileText(file: File): Promise<string> {
  return new Promise((res, rej) => {
    const r = new FileReader()
    r.onload = () => res(String(r.result || ''))
    r.onerror = () => rej(r.error)
    r.readAsText(file)
  })
}

function downloadText(name: string, text: string) {
  const blob = new Blob([text], { type: 'text/plain;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = name
  a.click()
  URL.revokeObjectURL(url)
}

function poseToPreviewMolecule(run: HostGuestRun, pose: HostGuestPose, useOpt: boolean): Molecule {
  const xyz = (useOpt && pose.xyz_opt) ? pose.xyz_opt : pose.xyz_initial
  return {
    id: `${run.id}-${pose.pose_id}-${useOpt && pose.xyz_opt ? 'opt' : 'init'}`,
    name: `${run.label} · ${pose.pose_id}`,
    source: 'host_guest',
    charge: run.charge,
    multiplicity: run.multiplicity,
    atoms: [],
    bonds: [],
    smiles: '',
    molblock: '',
    xyz,
    route: '',
    title: pose.pose_id,
    created_at: run.created_at,
  }
}

export function HostGuestView() {
  const moleculeList = useStore((s) => s.moleculeList)
  const currentMolecule = useStore((s) => s.currentMolecule)
  const refreshMolecules = useStore((s) => s.refreshMolecules)
  const setCurrentMolecule = useStore((s) => s.setCurrentMolecule)
  const setCurrentGjf = useStore((s) => s.setCurrentGjf)
  const setActiveView = useStore((s) => s.setActiveView)
  const { lang, tr } = useT()
  const isEn = lang === 'en'

  const [tab, setTab] = useState<'screen' | 'compare'>('screen')

  // Presets & SSH profiles
  const [presets, setPresets] = useState<GuestPreset[]>([])
  const [alpbSolvents, setAlpbSolvents] = useState<string[]>([])
  const [xtbAvail, setXtbAvail] = useState(false)
  const [xtbInfo, setXtbInfo] = useState('')
  const [sshProfiles, setSshProfiles] = useState<SshProfile[]>([])

  // Setup form
  const [hostId, setHostId] = useState('')
  const [guestId, setGuestId] = useState('')
  const [label, setLabel] = useState('')
  const [nPoses, setNPoses] = useState(12)
  const [mode, setMode] = useState<'auto' | 'cavity' | 'surface' | 'random'>('auto')
  const [guestConfs, setGuestConfs] = useState(3)
  const [minClearance, setMinClearance] = useState(2.0)
  const [engine, setEngine] = useState<'xtb_local' | 'xtb_ssh' | 'rdkit_ff' | 'none'>('xtb_local')
  const [method, setMethod] = useState<'gfn2' | 'gfn1' | 'gfn0' | 'gfnff'>('gfn2')
  const [optLevel, setOptLevel] = useState<'crude' | 'sloppy' | 'loose' | 'lax' | 'normal' | 'tight' | 'vtight'>('normal')
  const [solvent, setSolvent] = useState('water')
  const [threads, setThreads] = useState(4)
  const [calcBinding, setCalcBinding] = useState(true)
  const [sshProfileId, setSshProfileId] = useState('')
  const [remoteXtbPath, setRemoteXtbPath] = useState('xtb')
  const [gjfFunc, setGjfFunc] = useState('B3LYP')
  const [gjfBasis, setGjfBasis] = useState('Def2SVP')
  const [gjfCp, setGjfCp] = useState(false)

  // Runs & active run state
  const [runs, setRuns] = useState<HostGuestRunSummary[]>([])
  const [activeRun, setActiveRun] = useState<HostGuestRun | null>(null)
  const [selectedPoseId, setSelectedPoseId] = useState('')
  const [showOptimized, setShowOptimized] = useState(true)
  const [inspectFile, setInspectFile] = useState<{ title: string; content: string; filename: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [okMsg, setOkMsg] = useState('')

  // Compare state
  const [cmpA, setCmpA] = useState('')
  const [cmpB, setCmpB] = useState('')
  const [cmpRes, setCmpRes] = useState<HostGuestCompareResult | null>(null)
  const [cmpErr, setCmpErr] = useState('')
  const [cmpBusy, setCmpBusy] = useState(false)

  const refreshRuns = useCallback(async () => {
    try {
      const r = await api.get<{ runs: HostGuestRunSummary[] }>('/host-guest/runs')
      setRuns(r.runs)
    } catch {
      /* ignore */
    }
  }, [])

  const loadRun = useCallback(async (id: string) => {
    if (!id) return
    try {
      const r = await api.get<HostGuestRun>(`/host-guest/runs/${id}`)
      setActiveRun(r)
      setSelectedPoseId((prev) =>
        r.poses.some((p) => p.pose_id === prev)
          ? prev
          : (r.best_pose_id || r.poses[0]?.pose_id || ''),
      )
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    }
  }, [])

  useEffect(() => {
    refreshMolecules()
    refreshRuns()
    api.get<{
      guests: GuestPreset[]
      alpb_solvents: string[]
      xtb_available: boolean
      xtb_info: string
    }>('/host-guest/presets').then((r) => {
      setPresets(r.guests)
      setAlpbSolvents(r.alpb_solvents)
      setXtbAvail(r.xtb_available)
      setXtbInfo(r.xtb_info)
      if (!r.xtb_available) setEngine('rdkit_ff')
    }).catch(() => {})
    api.get<{ ssh_profiles: SshProfile[] }>('/jobs/ssh-profiles').then((r) => {
      setSshProfiles(r.ssh_profiles)
      if (r.ssh_profiles[0]) setSshProfileId(r.ssh_profiles[0].id)
    }).catch(() => {})
  }, [refreshMolecules, refreshRuns])

  // Pre-select current molecule as host if none picked yet
  useEffect(() => {
    if (!hostId && currentMolecule) setHostId(currentMolecule.id)
  }, [hostId, currentMolecule])

  // Poll active run while running
  useEffect(() => {
    if (!activeRun || activeRun.status !== 'running') return
    const t = setInterval(async () => {
      await loadRun(activeRun.id)
      await refreshRuns()
    }, 2500)
    return () => clearInterval(t)
  }, [activeRun, loadRun, refreshRuns])

  // Auto-select latest run on initial load
  useEffect(() => {
    if (!activeRun && runs.length > 0) {
      loadRun(runs[0].id)
    }
  }, [activeRun, runs, loadRun])

  const importPreset = async (preset: GuestPreset) => {
    setBusy(true); setErr(''); setOkMsg('')
    try {
      const m = await api.post<Molecule>(`/host-guest/import-preset/${preset.id}`)
      await refreshMolecules()
      setGuestId(m.id)
      setOkMsg(tr(`已导入客体「${m.name}」并设为当前客体`, `Imported "${m.name}" and selected as Guest`))
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const runGenerate = async (autoSim: 'none' | 'xtb_local' | 'xtb_ssh' | 'rdkit_ff') => {
    if (!hostId || !guestId) {
      setErr(tr('请先选择主体分子 (Host) 与客体分子 (Guest)', 'Please select both a Host and a Guest molecule'))
      return
    }
    setBusy(true); setErr(''); setOkMsg('')
    try {
      const r = await api.post<HostGuestRun>('/host-guest/generate', {
        host_id: hostId,
        guest_id: guestId,
        label: label.trim(),
        n_poses: nPoses,
        mode,
        guest_confs: guestConfs,
        min_clearance: minClearance,
        method,
        opt_level: optLevel,
        solvent,
        threads,
        calc_binding: calcBinding,
        gjf_functional: gjfFunc,
        gjf_basis: gjfBasis,
        gjf_solvent: solvent === 'chcl3' ? 'chloroform' : solvent,
        gjf_counterpoise: gjfCp,
        auto_simulate: autoSim,
        ssh_profile_id: sshProfileId,
        remote_xtb_path: remoteXtbPath,
      })
      setActiveRun(r)
      setSelectedPoseId(r.best_pose_id || r.poses[0]?.pose_id || '')
      await refreshRuns()
      setOkMsg(
        autoSim === 'none'
          ? tr(`已生成 ${r.poses.length} 个主客体猜测构型`, `Generated ${r.poses.length} host-guest guesses`)
          : tr(`已生成 ${r.poses.length} 个构型并启动模拟`, `Generated ${r.poses.length} poses and started simulation`),
      )
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const startSim = async (simEngine: 'xtb_local' | 'xtb_ssh' | 'rdkit_ff') => {
    if (!activeRun) return
    setBusy(true); setErr(''); setOkMsg('')
    try {
      const r = await api.post<HostGuestRun>(`/host-guest/runs/${activeRun.id}/simulate`, {
        engine: simEngine,
        method,
        opt_level: optLevel,
        solvent,
        threads,
        calc_binding: calcBinding,
        ssh_profile_id: sshProfileId,
        remote_xtb_path: remoteXtbPath,
      })
      setActiveRun(r)
      await refreshRuns()
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const cancelActive = async () => {
    if (!activeRun) return
    await api.post(`/host-guest/runs/${activeRun.id}/cancel`)
    await loadRun(activeRun.id)
    await refreshRuns()
  }

  const removeRun = async (id: string) => {
    if (!confirm(tr('删除该主客体筛选记录及其文件?', 'Delete this host-guest run and its files?'))) return
    await api.del(`/host-guest/runs/${id}`)
    if (activeRun?.id === id) {
      setActiveRun(null)
      setSelectedPoseId('')
    }
    await refreshRuns()
  }

  const uploadXtbOutputs = async (fileList: FileList | null) => {
    if (!activeRun || !fileList || fileList.length === 0) return
    setBusy(true); setErr(''); setOkMsg('')
    try {
      const files: { filename: string; content: string }[] = []
      for (const f of Array.from(fileList)) {
        const rel = (f as File & { webkitRelativePath?: string }).webkitRelativePath || f.name
        files.push({ filename: rel, content: await readFileText(f) })
      }
      const r = await api.post<HostGuestRun>(`/host-guest/runs/${activeRun.id}/import-outputs`, { files })
      setActiveRun(r)
      setSelectedPoseId(r.best_pose_id || r.poses[0]?.pose_id || '')
      await refreshRuns()
      setOkMsg(tr(`已解析外部 xTB 输出，最优构型：${r.best_pose_id}`, `Parsed xTB outputs; optimal pose: ${r.best_pose_id}`))
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const savePose = async (poseId: string, goModeling: boolean) => {
    if (!activeRun) return
    setBusy(true); setErr(''); setOkMsg('')
    try {
      const r = await api.post<{ molecule: Molecule; gjf: string; pose_id: string }>(
        `/host-guest/runs/${activeRun.id}/save-pose`,
        { pose_id: poseId, use_optimized: showOptimized },
      )
      setCurrentMolecule(r.molecule)
      if (r.gjf) setCurrentGjf(r.gjf)
      await refreshMolecules()
      setOkMsg(tr(`已将 ${r.pose_id} 保存为分子「${r.molecule.name}」并载入 Gaussian gjf`, `Saved ${r.pose_id} as "${r.molecule.name}" and loaded .gjf`))
      if (goModeling) setActiveView('modeling')
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  const runCompare = async () => {
    if (!cmpA || !cmpB) {
      setCmpErr(tr('请选择两组主客体筛选结果进行对比（例如 S-TM+L-Arg 与 S-TM+D-Arg）', 'Select two runs to compare (e.g. S-TM+L-Arg vs S-TM+D-Arg)'))
      return
    }
    setCmpBusy(true); setCmpErr('')
    try {
      const r = await api.get<HostGuestCompareResult>(
        `/host-guest/compare?run_a=${encodeURIComponent(cmpA)}&run_b=${encodeURIComponent(cmpB)}`,
      )
      setCmpRes(r)
    } catch (e) {
      setCmpErr(e instanceof Error ? e.message : String(e))
    } finally {
      setCmpBusy(false)
    }
  }

  const selectedPose = useMemo(() => {
    if (!activeRun) return null
    return (
      activeRun.poses.find((p) => p.pose_id === selectedPoseId) ||
      activeRun.poses.find((p) => p.pose_id === activeRun.best_pose_id) ||
      activeRun.poses[0] ||
      null
    )
  }, [activeRun, selectedPoseId])

  const previewMol = useMemo(() => {
    if (!activeRun || !selectedPose) return null
    return poseToPreviewMolecule(activeRun, selectedPose, showOptimized)
  }, [activeRun, selectedPose, showOptimized])

  const bestPose = useMemo(() => {
    if (!activeRun) return null
    return activeRun.poses.find((p) => p.pose_id === activeRun.best_pose_id) || null
  }, [activeRun])

  return (
    <div className="card" style={{ height: '100%' }}>
      <div className="card-head">
        <span>{tr('主客体络合计算与 xTB 构型筛选', 'Host-Guest Complexation & xTB Screening')}</span>
        <span className="sub">{tr('自动多构型猜测 → xTB / 力场模拟 → 能量排序与最优构型提取', 'Multi-guess generation → xTB / FF optimization → optimal conformer extraction')}</span>
        <div className="spacer" />
        <span className={`badge ${xtbAvail ? 'succeeded' : ''}`} title={xtbInfo || ''}>
          {xtbAvail
            ? `✓ xTB: ${xtbInfo}`
            : tr('未检测到本地 xTB（可用力场预筛 / 导出脚本 / 导入外部输出）', 'No local xTB detected (FF pre-screen / ZIP / output import ready)')}
        </span>
      </div>

      <div className="tabs">
        <button className={tab === 'screen' ? 'active' : ''} onClick={() => setTab('screen')}>
          {tr('生成构型与 xTB 模拟', 'Generate & Simulate')}
        </button>
        <button className={tab === 'compare' ? 'active' : ''} onClick={() => setTab('compare')}>
          {tr('手性对映体 / 体系对比 (ΔΔE)', 'Enantiomer / Pair Compare (ΔΔE)')}
        </button>
      </div>

      {tab === 'screen' ? (
        <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          {/* ---------- Setup Panel ---------- */}
          <div className="desc-card">
            <div className="desc-card-head">
              <span>{tr('1. 选择主体 / 客体与筛选参数', '1. Host / Guest & Screening Setup')}</span>
              <span className="muted">{tr('例如：S-TM（主体）+ L-Arg / D-Arg（客体）', 'e.g. S-TM (Host) + L-Arg / D-Arg (Guest)')}</span>
            </div>
            <div style={{ padding: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>
              <div className="hg-form-grid">
                <label className="field">
                  <span className="lbl">{tr('主体分子 (Host)', 'Host Molecule')}</span>
                  <select value={hostId} onChange={(e) => setHostId(e.target.value)}>
                    <option value="">{tr('- 选择已保存主体分子 -', '- Select Host -')}</option>
                    {moleculeList.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name || m.id} ({m.formula} · {m.natoms}{tr('原子', 'a')} · q={m.charge})
                      </option>
                    ))}
                  </select>
                </label>

                <label className="field">
                  <span className="lbl">{tr('客体分子 (Guest)', 'Guest Molecule')}</span>
                  <select value={guestId} onChange={(e) => setGuestId(e.target.value)}>
                    <option value="">{tr('- 选择已保存客体或下方一键导入 -', '- Select Guest or import preset below -')}</option>
                    {moleculeList.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name || m.id} ({m.formula} · {m.natoms}{tr('原子', 'a')} · q={m.charge})
                      </option>
                    ))}
                  </select>
                </label>

                <label className="field">
                  <span className="lbl">{tr('体系标签（可选）', 'Run Label (optional)')}</span>
                  <input
                    value={label}
                    onChange={(e) => setLabel(e.target.value)}
                    placeholder={tr('如 S-TM + L-Arg 或 S-TM + D-Arg', 'e.g. S-TM + L-Arg or S-TM + D-Arg')}
                  />
                </label>
              </div>

              {/* Quick chiral guest preset bar (L-Arg / D-Arg etc.) */}
              <div className="hg-preset-bar">
                <span className="muted">{tr('快捷导入手性客体:', 'Quick chiral guests:')}</span>
                {presets.map((p) => (
                  <button
                    key={p.id}
                    className="ghost sm"
                    disabled={busy}
                    title={`SMILES: ${p.smiles} (q=${p.charge})`}
                    onClick={() => importPreset(p)}
                  >
                    + {isEn ? p.label_en : p.label_zh}
                  </button>
                ))}
              </div>

              <div className="hg-form-grid-4">
                <label className="field">
                  <span className="lbl">{tr('猜测构型数量 N', 'Number of Guesses N')}</span>
                  <input type="number" min={1} max={48} value={nPoses} onChange={(e) => setNPoses(Math.max(1, Math.min(48, parseInt(e.target.value) || 12)))} />
                </label>
                <label className="field">
                  <span className="lbl">{tr('初始摆放策略', 'Placement Mode')}</span>
                  <select value={mode} onChange={(e) => setMode(e.target.value as typeof mode)}>
                    <option value="auto">{tr('自动（腔体包结+极性氢键+端口表面）', 'Auto (Cavity + H-bond + Face/Surface)')}</option>
                    <option value="cavity">{tr('腔体轴向包结（头进/尾进+旋转）', 'Cavity Inclusion (head-in/tail-in)')}</option>
                    <option value="surface">{tr('外表面 / 端口 / 极性位点', 'Surface / Portal / Polar Sites')}</option>
                    <option value="random">{tr('全空间均匀随机旋转 (SO3)', 'Uniform Random SO(3)')}</option>
                  </select>
                </label>
                <label className="field">
                  <span className="lbl">{tr('客体柔性构象数', 'Guest Conformers')}</span>
                  <input type="number" min={1} max={6} value={guestConfs} onChange={(e) => setGuestConfs(Math.max(1, Math.min(6, parseInt(e.target.value) || 3)))} />
                </label>
                <label className="field">
                  <span className="lbl">{tr('最小原子间距 (Å)', 'Min Clearance (Å)')}</span>
                  <input type="number" step={0.1} min={1.2} max={4.5} value={minClearance} onChange={(e) => setMinClearance(parseFloat(e.target.value) || 2.0)} />
                </label>

                <label className="field">
                  <span className="lbl">{tr('模拟引擎', 'Simulation Engine')}</span>
                  <select value={engine} onChange={(e) => setEngine(e.target.value as typeof engine)}>
                    <option value="xtb_local">{tr('xTB（本地 / WSL2）', 'xTB (Local / WSL2)')}</option>
                    <option value="xtb_ssh">{tr('xTB（SSH 远程集群）', 'xTB (Remote SSH)')}</option>
                    <option value="rdkit_ff">{tr('RDKit 力场预筛 (MMFF94s/UFF, 免安装)', 'RDKit Force Field (MMFF94s/UFF, offline)')}</option>
                    <option value="none">{tr('仅生成输入文件 (.xyz / .gjf / 脚本)', 'Generate Inputs Only (.xyz / .gjf / scripts)')}</option>
                  </select>
                </label>
                <label className="field">
                  <span className="lbl">{tr('xTB 方法', 'xTB Method')}</span>
                  <select value={method} onChange={(e) => setMethod(e.target.value as typeof method)}>
                    <option value="gfn2">GFN2-xTB ({tr('推荐，含 D4 色散', 'recommended, D4')})</option>
                    <option value="gfn1">GFN1-xTB</option>
                    <option value="gfnff">GFN-FF ({tr('超大体系极速力场', 'fast force field')})</option>
                    <option value="gfn0">GFN0-xTB</option>
                  </select>
                </label>
                <label className="field">
                  <span className="lbl">{tr('隐式溶剂 (ALPB)', 'Implicit Solvent (ALPB)')}</span>
                  <select value={solvent} onChange={(e) => setSolvent(e.target.value)}>
                    <option value="">{tr('气相 (无溶剂)', 'Gas phase')}</option>
                    {alpbSolvents.map((s) => <option key={s} value={s}>{s}</option>)}
                  </select>
                </label>
                <label className="field">
                  <span className="lbl">{tr('优化精度 / 核数', 'Opt Level / Threads')}</span>
                  <div className="row">
                    <select value={optLevel} onChange={(e) => setOptLevel(e.target.value as typeof optLevel)} style={{ flex: 1 }}>
                      <option value="crude">crude</option>
                      <option value="loose">loose</option>
                      <option value="normal">normal</option>
                      <option value="tight">tight</option>
                      <option value="vtight">vtight</option>
                    </select>
                    <input type="number" min={1} max={64} value={threads} onChange={(e) => setThreads(parseInt(e.target.value) || 4)} style={{ width: 64 }} />
                  </div>
                </label>
              </div>

              {engine === 'xtb_ssh' && (
                <div className="hg-form-grid">
                  <label className="field">
                    <span className="lbl">{tr('SSH 节点', 'SSH Host')}</span>
                    <select value={sshProfileId} onChange={(e) => setSshProfileId(e.target.value)}>
                      {sshProfiles.length === 0 && <option value="">{tr('（请先在提交任务中配置 SSH 节点）', '(Configure an SSH host first)')}</option>}
                      {sshProfiles.map((p) => <option key={p.id} value={p.id}>{p.name || p.id} ({p.user}@{p.host})</option>)}
                    </select>
                  </label>
                  <label className="field">
                    <span className="lbl">{tr('远端 xtb 路径', 'Remote xtb path')}</span>
                    <input value={remoteXtbPath} onChange={(e) => setRemoteXtbPath(e.target.value)} placeholder="xtb" />
                  </label>
                </div>
              )}

              <div className="row" style={{ flexWrap: 'wrap', gap: 12 }}>
                <label className="row" style={{ fontSize: 12, color: 'var(--text-dim)', cursor: 'pointer' }}>
                  <input type="checkbox" checked={calcBinding} onChange={(e) => setCalcBinding(e.target.checked)} style={{ width: 14, height: 14 }} />
                  {tr('同步优化孤立主体/客体以计算结合能 ΔE_bind', 'Optimize isolated Host & Guest for binding energy ΔE_bind')}
                </label>
                <label className="row" style={{ fontSize: 12, color: 'var(--text-dim)', cursor: 'pointer' }}>
                  <input type="checkbox" checked={gjfCp} onChange={(e) => setGjfCp(e.target.checked)} style={{ width: 14, height: 14 }} />
                  {tr('导出 .gjf 启用 counterpoise=2 (BSSE 分片段)', 'Add counterpoise=2 (BSSE fragments) in .gjf')}
                </label>
                <div className="row" style={{ fontSize: 12 }}>
                  <span className="muted">.gjf:</span>
                  <input value={gjfFunc} onChange={(e) => setGjfFunc(e.target.value)} style={{ width: 84, padding: '4px 8px', fontSize: 12 }} />
                  <input value={gjfBasis} onChange={(e) => setGjfBasis(e.target.value)} style={{ width: 92, padding: '4px 8px', fontSize: 12 }} />
                </div>
                <div className="spacer" />
                <button disabled={busy || !hostId || !guestId} onClick={() => runGenerate('none')}>
                  {tr('仅生成多种猜测文件', 'Generate Guesses Only')}
                </button>
                <button
                  className="primary"
                  disabled={busy || !hostId || !guestId}
                  onClick={() => runGenerate(engine === 'none' ? (xtbAvail ? 'xtb_local' : 'rdkit_ff') : engine)}
                >
                  {busy
                    ? tr('处理中…', 'Working…')
                    : tr('生成构型并开始模拟', 'Generate & Run Simulation')}
                </button>
              </div>
              {err && <div className="err-text" style={{ whiteSpace: 'pre-wrap' }}>{err}</div>}
              {okMsg && <div className="ok-text">{okMsg}</div>}
            </div>
          </div>

          {/* ---------- Saved Runs & Active Run Results ---------- */}
          <div className="row" style={{ flexWrap: 'wrap', gap: 8 }}>
            <span style={{ fontWeight: 700, fontSize: 13 }}>{tr('2. 筛选任务与最优构型', '2. Screening Runs & Optimal Conformer')}</span>
            <select
              value={activeRun?.id || ''}
              onChange={(e) => loadRun(e.target.value)}
              style={{ flex: '1 1 280px', padding: '6px 10px', fontSize: 13 }}
            >
              <option value="">{tr('- 选择主客体筛选记录 -', '- Select a screening run -')}</option>
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  [{r.status}] {r.label} ({r.completed}/{r.n_poses} · {r.method} {r.solvent || tr('气相', 'gas')})
                </option>
              ))}
            </select>
            <button className="ghost sm" onClick={() => { refreshRuns(); if (activeRun) loadRun(activeRun.id) }}>
              {tr('刷新', 'Refresh')}
            </button>
            {activeRun?.status === 'running' && (
              <button className="ghost sm" onClick={cancelActive}>{tr('取消运行', 'Cancel')}</button>
            )}
            {activeRun && (
              <button className="ghost sm" onClick={() => removeRun(activeRun.id)}>{tr('删除记录', 'Delete')}</button>
            )}
          </div>

          {!activeRun ? (
            <div className="placeholder" style={{ height: 'auto', minHeight: 160 }}>
              <div className="big">🤝</div>
              <div>{tr('选择主体与客体分子，生成多种主客体猜测构型并用 xTB 筛选最优结构', 'Pick a Host and Guest to generate multi-guess complexes and screen with xTB')}</div>
              <div className="muted">
                {tr(
                  '支持 GFN2-xTB 本地/WSL/SSH 批量模拟、内置 RDKit 力场预筛、下载集群脚本包以及上传外部 xTB 输出自动排序',
                  'Supports GFN2-xTB (local/WSL/SSH), offline RDKit FF pre-screening, HPC ZIP export, and external xTB output import & ranking',
                )}
              </div>
            </div>
          ) : (
            <>
              {/* Status + Action bar */}
              <div className="hg-action-bar">
                <span className={`badge ${activeRun.status}`}>{activeRun.status}</span>
                <b>{activeRun.label}</b>
                <span className="muted">
                  {activeRun.engine} · {activeRun.method} · {activeRun.solvent || tr('气相', 'gas')} · {activeRun.completed}/{activeRun.poses.length}
                </span>
                <span className="muted">
                  Host: 1–{activeRun.n_host_atoms} / Guest: {activeRun.n_host_atoms + 1}–{activeRun.n_host_atoms + activeRun.n_guest_atoms}
                </span>
                <div className="spacer" />
                {activeRun.status !== 'running' && (
                  <>
                    <button className="sm" disabled={busy} onClick={() => startSim('xtb_local')}>
                      🚀 {tr('运行 xTB', 'Run xTB')}
                    </button>
                    <button className="sm" disabled={busy} onClick={() => startSim('rdkit_ff')}>
                      ⚡ {tr('力场预筛 (UFF)', 'FF Pre-Screen')}
                    </button>
                  </>
                )}
                <button
                  className="primary sm"
                  disabled={busy || !activeRun.best_pose_id}
                  onClick={() => savePose(activeRun.best_pose_id, true)}
                >
                  ⭐ {tr('提取最优构型去建模/gjf', 'Extract Best → Modeling/gjf')}
                </button>
                <a
                  className="btn-link sm"
                  href={`/api/host-guest/runs/${activeRun.id}/download-bundle`}
                  download
                >
                  📦 {tr('下载全部文件 (.zip)', 'Download ZIP')}
                </a>
                <label className="desc-upload" style={{ padding: '4px 10px' }}>
                  <input
                    type="file"
                    multiple
                    accept=".xyz,.out,.log,.txt"
                    style={{ display: 'none' }}
                    onChange={(e) => { uploadXtbOutputs(e.target.files); e.target.value = '' }}
                  />
                  📂 {tr('导入外部 xTB 输出', 'Import xTB Outputs')}
                </label>
              </div>

              {(activeRun.message || activeRun.error) && (
                <div className={activeRun.error ? 'err-text' : 'muted'}>{activeRun.error || activeRun.message}</div>
              )}

              {/* Optimal summary KPIs */}
              <div className="desc-kpi-row">
                <div className="desc-kpi">
                  <div className="k">{tr('最优构型', 'Optimal Pose')}</div>
                  <div className="v">{bestPose ? `${bestPose.pose_id} (${bestPose.strategy})` : '—'}</div>
                </div>
                <div className="desc-kpi">
                  <div className="k">{tr('最低总能量', 'Lowest Energy')}</div>
                  <div className="v">
                    {bestPose?.energy_eh !== null && bestPose?.energy_eh !== undefined
                      ? bestPose.energy_eh.toFixed(5)
                      : '—'}
                    <span className="u">{activeRun.energy_unit}</span>
                  </div>
                </div>
                <div className="desc-kpi">
                  <div className="k">{tr('最优结合能 ΔE_bind', 'Best Binding ΔE_bind')}</div>
                  <div className="v">
                    {bestPose?.binding_kcal !== null && bestPose?.binding_kcal !== undefined
                      ? bestPose.binding_kcal.toFixed(2)
                      : '—'}
                    {bestPose?.binding_kcal !== null && bestPose?.binding_kcal !== undefined && <span className="u">kcal/mol</span>}
                  </div>
                </div>
                <div className="desc-kpi">
                  <div className="k">{tr('Boltzmann 占比 (298K)', 'Boltzmann Pop.')}</div>
                  <div className="v">
                    {bestPose?.boltzmann_pct !== null && bestPose?.boltzmann_pct !== undefined
                      ? `${bestPose.boltzmann_pct.toFixed(1)}%`
                      : '—'}
                  </div>
                </div>
                <div className="desc-kpi">
                  <div className="k">{tr('主体腔体半径探测', 'Host Cavity Check')}</div>
                  <div className="v">
                    {activeRun.cavity?.has_cavity
                      ? tr(`有空腔 (${activeRun.cavity.center_clearance} Å)`, `Cavity (${activeRun.cavity.center_clearance} Å)`)
                      : tr(`致密 (${activeRun.cavity?.center_clearance ?? '—'} Å)`, `Compact (${activeRun.cavity?.center_clearance ?? '—'} Å)`)}
                  </div>
                </div>
              </div>

              {/* 3D Preview + Ranked Table side by side */}
              <div className="hg-results-grid">
                <div className="desc-card" style={{ minHeight: 360 }}>
                  <div className="desc-card-head">
                    <span>{tr('3D 构型预览', '3D Pose Preview')}: {selectedPose?.pose_id || '—'}</span>
                    <div className="row">
                      <label className="row" style={{ fontSize: 11, fontWeight: 400, cursor: 'pointer' }}>
                        <input
                          type="checkbox"
                          checked={showOptimized}
                          disabled={!selectedPose?.xyz_opt}
                          onChange={(e) => setShowOptimized(e.target.checked)}
                          style={{ width: 13, height: 13 }}
                        />
                        {selectedPose?.xyz_opt
                          ? tr('优化后构型 (opt)', 'Optimized (opt)')
                          : tr('初始猜测 (init)', 'Initial guess')}
                      </label>
                      {selectedPose && (
                        <button className="ghost sm" onClick={() => savePose(selectedPose.pose_id, false)}>
                          {tr('存为分子', 'Save Mol')}
                        </button>
                      )}
                    </div>
                  </div>
                  <div className="viewer-host" style={{ flex: 1, height: 340, minHeight: 320 }}>
                    {previewMol ? (
                      <MoleculeViewer molecule={previewMol} />
                    ) : (
                      <div className="placeholder"><div className="muted">{tr('点击右侧构型预览 3D', 'Click a pose to preview in 3D')}</div></div>
                    )}
                  </div>
                </div>

                <div className="desc-card" style={{ minHeight: 360 }}>
                  <div className="desc-card-head">
                    <span>{tr('构型能量排序表', 'Conformer Ranking Table')} ({activeRun.poses.length})</span>
                    <span className="muted">{tr('点击行切换 3D 预览', 'Click a row to preview 3D')}</span>
                  </div>
                  <div className="desc-table-wrap" style={{ maxHeight: 380, border: 'none', borderRadius: 0 }}>
                    <table className="desc-table">
                      <thead>
                        <tr>
                          <th>{tr('排名', 'Rank')}</th>
                          <th>{tr('构型', 'Pose')}</th>
                          <th>{tr('策略', 'Strategy')}</th>
                          <th>{tr('状态', 'Status')}</th>
                          <th>E ({activeRun.energy_unit})</th>
                          <th>ΔE (kcal)</th>
                          <th>ΔE_bind</th>
                          <th>Boltz%</th>
                          <th>Gap (eV)</th>
                          <th>{tr('操作', 'Actions')}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {activeRun.poses.map((p) => {
                          const isBest = p.pose_id === activeRun.best_pose_id && p.energy_eh !== null
                          const isSel = p.pose_id === selectedPose?.pose_id
                          return (
                            <tr
                              key={p.pose_id}
                              className={isSel ? 'hg-row-active' : ''}
                              style={{ cursor: 'pointer' }}
                              onClick={() => setSelectedPoseId(p.pose_id)}
                            >
                              <td className="mono">
                                {p.rank ? (isBest ? `★ #${p.rank}` : `#${p.rank}`) : '—'}
                                {p.is_duplicate && <span className="muted"> dup</span>}
                              </td>
                              <td className="mono"><b>{p.pose_id}</b></td>
                              <td>{p.strategy}</td>
                              <td><span className={`badge ${p.status}`}>{p.status}</span></td>
                              <td className="mono">{p.energy_eh !== null ? p.energy_eh.toFixed(5) : '—'}</td>
                              <td className="mono">{p.rel_kcal !== null ? p.rel_kcal.toFixed(2) : '—'}</td>
                              <td className="mono">{p.binding_kcal !== null ? p.binding_kcal.toFixed(2) : '—'}</td>
                              <td className="mono">{p.boltzmann_pct !== null ? `${p.boltzmann_pct.toFixed(1)}%` : '—'}</td>
                              <td className="mono">{p.homo_lumo_gap_ev !== null ? p.homo_lumo_gap_ev.toFixed(2) : '—'}</td>
                              <td onClick={(e) => e.stopPropagation()}>
                                <div className="row" style={{ gap: 4 }}>
                                  <button
                                    className="ghost sm"
                                    onClick={() => setInspectFile({
                                      title: `${p.pose_id} · XYZ (${p.xyz_opt ? 'opt' : 'init'})`,
                                      content: p.xyz_opt || p.xyz_initial,
                                      filename: `${p.pose_id}.xyz`,
                                    })}
                                  >
                                    xyz
                                  </button>
                                  {p.gjf && (
                                    <button
                                      className="ghost sm"
                                      onClick={() => setInspectFile({
                                        title: `${p.pose_id} · Gaussian .gjf`,
                                        content: p.gjf,
                                        filename: `${p.pose_id}.gjf`,
                                      })}
                                    >
                                      gjf
                                    </button>
                                  )}
                                  {p.out_tail && (
                                    <button
                                      className="ghost sm"
                                      onClick={() => setInspectFile({
                                        title: `${p.pose_id} · xTB Log`,
                                        content: p.out_tail,
                                        filename: `${p.pose_id}.out`,
                                      })}
                                    >
                                      log
                                    </button>
                                  )}
                                  <button className="ghost sm" onClick={() => savePose(p.pose_id, true)}>
                                    →gjf
                                  </button>
                                </div>
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>

              {inspectFile && (
                <div className="desc-card">
                  <div className="desc-card-head">
                    <span>{inspectFile.title}</span>
                    <div className="row">
                      <button className="ghost sm" onClick={() => navigator.clipboard?.writeText(inspectFile.content)}>
                        {tr('复制', 'Copy')}
                      </button>
                      <button className="ghost sm" onClick={() => downloadText(inspectFile.filename, inspectFile.content)}>
                        {tr('下载', 'Download')}
                      </button>
                      <button className="ghost sm" onClick={() => setInspectFile(null)}>✕</button>
                    </div>
                  </div>
                  <pre className="job-log" style={{ margin: 0, borderRadius: 0, maxHeight: 240 }}>{inspectFile.content}</pre>
                </div>
              )}
            </>
          )}
        </div>
      ) : (
        /* ---------- Enantiomer / Pair Comparison Tab ---------- */
        <div className="card-body" style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
          <div className="desc-toolbar">
            <label className="field" style={{ flex: '1 1 260px' }}>
              <span className="lbl">{tr('体系 A（如 S-TM + L-Arg）', 'Complex A (e.g. S-TM + L-Arg)')}</span>
              <select value={cmpA} onChange={(e) => setCmpA(e.target.value)}>
                <option value="">{tr('- 选择筛选任务 A -', '- Select Run A -')}</option>
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.label} [{r.method} · {r.solvent || tr('气相', 'gas')} · {r.completed}/{r.n_poses}]
                  </option>
                ))}
              </select>
            </label>
            <label className="field" style={{ flex: '1 1 260px' }}>
              <span className="lbl">{tr('体系 B（如 S-TM + D-Arg）', 'Complex B (e.g. S-TM + D-Arg)')}</span>
              <select value={cmpB} onChange={(e) => setCmpB(e.target.value)}>
                <option value="">{tr('- 选择筛选任务 B -', '- Select Run B -')}</option>
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.label} [{r.method} · {r.solvent || tr('气相', 'gas')} · {r.completed}/{r.n_poses}]
                  </option>
                ))}
              </select>
            </label>
            <button className="primary" disabled={cmpBusy} onClick={runCompare} style={{ alignSelf: 'flex-end' }}>
              {cmpBusy ? tr('计算中…', 'Comparing…') : tr('对比结合能与选择性', 'Compare Selectivity (ΔΔE)')}
            </button>
          </div>

          {cmpErr && <div className="err-text">{cmpErr}</div>}

          {!cmpRes ? (
            <div className="placeholder">
              <div className="big">⚖️</div>
              <div>{tr('选择两组主客体计算任务（如 S-TM+L-Arg 与 S-TM+D-Arg），定量对比结合能差 ΔΔE 与热力学手性选择性', 'Compare two host-guest screening runs (e.g. S-TM+L-Arg vs S-TM+D-Arg) to quantify ΔΔE and chiral selectivity')}</div>
            </div>
          ) : (
            <>
              {cmpRes.warnings.length > 0 && (
                <div className="desc-warn">
                  {cmpRes.warnings.map((w, i) => <div key={i}>⚠ {w}</div>)}
                </div>
              )}

              <div className="desc-kpi-row">
                <div className="desc-kpi">
                  <div className="k">{tr('结合能差 ΔΔE_bind (A - B)', 'Binding Diff ΔΔE_bind (A - B)')}</div>
                  <div className="v">
                    {cmpRes.dd_binding_kcal !== null ? `${cmpRes.dd_binding_kcal > 0 ? '+' : ''}${cmpRes.dd_binding_kcal}` : '—'}
                    {cmpRes.dd_binding_kcal !== null && <span className="u">kcal/mol</span>}
                  </div>
                </div>
                <div className="desc-kpi">
                  <div className="k">{tr('总能量差 ΔΔE_total (A - B)', 'Total Energy Diff ΔΔE (A - B)')}</div>
                  <div className="v">
                    {cmpRes.dd_total_kcal !== null ? `${cmpRes.dd_total_kcal > 0 ? '+' : ''}${cmpRes.dd_total_kcal}` : '—'}
                    {cmpRes.dd_total_kcal !== null && <span className="u">kcal/mol</span>}
                  </div>
                </div>
                <div className="desc-kpi">
                  <div className="k">{tr('热力学优先络合', 'Thermodynamically Favored')}</div>
                  <div className="v">
                    {cmpRes.preferred === 'A'
                      ? cmpRes.run_a.label
                      : cmpRes.preferred === 'B'
                        ? cmpRes.run_b.label
                        : cmpRes.preferred === 'tie'
                          ? tr('近似无差异', 'Tie (<0.05 kcal/mol)')
                          : '—'}
                  </div>
                </div>
                <div className="desc-kpi">
                  <div className="k">{tr('298K 理论选择性比值', 'Selectivity Ratio (298 K)')}</div>
                  <div className="v">
                    {cmpRes.selectivity_ratio_298k !== null ? `${cmpRes.selectivity_ratio_298k} : 1` : '—'}
                  </div>
                </div>
              </div>

              <div className="desc-grid">
                {[
                  { tag: 'A', data: cmpRes.run_a },
                  { tag: 'B', data: cmpRes.run_b },
                ].map(({ tag, data }) => (
                  <div key={tag} className="desc-card">
                    <div className="desc-card-head">
                      <span>{tag}: {data.label}</span>
                      {cmpRes.preferred === tag && <span className="badge succeeded">★ {tr('更稳定', 'Favored')}</span>}
                    </div>
                    <div className="desc-items">
                      <div className="desc-row"><span className="desc-lbl">{tr('最优构型', 'Best Pose')}</span><span className="desc-val mono">{data.best_pose_id || '—'}</span></div>
                      <div className="desc-row"><span className="desc-lbl">{tr('最低总能量', 'Lowest Energy')}</span><span className="desc-val mono">{data.best_energy !== null ? `${data.best_energy} ${data.energy_unit}` : '—'}</span></div>
                      <div className="desc-row"><span className="desc-lbl">{tr('Boltzmann 加权平均能', 'Boltzmann Avg Energy')}</span><span className="desc-val mono">{data.boltz_avg_energy !== null ? `${data.boltz_avg_energy} ${data.energy_unit}` : '—'}</span></div>
                      <div className="desc-row"><span className="desc-lbl">{tr('最优结合能 ΔE_bind', 'Best ΔE_bind')}</span><span className="desc-val mono">{data.best_binding_kcal !== null ? `${data.best_binding_kcal} kcal/mol` : '—'}</span></div>
                      <div className="desc-row"><span className="desc-lbl">{tr('方法 / 溶剂', 'Method / Solvent')}</span><span className="desc-val mono">{data.method} / {data.solvent || tr('气相', 'gas')}</span></div>
                      <div className="desc-row"><span className="desc-lbl">{tr('成功构型数', 'Succeeded Poses')}</span><span className="desc-val mono">{data.n_succeeded} / {data.n_poses}</span></div>
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  )
}
