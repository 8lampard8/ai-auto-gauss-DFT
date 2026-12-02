"""Rule-based method recommender & spectrum-oriented .gjf generator.

Maps {task, solvent, accuracy, charge, multiplicity} to a :class:`MethodSpec`
(functional / basis / route / dispersion / SCRF), and provides specialized
Gaussian 16 input recommendations for optical & chiroptical spectroscopies:
UV-Vis, Fluorescence, CD (ECD), and CPL.
"""
from __future__ import annotations

from typing import Any

from ..schemas import MethodSpec, Molecule
from .basis_sets import normalize_basis
from .gjf_writer import generate_gjf

# Functionals that already include dispersion -> no separate em= keyword.
_BUILTIN_DISP = {"wB97XD", "wB97X-D", "M06", "M06-2X", "M06-L", "MN15", "M11"}


SPECTRUM_PRESETS: dict[str, dict[str, Any]] = {
    "uvvis": {
        "id": "uvvis",
        "label_zh": "紫外-可见吸收光谱 (UV-Vis)",
        "label_en": "UV-Vis Absorption",
        "short_zh": "紫外-可见 (UV-Vis)",
        "short_en": "UV-Vis",
        "summary_zh": "在 S0 基态优化构型上进行垂直激发 TD-DFT，输出吸收波长 λ、振子强度 f 与摩尔吸光系数 ε。",
        "summary_en": "Vertical TD-DFT excitation on an S0 minimum to obtain λ_abs, oscillator strength f, and ε.",
        "default_nstates": 30,
        "default_root": 1,
        "supports_two_step": True,
        "default_two_step": False,
        "two_step_label_zh": "两步连算 (--Link1--): 先优化 S0 基态构型，再算垂直 UV-Vis",
        "two_step_label_en": "Two-step (--Link1--): optimize S0 geometry first, then run vertical UV-Vis",
        "key_outputs_zh": "λ_max、ε (L·mol⁻¹·cm⁻¹)、振子强度 f、HOMO→LUMO 跃迁归属",
        "key_outputs_en": "λ_max, ε (L·mol⁻¹·cm⁻¹), oscillator strength f, MO transition assignment",
    },
    "fluorescence": {
        "id": "fluorescence",
        "label_zh": "荧光发射光谱 (Fluorescence)",
        "label_en": "Fluorescence Emission",
        "short_zh": "荧光 (Fluo)",
        "short_en": "Fluorescence",
        "summary_zh": "依据 Kasha 规则优化 S1 激发态极小值构型，计算垂直 S1→S0 发射波长、Stokes 位移、辐射速率 k_r 与寿命 τ₀。",
        "summary_en": "Optimize the S1 minimum (Kasha's rule) for vertical S1→S0 emission λ_em, Stokes shift, k_r, and τ₀.",
        "default_nstates": 6,
        "default_root": 1,
        "supports_two_step": True,
        "default_two_step": True,
        "two_step_label_zh": "两步连算 (--Link1--): 先 Def2SVP 优化 S1 构型，再 Def2TZVP 高精度垂直发射",
        "two_step_label_en": "Two-step (--Link1--): S1 opt at Def2SVP, then high-accuracy Def2TZVP vertical emission",
        "key_outputs_zh": "λ_em、Stokes 位移、发射 f、辐射速率 k_r、荧光寿命 τ₀",
        "key_outputs_en": "λ_em, Stokes shift, emission f, radiative rate k_r, lifetime τ₀",
    },
    "ecd": {
        "id": "ecd",
        "label_zh": "电子圆二色光谱 (CD / ECD)",
        "label_en": "Circular Dichroism (CD / ECD)",
        "short_zh": "圆二色 (CD)",
        "short_en": "CD (ECD)",
        "summary_zh": "在 S0 优化构型上用范围分离杂化泛函计算旋光强度 R(velocity) / R(length)，绘制正负 Cotton 效应 Δε 与 g_abs。",
        "summary_en": "Range-separated TD-DFT on S0 geometry to compute origin-independent R(velocity), Δε, and g_abs.",
        "default_nstates": 40,
        "default_root": 1,
        "supports_two_step": True,
        "default_two_step": False,
        "two_step_label_zh": "两步连算 (--Link1--): 先优化 S0 构型，再计算高精度 CD / ECD",
        "two_step_label_en": "Two-step (--Link1--): optimize S0 geometry first, then run high-accuracy ECD",
        "key_outputs_zh": "Δε 正负 Cotton 峰、R(velocity)、|μ|、|m|、夹角 θ、g_abs",
        "key_outputs_en": "Signed Δε Cotton bands, R(velocity), |μ|, |m|, E-M angle θ, g_abs",
    },
    "cpl": {
        "id": "cpl",
        "label_zh": "圆偏振发光光谱 (CPL)",
        "label_en": "Circularly Polarized Luminescence (CPL)",
        "short_zh": "圆偏振发光 (CPL)",
        "short_en": "CPL",
        "summary_zh": "优化 S1 手性激发态构型并用 #p 输出电/磁跃迁偶极矩与旋光强度，精准评估 CPL 符号与发光不对称因子 g_lum。",
        "summary_en": "Optimize S1 chiral geometry with #p to obtain |μ|, |m|, angle θ, R(velocity), and g_lum.",
        "default_nstates": 6,
        "default_root": 1,
        "supports_two_step": True,
        "default_two_step": True,
        "two_step_label_zh": "两步连算 (--Link1--): 先 Def2SVP 优化 S1 构型，再 Def2TZVP 高精度计算 CPL / g_lum",
        "two_step_label_en": "Two-step (--Link1--): S1 opt at Def2SVP, then Def2TZVP vertical CPL & g_lum",
        "key_outputs_zh": "λ_em、CPL 符号、g_lum、R(velocity)、|μ|、|m|、θ_(μ,m)、τ₀",
        "key_outputs_en": "λ_em, CPL sign, g_lum, R(velocity), |μ|, |m|, θ_(μ,m), τ₀",
    },
}


