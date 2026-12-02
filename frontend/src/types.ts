export type ProviderKind = 'openai' | 'anthropic' | 'custom' | 'mock'

export interface SystemInfo {
  platform: string
  python: string
  cpu_count: number
  cpu_count_logical: number
  cpu_freq_mhz: number | null
  ram_total_gb: number
  ram_available_gb: number
}

export interface ProviderConfig {
  id: string
  name: string
  kind: ProviderKind
  base_url: string
  api_key: string // masked when coming from the backend
  models: string[]
  default_model: string
}

export interface Settings {
  gaussian_path: string
  multiwfn_path: string
  vmd_path: string
  xtb_path?: string
  active_provider_id: string
  active_model: string
  providers: ProviderConfig[]
  ssh_profiles: unknown[]
}

export interface Catalog {
  presets: Partial<ProviderConfig>[]
  functionals: string[]
  bases: string[]
  tasks: { id: string; label: string }[]
  solvents: string[]
  plots: Record<
    string,
    { label: string; needs: string[]; multiwfn: string; vmd: string }
  >
}

export interface ChatMsg {
  role: 'user' | 'assistant'
  content: string
}

export interface SseEvent {
  type: 'delta' | 'done' | 'error' | 'molecule' | 'search'
  content?: string
  message?: string
  molecule?: Molecule
  query?: string
  count?: number
  results?: { title: string; url: string }[]
}

export interface Atom {
  element: string
  x: number
  y: number
  z: number
}

export interface Bond {
  a1: number
  a2: number
  order: number
}

export interface Molecule {
  id: string
  name: string
  source: string
  charge: number
  multiplicity: number
  atoms: Atom[]
  bonds: Bond[]
  smiles: string
  molblock: string
  xyz: string
  route: string
  title: string
  created_at: string
}

export interface MoleculeSummary {
  id: string
  name: string
  source: string
  formula: string
  natoms: number
  charge: number
  multiplicity: number
}

export type ImportSource =
  | 'smiles'
  | 'mol'
  | 'mol2'
  | 'gjf'
  | 'out'
  | 'cdxml'
  | 'image'

export interface MethodSpec {
  functional: string
  basis: string
  route: string
  dispersion: string
  scrf: string
  extra: string
  charge: number
  multiplicity: number
  memory: string
  nproc: number
  title: string
  label: string
  explanation: string
}

export interface JobSummary {
  energy?: number
  homo_ev?: number
  lumo_ev?: number
  gap_ev?: number
  dipole_debye?: number
  gibbs?: number
  n_imag?: number
}

export interface Job {
  id: string
  status: string
  kind: 'local' | 'ssh'
  molecule_id: string
  molecule_name: string
  spec_label: string
  gjf_path: string
  log_path: string
  fchk_path: string
  remote_host: string
  remote_pid: string
  created_at: string
  updated_at: string
  message: string
  error: string
  nproc: number
  mem: string
  ssh_profile_id: string
  summary?: JobSummary
}

export interface SshProfile {
  id: string
  name: string
  host: string
  port: number
  user: string
  key_path: string
  password: string
  gaussian_path: string
  scratch_dir: string
}

export interface Recipe {
  label: string
  needs: string[]
  multiwfn_input: string[]
  multiwfn_note: string
  vmd_script: string
  instructions: string
  cubes: string[]
}

export interface VisualizeResult {
  run_id: string
  recipe: string
  multiwfn_log: string
  vmd_log: string
  cubes: string[]
  image_url: string | null
  instructions: string
  vmd_out_dir: string
}

export interface DescriptorItem {
  key: string
  label: string
  value: string | number | boolean | null
  unit: string
  hint?: string
}

export interface DescriptorGroup {
  id: string
  label: string
  items: DescriptorItem[]
}

export interface AtomChargeRow {
  index: number
  element: string
  mulliken?: number
  mulliken_spin?: number
  apt?: number
  hirshfeld?: number
  cm5?: number
  npa?: number
}

export interface ExcitedStateRow {
  state: number
  symmetry: string
  energy_ev: number
  wavelength_nm: number
  f: number
  s2: number | null
}

export interface StructureDescriptors {
  molecule_id: string
  name: string
  source: string
  perception: string
  groups: DescriptorGroup[]
  warnings: string[]
  flat: Record<string, string | number | boolean | null>
  all?: Record<string, number | null>
}

export interface QuantumDescriptors {
  groups: DescriptorGroup[]
  atom_charges: AtomChargeRow[]
  charge_schemes: string[]
  excited_states: ExcitedStateRow[]
  frequencies: number[]
  warnings: string[]
  flat: Record<string, string | number | boolean | null>
}

export interface DescriptorResponse {
  kind: 'molecule' | 'job' | 'log'
  id: string
  name: string
  spec_label?: string
  structure: StructureDescriptors | null
  quantum: QuantumDescriptors | null
  warnings: string[]
  flat: Record<string, string | number | boolean | null>
}

export interface BatchDescriptorResult {
  columns: string[]
  rows: Record<string, string | number | boolean | null>[]
  count: number
  errors: { source: string; error: string }[]
}