def recommend(
    task: str = "optfreq",
    solvent: str = "",
    accuracy: str = "standard",
    charge: int = 0,
    multiplicity: int | None = None,
) -> MethodSpec:
    # --- functional / basis by accuracy tier -------------------------------
    if accuracy == "fast":
        functional, basis, label = "B3LYP", "Def2SVP", "B3LYP-D3(BJ)/Def2SVP"
    elif accuracy == "high":
        functional, basis, label = "B2PLYP", "Def2TZVPP", "B2PLYP-D3(BJ)/Def2TZVPP"
    else:
        functional, basis, label = "B3LYP", "Def2TZVP", "B3LYP-D3(BJ)/Def2TZVP"

    # --- route by task -----------------------------------------------------
    route = "opt freq"
    if task == "opt":
        route = "opt"
    elif task == "freq":
        route = "freq"
    elif task == "optfreq":
        route = "opt freq"
    elif task == "sp":
        route = ""
    elif task == "ts":
        route = "opt=(ts,calcfc,noeigentest) freq"
    elif task == "qst2":
        route = "opt=qst2 freq"
    elif task == "irc":
        route = "irc"
    elif task == "scan":
        route = "opt=modredundant"
    elif task == "nmr":
        route = "nmr=giao"
    elif task == "tddft":
        if accuracy == "fast":
            functional, basis, label = "PBE1PBE", "Def2SVP", "PBE0(PBE1PBE)/Def2SVP"
            route = "td(nstates=20)"
        elif accuracy == "high":
            functional, basis, label = "CAM-B3LYP", "Def2TZVP", "CAM-B3LYP/Def2TZVP"
            route = "td(nstates=30)"
        else:
            functional, basis, label = "PBE1PBE", "Def2TZVP", "PBE0(PBE1PBE)/Def2TZVP"
            route = "td(nstates=20)"
    elif task == "uvvis":
        if accuracy == "fast":
            functional, basis, label = "PBE1PBE", "Def2SVP", "PBE0(PBE1PBE)/Def2SVP"
            route = "td(nstates=20)"
        elif accuracy == "high":
            functional, basis, label = "CAM-B3LYP", "Def2TZVP", "CAM-B3LYP/Def2TZVP"
            route = "td(nstates=40)"
        else:
            functional, basis, label = "PBE1PBE", "Def2TZVP", "PBE0(PBE1PBE)/Def2TZVP"
            route = "td(nstates=30)"
    elif task == "fluorescence":
        if accuracy == "fast":
            functional, basis, label = "PBE1PBE", "Def2SVP", "PBE0(PBE1PBE)/Def2SVP"
            route = "opt td(nstates=6,root=1)"
        elif accuracy == "high":
            functional, basis, label = "CAM-B3LYP", "Def2TZVP", "CAM-B3LYP/Def2TZVP"
            route = "opt td(nstates=8,root=1)"
        else:
            functional, basis, label = "CAM-B3LYP", "Def2SVP", "CAM-B3LYP/Def2SVP"
            route = "opt td(nstates=6,root=1)"
    elif task == "ecd":
        if accuracy == "fast":
            functional, basis, label = "CAM-B3LYP", "Def2SVP", "CAM-B3LYP/Def2SVP"
            route = "td(nstates=30)"
        elif accuracy == "high":
            functional, basis, label = "wB97XD", "Def2TZVP", "wB97XD/Def2TZVP"
            route = "td(nstates=50)"
        else:
            functional, basis, label = "CAM-B3LYP", "Def2TZVP", "CAM-B3LYP/Def2TZVP"
            route = "td(nstates=40)"
    elif task == "cpl":
        if accuracy == "fast":
            functional, basis, label = "CAM-B3LYP", "Def2SVP", "CAM-B3LYP/Def2SVP"
            route = "opt td(nstates=6,root=1)"
        elif accuracy == "high":
            functional, basis, label = "wB97XD", "Def2TZVP", "wB97XD/Def2TZVP"
            route = "opt td(nstates=8,root=1)"
        else:
            functional, basis, label = "CAM-B3LYP", "Def2TZVP", "CAM-B3LYP/Def2TZVP"
            route = "opt td(nstates=6,root=1)"

    # --- dispersion --------------------------------------------------------
    dispersion = "" if functional in _BUILTIN_DISP else "em=gd3bj"

    # --- SCRF --------------------------------------------------------------
    scrf = ""
    if solvent:
        # PCM (IEFPCM) is the G16 default and the standard choice for
        # geometry / properties in solution; SMD is preferred for ΔG_solv.
        scrf = f"scrf=(pcm,solvent={solvent})"

    mult = multiplicity if multiplicity is not None else 1

    explanation = (
        f"推荐方法:{label}。"
        + (f" 溶剂 {solvent} 使用隐式溶剂模型 {scrf}。" if solvent else " 气相。")
        + f" 多重度 {mult}、电荷 {charge}。"
        + (" " + _task_note(task) if _task_note(task) else "")
    )

    return MethodSpec(
        functional=functional,
        basis=basis,
        route=route,
        dispersion=dispersion,
        scrf=scrf,
        charge=charge,
        multiplicity=mult,
        label=label,
        explanation=explanation,
    )


def recommend_spectrum_gjf(
    molecule: Molecule,
    spectrum_type: str = "uvvis",
    *,
    solvent: str = "",
    accuracy: str = "standard",
    nstates: int | None = None,
    root: int = 1,
    two_step_link1: bool = False,
    charge: int | None = None,
    multiplicity: int | None = None,
    memory: str = "8GB",
    nproc: int = 4,
) -> dict[str, Any]:
    """Build a tailored Gaussian 16 .gjf and workflow guide for a target spectrum."""
    st = (spectrum_type or "uvvis").lower()
    if st not in SPECTRUM_PRESETS:
        raise ValueError(f"Unsupported spectrum type: {spectrum_type}")

    preset = SPECTRUM_PRESETS[st]
    ch = charge if charge is not None else molecule.charge
    mult = multiplicity if multiplicity is not None else molecule.multiplicity
    spec = recommend(task=st, solvent=solvent, accuracy=accuracy, charge=ch, multiplicity=mult)
    spec.memory = memory or "8GB"
    spec.nproc = max(1, int(nproc or 4))

    ns = int(nstates) if (nstates is not None and nstates > 0) else None
    rt = max(1, int(root or 1))

    is_emission = st in ("fluorescence", "cpl")
    # Override nstates / root in route when customized
    if ns is None:
        # Read default from recommended route
        if is_emission:
            ns = 8 if accuracy == "high" else 6
        elif st == "ecd":
            ns = 30 if accuracy == "fast" else (50 if accuracy == "high" else 40)
        else:
            ns = 20 if accuracy == "fast" else (40 if accuracy == "high" else 30)

    if is_emission:
        spec.route = f"opt td(nstates={max(ns, rt + 2)},root={rt})"
    else:
        spec.route = f"td(nstates={ns})"

    title_base = molecule.name or "molecule"
    spec.title = f"{title_base} - {st.upper()}"

    workflow_steps: list[dict[str, str]] = []
    notes_zh: list[str] = []
    notes_en: list[str] = []

    if two_step_link1:
        # Build a clean 2-step --Link1-- Gaussian input
        if is_emission:
            # Step 1: S1 geometry optimization at economical basis (Def2SVP)
            step1_basis = "Def2SVP" if accuracy != "high" else normalize_basis(spec.basis)
            step2_basis = "Def2TZVP" if accuracy != "fast" else "Def2SVP"
            step2_nstates = max(10, ns + 4)

            step1_spec = spec.model_copy(update={
                "basis": step1_basis,
                "route": f"opt td(nstates={max(ns, rt + 2)},root={rt})",
                "title": f"{title_base} - Step 1: S{rt} Opt ({st.upper()})",
            })
            gjf_step1 = generate_gjf(molecule, step1_spec, print_full=True)

            step2_tokens = [
                "geom=check",
                "guess=read",
                f"td(nstates={step2_nstates},root={rt})",
                f"{spec.functional} {normalize_basis(step2_basis)}",
            ]
            if spec.dispersion:
                step2_tokens.append(spec.dispersion)
            if spec.scrf:
                step2_tokens.append(spec.scrf)

            gjf_step2 = (
                "--Link1--\n"
                "%chk=job.chk\n"
                f"%mem={spec.memory}\n"
                f"%nprocshared={spec.nproc}\n"
                "#p " + " ".join(step2_tokens) + "\n\n"
                f"{title_base} - Step 2: Vertical {st.upper()} at relaxed S{rt}\n\n"
                f"{spec.charge} {spec.multiplicity}\n\n"
            )
            gjf = gjf_step1.rstrip() + "\n\n" + gjf_step2
            spec.basis = step2_basis
            spec.label = f"{spec.functional}/{step1_basis} -> {step2_basis} ({st.upper()})"

            workflow_steps = [
                {
                    "step": "1",
                    "title_zh": f"Step 1: 优化 S{rt} 激发态极小值 ({spec.functional}/{step1_basis})",
                    "title_en": f"Step 1: Optimize S{rt} excited-state minimum ({spec.functional}/{step1_basis})",
                    "detail_zh": f"执行 opt td(nstates={max(ns, rt + 2)},root={rt}) 弛豫激发态构型，同时首步记录 S0 垂直吸收以便自动计算 Stokes 位移。",
                    "detail_en": f"Runs opt td(nstates={max(ns, rt + 2)},root={rt}) to relax S{rt}; step 1 also logs vertical absorption for Stokes shift.",
                },
                {
                    "step": "2",
                    "title_zh": f"Step 2 (--Link1--): 在 S{rt} 最优构型上做高精度垂直发射 ({spec.functional}/{step2_basis})",
                    "title_en": f"Step 2 (--Link1--): High-accuracy vertical emission at S{rt} minimum ({spec.functional}/{step2_basis})",
                    "detail_zh": f"从 job.chk 读取优化后的 S{rt} 坐标与波函数，以 #p 输出精确的发射波长、f、|μ|、|m|、R(velocity) 与 g_lum。",
                    "detail_en": f"Reads optimized S{rt} geometry from job.chk with #p for accurate λ_em, f, |μ|, |m|, R(velocity), and g_lum.",
                },
            ]
        else:
            # Step 1: S0 ground-state optimization, Step 2: Vertical TD-DFT (UV-Vis or ECD)
            opt_func = "wB97XD" if spec.functional == "wB97XD" else "B3LYP"
            opt_disp = "" if opt_func in _BUILTIN_DISP else "em=gd3bj"
            opt_basis = "Def2SVP" if accuracy != "high" else "Def2TZVP"

            step1_spec = spec.model_copy(update={
                "functional": opt_func,
                "basis": opt_basis,
                "dispersion": opt_disp,
                "route": "opt",
                "title": f"{title_base} - Step 1: S0 Ground-State Opt",
            })
            gjf_step1 = generate_gjf(molecule, step1_spec, print_full=False)

            step2_tokens = [
                "geom=check",
                "guess=read",
                f"td(nstates={ns})",
                f"{spec.functional} {normalize_basis(spec.basis)}",
            ]
            if spec.dispersion:
                step2_tokens.append(spec.dispersion)
            if spec.scrf:
                step2_tokens.append(spec.scrf)

            gjf_step2 = (
                "--Link1--\n"
                "%chk=job.chk\n"
                f"%mem={spec.memory}\n"
                f"%nprocshared={spec.nproc}\n"
                "#p " + " ".join(step2_tokens) + "\n\n"
                f"{title_base} - Step 2: Vertical {st.upper()}\n\n"
                f"{spec.charge} {spec.multiplicity}\n\n"
            )
            gjf = gjf_step1.rstrip() + "\n\n" + gjf_step2
            spec.label = f"{opt_func}/{opt_basis} opt -> {spec.functional}/{spec.basis} ({st.upper()})"

            workflow_steps = [
                {
                    "step": "1",
                    "title_zh": f"Step 1: 基态 S0 结构优化 ({opt_func}/{opt_basis})",
                    "title_en": f"Step 1: Ground-state S0 geometry optimization ({opt_func}/{opt_basis})",
                    "detail_zh": "先消除初猜构型的应力，获得平衡基态结构并保存到 job.chk。",
                    "detail_en": "Relaxes the initial geometry to an S0 equilibrium minimum saved in job.chk.",
                },
                {
                    "step": "2",
                    "title_zh": f"Step 2 (--Link1--): 垂直激发计算 {st.upper()} ({spec.functional}/{spec.basis})",
                    "title_en": f"Step 2 (--Link1--): Vertical {st.upper()} TD-DFT ({spec.functional}/{spec.basis})",
                    "detail_zh": f"读取 S0 最优构型并计算前 {ns} 个单重激发态，以 #p 输出振子强度 f 与旋光强度 R。",
                    "detail_en": f"Reads the S0 minimum and computes {ns} singlet excited states with #p for f and R.",
                },
            ]
    else:
        gjf = generate_gjf(molecule, spec, print_full=True)
        if is_emission:
            workflow_steps = [
                {
                    "step": "1",
                    "title_zh": f"单步 S{rt} 激发态优化与垂直发射 ({spec.functional}/{spec.basis})",
                    "title_en": f"Single-step S{rt} optimization & vertical emission ({spec.functional}/{spec.basis})",
                    "detail_zh": f"直接优化 S{rt} 构型；日志首步提供 S0 吸收参考，末步收敛结构直接给出 {st.upper()} 发射性质与 Stokes 位移。",
                    "detail_en": f"Optimizes S{rt} directly; the initial step gives S0 absorption and the converged step gives {st.upper()} emission & Stokes shift.",
                }
            ]
        else:
            workflow_steps = [
                {
                    "step": "1",
                    "title_zh": f"在当前 S0 构型上执行垂直 {st.upper()} ({spec.functional}/{spec.basis})",
                    "title_en": f"Vertical {st.upper()} on the current S0 geometry ({spec.functional}/{spec.basis})",
                    "detail_zh": f"计算前 {ns} 个激发态并输出完整跃迁偶极矩与旋光强度；若当前坐标未优化，建议勾选「两步连算 (--Link1--)」。",
                    "detail_en": f"Computes {ns} excited states with full dipole & rotatory tables; enable Two-step (--Link1--) if your geometry is unoptimized.",
                }
            ]

    # Tailored scientific notes
    notes_zh.append("已自动启用 #p 路由前缀，确保 Gaussian 输出完整的电/磁跃迁偶极矩 (μ, m)、夹角 θ 与旋光强度 R(velocity)/R(length)。")
    notes_en.append("Uses #p route prefix so Gaussian prints full electric/magnetic transition dipoles (μ, m), E-M angle θ, and R(velocity)/R(length).")

    if st == "uvvis":
        notes_zh.append("常规共轭分子用 PBE1PBE (PBE0) 激发能准确；若分子含明显给体-受体电荷转移 (CT) 特征，建议选择「高精度」档位 (CAM-B3LYP)。")
        notes_en.append("PBE1PBE (PBE0) excels for local π-π* transitions; pick High accuracy (CAM-B3LYP) for strong push-pull / charge-transfer chromophores.")
    elif st == "fluorescence":
        notes_zh.append("收敛后可将 .log 直接导入本页「读取与绘制光谱」，自动识别首尾 TD 步并计算 Stokes 位移、辐射速率 k_r 与理论寿命 τ₀。")
        notes_en.append("Load the finished .log into Read & Plot Spectra to extract λ_em, Stokes shift (from step 1 vs final), k_r, and τ₀ automatically.")
        if solvent:
            notes_zh.append(f"当前使用默认 LR-PCM ({solvent})；若分子在极性溶剂中存在强烈 ICT 溶剂致变色，可在高级单点中进一步考虑 state-specific 溶剂化 (correctedLR)。")
            notes_en.append(f"Uses linear-response PCM ({solvent}); for strong ICT solvatochromism, consider state-specific solvation (correctedLR) in a follow-up single point.")
    elif st == "ecd":
        notes_zh.append("CD/ECD 推荐使用范围分离泛函 (CAM-B3LYP / wB97XD) 与规范无关的速度规范 R(velocity)；若分子为柔性手性体系（如主客体复合物），需对低能构象做 Boltzmann 加权平均。")
        notes_en.append("Range-separated hybrids (CAM-B3LYP / wB97XD) with origin-independent R(velocity) are recommended; Boltzmann-average conformers for flexible chiral systems.")
    elif st == "cpl":
        notes_zh.append("CPL 由弛豫后的 S1 极小值决定：g_lum = 4|μ||m|cosθ / (|μ|²+|m|²) = 4R/(D+|m|²)。若想进一步确认 S1 为真正极小值，可在优化后补做 freq td(root=1)。")
        notes_en.append("CPL is governed by the relaxed S1 minimum: g_lum = 4|μ||m|cosθ / (|μ|²+|m|²) = 4R/(D+|m|²). Optionally run freq td(root=1) to confirm no imaginary frequency.")

    return {
        "spectrum_type": st,
        "preset": preset,
        "spec": spec,
        "gjf": gjf,
        "two_step_link1": two_step_link1,
        "workflow_steps": workflow_steps,
        "notes_zh": notes_zh,
        "notes_en": notes_en,
    }


def _task_note(task: str) -> str:
    return {
        "ts": "过渡态:务必做 freq 验证唯一虚频。",
        "qst2": "QST2 需提供反应物与产物两套结构。",
        "tddft": "激发态:TDDFT,如含电荷转移可换 CAM-B3LYP 或 wB97XD。",
        "uvvis": "UV-Vis 吸收光谱:在 S0 优化构型上使用 #p td(nstates=30) 垂直激发。",
        "fluorescence": "荧光发射光谱:先用 #p opt td(root=1) 优化 S1 极小值构型，再读取垂直发射与 Stokes 位移。",
        "ecd": "CD/ECD 圆二色光谱:推荐 CAM-B3LYP 或 wB97XD 配合 #p，优先使用速度规范 R(velocity)。",
        "cpl": "CPL 圆偏振发光:需优化 S1 激发态构型并用 #p 输出 μ、m、θ 与 R(velocity) 计算 g_lum。",
        "irc": "IRC 需以过渡态结构为起点。",
        "nmr": "NMR 建议在优化后几何上做 GIAO。",
    }.get(task, "")