export interface GuestPreset {
  id: string
  name: string
  label_zh: string
  label_en: string
  smiles: string
  charge: number
  multiplicity: number
  group: string
}

export interface HostGuestPose {
  pose_id: string
  index: number
  rank?: number | null
  strategy: string
  guest_conf_idx: number
  min_inter_dist: number | null
  center_dist: number | null
  status: string
  energy_eh: number | null
  rel_kcal: number | null
  rel_kj: number | null
  binding_kcal: number | null
  boltzmann_pct: number | null
  homo_lumo_gap_ev: number | null
  dipole_debye: number | null
  gnorm: number | null
  converged: boolean | null
  is_duplicate: boolean
  xyz_initial: string
  xyz_opt: string
  gjf: string
  out_tail: string
  error: string
}

export interface HostGuestRunSummary {
  id: string
  label: string
  host_id: string
  host_name: string
  guest_id: string
  guest_name: string
  status: string
  engine: string
  method: string
  solvent: string
  n_poses: number
  completed: number
  best_pose_id: string
  best_energy_eh: number | null
  best_binding_kcal: number | null
  energy_unit: string
  created_at: string
  updated_at: string
  message: string
  error: string
}

export interface HostGuestRun extends HostGuestRunSummary {
  n_host_atoms: number
  n_guest_atoms: number
  host_charge: number
  host_mult: number
  guest_charge: number
  guest_mult: number
  charge: number
  multiplicity: number
  opt_level: string
  threads: number
  calc_binding: boolean
  mode: string
  min_clearance: number
  host_energy_eh: number | null
  guest_energy_eh: number | null
  cavity?: { has_cavity: boolean; center_clearance: number; radius_max: number; spans: number[] }
  poses: HostGuestPose[]
}

export interface HostGuestCompareStats {
  id: string
  label: string
  host_name: string
  guest_name: string
  method: string
  solvent: string
  energy_unit: string
  best_pose_id: string
  best_energy: number | null
  boltz_avg_energy: number | null
  best_binding_kcal: number | null
  host_energy: number | null
  guest_energy: number | null
  n_succeeded: number
  n_poses: number
}

export interface HostGuestCompareResult {
  run_a: HostGuestCompareStats
  run_b: HostGuestCompareStats
  dd_total_kcal: number | null
  dd_total_kj: number | null
  dd_binding_kcal: number | null
  dd_binding_kj: number | null
  preferred: '' | 'A' | 'B' | 'tie'
  selectivity_ratio_298k: number | null
  warnings: string[]
}

export type SpectrumKind = 'uvvis' | 'fluorescence' | 'ecd' | 'cpl'

export interface SpectrumState {
  state: number
  symmetry: string
  energy_ev: number
  wavelength_nm: number
  wavenumber_cm1: number
  f: number
  s2: number | null
  d_au: number
  mu_au: number
  mu_cgs: number
  m_au: number | null
  m_cgs: number | null
  r_vel: number | null
  r_len: number | null
  em_angle_deg: number | null
  g_vel: number | null
  g_len: number | null
  k_r_s1: number
  tau_ns: number | null
  mo_summary: string
}

export interface SpectrumPoint {
  x: number
  y: number
}

export interface SpectrumStick {
  state: number
  x: number
  y: number
  wavelength_nm: number
  energy_ev: number
  f: number
  r_val: number | null
  g_factor: number | null
  em_angle_deg: number | null
  mo_summary: string
}

export interface SpectrumPeak {
  x: number
  y: number
  sign: number
}

export interface SpectrumResult {
  kind: SpectrumKind
  x_unit: 'nm' | 'ev' | 'cm1'
  y_unit: string
  signed: boolean
  x_min: number
  x_max: number
  curve: SpectrumPoint[]
  sticks: SpectrumStick[]
  peaks: SpectrumPeak[]
  highlights: Record<string, string | number | boolean | null | undefined>
  states: SpectrumState[]
  route: string
  warnings: string[]
  source_name?: string
  has_rotatory?: boolean
  has_dipoles?: boolean
  has_magnetic?: boolean
  is_opt_td?: boolean
  n_td_steps?: number
  target_root?: number
}

export interface SpectrumPreset {
  id: SpectrumKind
  label_zh: string
  label_en: string
  short_zh: string
  short_en: string
  summary_zh: string
  summary_en: string
  default_nstates: number
  default_root: number
  supports_two_step: boolean
  default_two_step: boolean
  two_step_label_zh: string
  two_step_label_en: string
  key_outputs_zh: string
  key_outputs_en: string
}

export interface SpectrumWorkflowStep {
  step: string
  title_zh: string
  title_en: string
  detail_zh: string
  detail_en: string
}

export interface SpectrumRecommendResponse {
  spectrum_type: SpectrumKind
  preset: SpectrumPreset
  spec: MethodSpec
  gjf: string
  two_step_link1: boolean
  workflow_steps: SpectrumWorkflowStep[]
  notes_zh: string[]
  notes_en: string[]
  basis_valid: boolean
  basis_warning: string
}
