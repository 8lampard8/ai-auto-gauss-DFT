"""Gaussian optical & chiroptical spectrum parser and simulator.

Supports all four major electronic spectroscopies computed by Gaussian TD-DFT:
* **UV-Vis** (absorption, molar extinction coefficient epsilon in L mol^-1 cm^-1)
* **Fluorescence** (S1 -> S0 vertical emission, radiative rate k_r, lifetime tau_0,
  and automatic Stokes shift when parsed from an ``opt td`` log)
* **CD / ECD** (Electronic Circular Dichroism, Delta-epsilon in L mol^-1 cm^-1
  from velocity- or length-gauge rotatory strengths R)
* **CPL** (Circularly Polarized Luminescence from relaxed S1 minimum: R_vel,
  R_len, |mu|, |m|, E-M angle theta, and dissymmetry factor g_lum)

Broadening formulas follow Gaussian's official whitepaper (Stephens & Harada,
Chirality 2010, 22, 229) and the Multiwfn manual (Section 3.13).
"""
from __future__ import annotations

import csv
import io
import math
import re
from typing import Any

EV_TO_CM1 = 8065.54429
EV_NM_PRODUCT = 1239.8419843320026
HARTREE_TO_EV = 27.211386245988

# Unit conversions to standard CGS chiroptical units:
# 1 a.u. electric dipole (e*a0) = 254.1746473 * 10^-20 esu*cm
AU_MU_TO_1E20_CGS = 254.1746473
AU_D_TO_1E40_CGS = AU_MU_TO_1E20_CGS ** 2  # 64604.751 * 10^-40 esu^2*cm^2
# 1 Bohr magneton = 0.9274010 * 10^-20 erg/Gauss; 1 a.u. magnetic dipole = 2 mu_B
BOHR_MAG_1E20_CGS = 0.92740100783
AU_M_TO_1E20_CGS = 2.0 * BOHR_MAG_1E20_CGS  # 1.854802 * 10^-20 erg/Gauss
# Prefactors for R [10^-40 cgs] = k * (mu_au . m_au):
R_FACTOR_AU = AU_MU_TO_1E20_CGS * AU_M_TO_1E20_CGS       # 471.4436
R_FACTOR_MU_B = AU_MU_TO_1E20_CGS * BOHR_MAG_1E20_CGS   # 235.7218

# Broadening constants (Gaussian / GaussView whitepaper & Stephens-Harada 2010):
# GaussView default: HWHM = 0.333 eV  <=>  sigma = HWHM / sqrt(ln 2) = 0.400 eV
#                    FWHM = 2 * HWHM = 0.666 eV
GAUSSVIEW_DEFAULT_FWHM_EV = 0.666
UV_PREFACTOR = 1.3062974e8                              # = UV_INTEGRAL / sqrt(pi)
UV_INTEGRAL = UV_PREFACTOR * math.sqrt(math.pi)         # ~2.31523e8
ECD_DENOM = 22.97                                       # Stephens & Harada / GaussView
ECD_PREFACTOR = 1.0 / (ECD_DENOM * math.sqrt(math.pi))  # ~0.0245617

# Einstein spontaneous emission prefactor: k_r [s^-1] = 0.667025 * nu[cm^-1]^2 * f * n^2
KR_PREFACTOR = 0.667025

_NUM = r"-?\d+\.\d+"
_EXC_RE = re.compile(
    r"^\s*Excited State\s+(\d+):\s+(\S+)\s+(" + _NUM + r")\s+eV\s+(" + _NUM + r")\s+nm\s+"
    r"f=(" + _NUM + r")(?:\s+<S\*\*2>=(" + _NUM + r"))?"
)
_TRANS_RE = re.compile(r"^\s*(\d+[AB]?)\s*(->|<-)\s*(\d+[AB]?)\s+(" + _NUM + r")\s*$")


def _all_route_lines(text: str) -> list[str]:
    lines = text.splitlines()
    routes: list[str] = []
    i = 0
    while i < len(lines):
        if re.match(r"^\s*#", lines[i]):
            # Gaussian echoes the route block right after a dashed line and
            # terminates it with another dashed line.
            out = [lines[i].strip()]
            j = i + 1
            while j < min(len(lines), i + 10):
                if re.match(r"^\s*-{5,}\s*$", lines[j]):
                    break
                out.append(lines[j].strip())
                j += 1
            routes.append(" ".join(out))
            i = j + 1
        else:
            i += 1
    return routes


def _parse_table_after_last(text: str, header_re: str, min_cols: int) -> dict[int, list[float]]:
    """Find the last matching table header and parse ``state -> [floats...]``."""
    last = None
    for last in re.finditer(header_re, text, re.M | re.I):
        pass
    if not last:
        return {}
    rest = text[last.end():]
    if rest.startswith("\r\n"):
        rest = rest[2:]
    elif rest.startswith("\n") or rest.startswith("\r"):
        rest = rest[1:]
    rows: dict[int, list[float]] = {}
    for ln in rest.splitlines():
        s = ln.strip()
        if not s:
            if rows:
                break
            continue
        toks = s.split()
        if not toks or not toks[0].isdigit():
            if rows:
                break
            continue
        if len(toks) < min_cols + 1:
            if rows:
                break
            continue
        try:
            st = int(toks[0])
            vals = [float(x) for x in toks[1:]]
        except ValueError:
            if rows:
                break
            continue
        rows[st] = vals
    return rows


def _parse_excited_blocks(text: str) -> list[list[dict[str, Any]]]:
    """Parse all Excited State blocks (one block per geometry/TD step)."""
    blocks: list[list[dict[str, Any]]] = []
    cur_block: list[dict[str, Any]] = []
    cur_state: dict[str, Any] | None = None

    for ln in text.splitlines():
        m = _EXC_RE.match(ln)
        if m:
            st_num = int(m.group(1))
            if st_num == 1 and cur_block:
                blocks.append(cur_block)
                cur_block = []
            cur_state = {
                "state": st_num,
                "symmetry": m.group(2),
                "energy_ev": float(m.group(3)),
                "wavelength_nm": float(m.group(4)),
                "f": float(m.group(5)),
                "s2": float(m.group(6)) if m.group(6) else None,
                "transitions": [],
            }
            cur_block.append(cur_state)
            continue

        if cur_state is not None:
            tm = _TRANS_RE.match(ln)
            if tm:
                coeff = float(tm.group(4))
                cur_state["transitions"].append({
                    "from": tm.group(1),
                    "dir": tm.group(2),
                    "to": tm.group(3),
                    "coeff": coeff,
                    "weight_pct": round(2.0 * coeff * coeff * 100.0, 1),
                })
            elif ln.strip() and not ln.lstrip().startswith(("This state", "Total Energy", "Copying")):
                cur_state = None

    if cur_block:
        blocks.append(cur_block)
    return blocks


def _homo_index(text: str) -> int | None:
    """Alpha occupied electron count (= HOMO index for closed-shell)."""
    last = None
    for last in re.finditer(r"(\d+)\s+alpha electrons\s+(\d+)\s+beta electrons", text):
        pass
    return int(last.group(1)) if last else None


def _format_mo_label(orb: str, homo: int | None) -> str:
    if homo is None:
        return orb
    m = re.match(r"^(\d+)([AB]?)$", orb)
    if not m:
        return orb
    idx, spin = int(m.group(1)), m.group(2)
    diff = idx - homo
    if diff == 0:
        base = "H"
    elif diff < 0:
        base = f"H{diff}"
    elif diff == 1:
        base = "L"
    else:
        base = f"L+{diff - 1}"
    return f"{base}({spin})" if spin else base


def _angle_deg(a: tuple[float, float, float], b: tuple[float, float, float]) -> float | None:
    na = math.sqrt(a[0] ** 2 + a[1] ** 2 + a[2] ** 2)
    nb = math.sqrt(b[0] ** 2 + b[1] ** 2 + b[2] ** 2)
    if na < 1e-12 or nb < 1e-12:
        return None
    cos_t = max(-1.0, min(1.0, (a[0] * b[0] + a[1] * b[1] + a[2] * b[2]) / (na * nb)))
    return math.degrees(math.acos(cos_t))


def parse_gaussian_spectra(text: str) -> dict[str, Any]:
    """Parse TD-DFT excited states, transition dipoles & rotatory strengths."""
    t = text or ""
    routes = _all_route_lines(t)
    td_routes = [r for r in routes if re.search(r"\b(td|tda|cis)\b", r, re.I)]
    route = td_routes[-1] if td_routes else (routes[-1] if routes else "")
    blocks = _parse_excited_blocks(t)
    if not blocks:
        raise ValueError(
            "未在日志中找到 TD-DFT 激发态数据 (Excited State)。"
            "请确认输入文件包含 td(...) 关键字且计算已输出激发态结果。"
        )

    is_opt_td = (
        any(re.search(r"\bopt\b", r, re.I) and re.search(r"\b(td|tda|cis)\b", r, re.I) for r in routes)
        or len(blocks) > 1
    )
    rm = re.search(r"root\s*=\s*(\d+)", route, re.I)
    target_root = int(rm.group(1)) if rm else 1
    homo = _homo_index(t)

    # Parse last transition dipole and rotatory-strength tables (final geometry)
    elec_tbl = _parse_table_after_last(
        t, r"Ground to excited state transition electric dipole moments \(Au\):[^\n]*\n[^\n]*state[^\n]*", 4
    )
    mag_tbl = _parse_table_after_last(
        t, r"Ground to excited state transition magnetic dipole moments \(Au\):[^\n]*\n[^\n]*state[^\n]*", 3
    )
    rvel_tbl = _parse_table_after_last(
        t, r"^\s*state\s+XX\s+YY\s+ZZ\s+R\(vel(?:ocity)?\).*$", 4
    )
    rlen_tbl = _parse_table_after_last(
        t, r"^\s*state\s+XX\s+YY\s+ZZ\s+R\(len(?:gth)?\).*$", 4
    )

    # Auto-detect whether printed m_au is in 2*mu_B (471.44) or mu_B (235.72)
    m_scale_cgs = AU_M_TO_1E20_CGS
    ratios: list[float] = []
    for st, ev in elec_tbl.items():
        mv = mag_tbl.get(st)
        rl = rlen_tbl.get(st)
        if mv and rl and len(ev) >= 3 and len(mv) >= 3 and len(rl) >= 4:
            dot = ev[0] * mv[0] + ev[1] * mv[1] + ev[2] * mv[2]
            if abs(dot) > 1e-4 and abs(rl[3]) > 0.1:
                ratios.append(abs(rl[3] / dot))
    if ratios:
        med = sorted(ratios)[len(ratios) // 2]
        if abs(med - R_FACTOR_MU_B) < abs(med - R_FACTOR_AU):
            m_scale_cgs = BOHR_MAG_1E20_CGS

    final_block = blocks[-1]
    first_block = blocks[0]
    states: list[dict[str, Any]] = []

    for s in final_block:
        st = s["state"]
        e_ev = s["energy_ev"]
        wl = s["wavelength_nm"]
        wn = e_ev * EV_TO_CM1
        f = s["f"]

        ev = elec_tbl.get(st)
        mv = mag_tbl.get(st)
        rv = rvel_tbl.get(st)
        rl = rlen_tbl.get(st)

        # Electric transition dipole & dipole strength D
        if ev and len(ev) >= 4:
            d_au = ev[3]
            mu_vec = (ev[0], ev[1], ev[2])
            mu_au = math.sqrt(max(0.0, d_au))
        else:
            # Exact relation: f = (2/3) * dE_Ha * D_au -> D_au = 3 f / (2 dE_Ha)
            de_ha = e_ev / HARTREE_TO_EV
            d_au = (1.5 * f / de_ha) if de_ha > 1e-6 else 0.0
            mu_vec = None
            mu_au = math.sqrt(max(0.0, d_au))
        mu_cgs = mu_au * AU_MU_TO_1E20_CGS          # 10^-20 esu*cm
        d_cgs = d_au * AU_D_TO_1E40_CGS             # 10^-40 esu^2*cm^2

        # Magnetic transition dipole
        m_au: float | None = None
        m_cgs: float | None = None
        m_sq_cgs = 0.0
        m_vec = None
        if mv and len(mv) >= 3:
            m_vec = (mv[0], mv[1], mv[2])
            m_au = math.sqrt(mv[0] ** 2 + mv[1] ** 2 + mv[2] ** 2)
            m_cgs = m_au * m_scale_cgs
            m_sq_cgs = m_cgs ** 2

        # Rotatory strengths (10^-40 cgs) & E-M angle
        r_vel = rv[3] if (rv and len(rv) >= 4) else None
        em_angle = rv[4] if (rv and len(rv) >= 5) else None
        r_len = rl[3] if (rl and len(rl) >= 4) else None
        if em_angle is None and mu_vec is not None and m_vec is not None:
            em_angle = _angle_deg(mu_vec, m_vec)
            # Align angle sign with R_len/R_vel when printed sign flips (<0|rxdel|b>)
            r_ref = r_vel if r_vel is not None else r_len
            if em_angle is not None and r_ref is not None:
                if (r_ref > 0 and em_angle > 90.0) or (r_ref < 0 and em_angle < 90.0):
                    em_angle = 180.0 - em_angle

        # Dissymmetry factor g = 4 R / (D + |m|^2)
        denom = d_cgs + m_sq_cgs
        g_vel = (4.0 * r_vel / denom) if (r_vel is not None and denom > 1e-6) else None
        g_len = (4.0 * r_len / denom) if (r_len is not None and denom > 1e-6) else None

        # Radiative rate constant k_r (vacuum, n=1) & lifetime tau_0
        k_r = KR_PREFACTOR * (wn ** 2) * f if (wn > 0 and f > 0) else 0.0
        tau_ns = (1e9 / k_r) if k_r > 1e-3 else None

        # Top orbital transitions
        trans_sorted = sorted(
            [tr for tr in s["transitions"] if tr["dir"] == "->"],
            key=lambda x: abs(x["coeff"]),
            reverse=True,
        )[:3]
        mo_summary = ", ".join(
            f"{_format_mo_label(tr['from'], homo)}→{_format_mo_label(tr['to'], homo)} ({tr['weight_pct']:.0f}%)"
            for tr in trans_sorted
        )

        states.append({
            "state": st,
            "symmetry": s["symmetry"],
            "energy_ev": round(e_ev, 4),
            "wavelength_nm": round(wl, 2),
            "wavenumber_cm1": round(wn, 1),
            "f": round(f, 4),
            "s2": s["s2"],
            "d_au": round(d_au, 4),
            "mu_au": round(mu_au, 4),
            "mu_cgs": round(mu_cgs, 2),
            "m_au": round(m_au, 4) if m_au is not None else None,
            "m_cgs": round(m_cgs, 3) if m_cgs is not None else None,
            "r_vel": round(r_vel, 4) if r_vel is not None else None,
            "r_len": round(r_len, 4) if r_len is not None else None,
            "em_angle_deg": round(em_angle, 2) if em_angle is not None else None,
            "g_vel": float(f"{g_vel:.4e}") if g_vel is not None else None,
            "g_len": float(f"{g_len:.4e}") if g_len is not None else None,
            "k_r_s1": float(f"{k_r:.3e}") if k_r > 0 else 0.0,
            "tau_ns": round(tau_ns, 2) if tau_ns is not None else None,
            "mo_summary": mo_summary,
        })

    # If multiple TD steps exist (e.g. opt td), capture initial vertical absorption of target_root
    initial_s1 = None
    if len(blocks) > 1:
        init_match = next((x for x in first_block if x["state"] == target_root), first_block[0])
        initial_s1 = {
            "state": init_match["state"],
            "energy_ev": round(init_match["energy_ev"], 4),
            "wavelength_nm": round(init_match["wavelength_nm"], 2),
            "wavenumber_cm1": round(init_match["energy_ev"] * EV_TO_CM1, 1),
            "f": round(init_match["f"], 4),
        }

    return {
        "route": route,
        "is_opt_td": is_opt_td,
        "n_td_steps": len(blocks),
        "target_root": target_root,
        "has_rotatory": any(s["r_vel"] is not None or s["r_len"] is not None for s in states),
        "has_dipoles": bool(elec_tbl),
        "has_magnetic": bool(mag_tbl),
        "initial_s1": initial_s1,
        "states": states,
    }


# ---------------------------------------------------------------------------
# Broadening & peak detection
# ---------------------------------------------------------------------------
def _lineshape(dx: float, fwhm: float, shape: str) -> float:
    if shape == "lorentzian":
        gamma = 0.5 * fwhm
        return (gamma * gamma) / (dx * dx + gamma * gamma)
    # Gaussian: sigma = FWHM / (2 * sqrt(ln 2)) -> exp(-(dx/sigma)^2)
    sigma = fwhm / (2.0 * math.sqrt(math.log(2.0)))
    u = dx / sigma
    if u * u > 60.0:
        return 0.0
    return math.exp(-(u * u))


def _find_extrema(xs: list[float], ys: list[float], signed: bool) -> list[dict[str, float]]:
    if len(xs) < 3:
        return []
    ymax = max((abs(y) for y in ys), default=0.0)
    if ymax < 1e-12:
        return []
    thresh = 0.03 * ymax
    peaks: list[dict[str, float]] = []
    for i in range(1, len(xs) - 1):
        y0, y1, y2 = ys[i - 1], ys[i], ys[i + 1]
        if y1 > y0 and y1 >= y2 and y1 >= thresh:
            peaks.append({"x": round(xs[i], 2), "y": round(y1, 4), "sign": 1})
        elif signed and y1 < y0 and y1 <= y2 and abs(y1) >= thresh:
            peaks.append({"x": round(xs[i], 2), "y": round(y1, 4), "sign": -1})
    peaks.sort(key=lambda p: abs(p["y"]), reverse=True)
    return peaks[:12]


def simulate_spectrum(
    parsed: dict[str, Any],
    kind: str = "uvvis",
    fwhm_ev: float = GAUSSVIEW_DEFAULT_FWHM_EV,
    lineshape: str = "gaussian",
    x_unit: str = "nm",
    x_min: float | None = None,
    x_max: float | None = None,
    n_points: int = 500,
    shift_ev: float = 0.0,
    gauge: str = "velocity",
    emit_state: int = 1,
    refractive_index: float = 1.0,
) -> dict[str, Any]:
    """Generate broadened spectrum curve, stick transitions, peaks & KPIs."""
    kind = (kind or "uvvis").lower()
    fwhm_ev = max(0.05, min(float(fwhm_ev), 2.0))
    n_points = max(100, min(int(n_points), 1500))
    n_ref = max(1.0, min(float(refractive_index), 3.0))
    all_states: list[dict[str, Any]] = parsed["states"]
    warnings: list[str] = []

    is_emission = kind in ("fluorescence", "cpl")
    is_chiral = kind in ("ecd", "cpl")

    if is_emission and not parsed.get("is_opt_td"):
        warnings.append(
            "当前日志似乎是基态垂直激发 (非 opt td)。准确模拟荧光 / CPL 需先优化 S1 激发态构型"
            "（如 #p opt td(nstates=6,root=1)），可在「按需推荐光谱 .gjf」一键生成。"
        )
    if is_chiral and not parsed.get("has_rotatory"):
        warnings.append("日志中未找到旋光强度 R(velocity) / R(length)，无法绘制 CD / CPL 曲线。")

    # Filter active transitions
    if is_emission and emit_state > 0:
        active = [s for s in all_states if s["state"] == emit_state]
        if not active:
            active = all_states[:1]
    else:
        active = list(all_states)

    # Apply energy calibration shift
    shifted: list[dict[str, Any]] = []
    for s in active:
        e_ev = max(0.05, s["energy_ev"] + float(shift_ev))
        wl = EV_NM_PRODUCT / e_ev
        wn = e_ev * EV_TO_CM1
        r_val = s["r_vel"] if gauge == "velocity" else s["r_len"]
        if r_val is None:
            r_val = s["r_len"] if gauge == "velocity" else s["r_vel"]
        g_val = s["g_vel"] if gauge == "velocity" else s["g_len"]
        if g_val is None:
            g_val = s["g_len"] if gauge == "velocity" else s["g_vel"]
        shifted.append({**s, "_e": e_ev, "_wl": wl, "_wn": wn, "_r": r_val, "_g": g_val})

    # Determine x-axis window
    if x_unit == "ev":
        vals = [s["_e"] for s in shifted]
        lo = x_min if x_min is not None else max(0.2, min(vals) - max(1.0, 2.5 * fwhm_ev))
        hi = x_max if x_max is not None else max(vals) + max(1.0, 2.5 * fwhm_ev)
    elif x_unit == "cm1":
        vals = [s["_wn"] for s in shifted]
        pad = max(6000.0, 2.5 * fwhm_ev * EV_TO_CM1)
        lo = x_min if x_min is not None else max(1000.0, min(vals) - pad)
        hi = x_max if x_max is not None else max(vals) + pad
    else:
        vals = [s["_wl"] for s in shifted]
        lo = x_min if x_min is not None else max(120.0, round(min(vals) * 0.72, -1))
        hi = x_max if x_max is not None else min(1600.0, round(max(vals) * 1.30 + 60.0, -1))
    if hi <= lo:
        hi = lo + 100.0

    step = (hi - lo) / (n_points - 1)
    xs = [lo + i * step for i in range(n_points)]
    hwhm_ev = 0.5 * fwhm_ev
    sigma_ev = hwhm_ev / math.sqrt(math.log(2.0))
    sigma_cm1 = sigma_ev * EV_TO_CM1
    hwhm_cm1 = hwhm_ev * EV_TO_CM1

    # Unit-area lineshape normalization factors (Gaussian: 1/(sigma*sqrt(pi)),
    # Lorentzian: 1/(pi*gamma) where gamma = HWHM = FWHM/2).
    if lineshape == "lorentzian":
        uv_scale = UV_INTEGRAL / (math.pi * hwhm_cm1)
        ecd_scale = 1.0 / (ECD_DENOM * math.pi * hwhm_ev)
    else:
        uv_scale = UV_PREFACTOR / sigma_cm1
        ecd_scale = ECD_PREFACTOR / sigma_ev

    ys: list[float] = []
    for x in xs:
        if x_unit == "ev":
            e_grid = x
        elif x_unit == "cm1":
            e_grid = x / EV_TO_CM1
        else:
            e_grid = EV_NM_PRODUCT / max(x, 1.0)

        val = 0.0
        for s in shifted:
            ls = _lineshape(e_grid - s["_e"], fwhm_ev, lineshape)
            if ls == 0.0:
                continue
            if kind == "uvvis":
                val += uv_scale * s["f"] * ls
            elif kind == "fluorescence":
                # Relative fluorescence emission intensity proportional to nu^3 * D ~ E_i^2 * f
                val += (s["_e"] ** 2) * s["f"] * ls
            elif kind == "ecd":
                # Stephens-Harada / GaussView formula: uses transition energy E_i
                if s["_r"] is not None:
                    val += ecd_scale * s["_e"] * s["_r"] * ls
            elif kind == "cpl":
                if s["_r"] is not None:
                    val += ecd_scale * s["_e"] * s["_r"] * ls
        ys.append(val)

    # Normalize fluorescence intensity to 0..100% (standard experimental presentation)
    if kind == "fluorescence":
        ym = max(ys) if ys else 0.0
        if ym > 1e-12:
            ys = [100.0 * y / ym for y in ys]

    y_unit = {
        "uvvis": "L·mol⁻¹·cm⁻¹ (ε)",
        "fluorescence": "Rel. Intensity (%)",
        "ecd": "L·mol⁻¹·cm⁻¹ (Δε)",
        "cpl": "L·mol⁻¹·cm⁻¹ (ΔI_CPL)",
    }.get(kind, "")

    sticks: list[dict[str, Any]] = []
    for s in shifted:
        sx = s["_e"] if x_unit == "ev" else (s["_wn"] if x_unit == "cm1" else s["_wl"])
        sy = s["_r"] if is_chiral else s["f"]
        sticks.append({
            "state": s["state"],
            "x": round(sx, 2),
            "y": round(sy, 4) if sy is not None else 0.0,
            "wavelength_nm": round(s["_wl"], 2),
            "energy_ev": round(s["_e"], 4),
            "f": s["f"],
            "r_val": s["_r"],
            "g_factor": s["_g"],
            "em_angle_deg": s["em_angle_deg"],
            "mo_summary": s["mo_summary"],
        })

    peaks = _find_extrema(xs, ys, signed=is_chiral)

    # Build spectrum-specific KPI highlights
    highlights: dict[str, Any] = {
        "kind": kind,
        "n_states": len(all_states),
        "is_opt_td": parsed.get("is_opt_td", False),
        "gauge": gauge,
        "fwhm_ev": round(fwhm_ev, 4),
        "hwhm_ev": round(hwhm_ev, 4),
        "sigma_ev": round(sigma_ev, 4),
    }
    if kind == "uvvis" and shifted:
        bright = max(shifted, key=lambda s: s["f"])
        max_y = max(ys) if ys else 0.0
        max_x = xs[ys.index(max_y)] if ys else bright["_wl"]
        highlights.update({
            "lambda_max_nm": round(max_x if x_unit == "nm" else bright["_wl"], 2),
            "eps_max": round(max_y, 1),
            "brightest_state": bright["state"],
            "brightest_f": bright["f"],
            "s1_nm": round(shifted[0]["_wl"], 2),
            "s1_ev": round(shifted[0]["_e"], 4),
            "s1_f": shifted[0]["f"],
        })
    elif kind == "fluorescence" and shifted:
        em = shifted[0]
        kr_solv = KR_PREFACTOR * (em["_wn"] ** 2) * em["f"] * (n_ref ** 2)
        tau_solv = (1e9 / kr_solv) if kr_solv > 1e-3 else None
        highlights.update({
            "emit_state": em["state"],
            "lambda_em_nm": round(em["_wl"], 2),
            "energy_em_ev": round(em["_e"], 4),
            "f_em": em["f"],
            "mu_cgs": em["mu_cgs"],
            "k_r_s1": float(f"{kr_solv:.3e}") if kr_solv > 0 else 0.0,
            "tau_ns": round(tau_solv, 2) if tau_solv is not None else None,
        })
        init = parsed.get("initial_s1")
        if init and init["wavelength_nm"] > 0:
            stokes_nm = round(em["_wl"] - init["wavelength_nm"], 2)
            stokes_cm1 = round(init["wavenumber_cm1"] - em["_wn"], 1)
            highlights["lambda_abs_init_nm"] = init["wavelength_nm"]
            highlights["stokes_nm"] = stokes_nm
            highlights["stokes_cm1"] = stokes_cm1
    elif kind == "ecd" and shifted:
        pos_p = [p for p in peaks if p["sign"] > 0]
        neg_p = [p for p in peaks if p["sign"] < 0]
        g_vals = [abs(s["_g"]) for s in shifted if s["_g"] is not None]
        highlights.update({
            "pos_peak_x": pos_p[0]["x"] if pos_p else None,
            "pos_peak_de": pos_p[0]["y"] if pos_p else None,
            "neg_peak_x": neg_p[0]["x"] if neg_p else None,
            "neg_peak_de": neg_p[0]["y"] if neg_p else None,
            "max_abs_g": float(f"{max(g_vals):.3e}") if g_vals else None,
        })
    elif kind == "cpl" and shifted:
        em = shifted[0]
        kr_solv = KR_PREFACTOR * (em["_wn"] ** 2) * em["f"] * (n_ref ** 2)
        tau_solv = (1e9 / kr_solv) if kr_solv > 1e-3 else None
        r_val = em["_r"]
        cpl_sign = "+" if (r_val is not None and r_val > 0) else ("-" if (r_val is not None and r_val < 0) else "0")
        highlights.update({
            "emit_state": em["state"],
            "lambda_em_nm": round(em["_wl"], 2),
            "energy_em_ev": round(em["_e"], 4),
            "f_em": em["f"],
            "r_vel": em["r_vel"],
            "r_len": em["r_len"],
            "mu_cgs": em["mu_cgs"],
            "m_cgs": em["m_cgs"],
            "em_angle_deg": em["em_angle_deg"],
            "g_lum": em["_g"],
            "g_lum_vel": em["g_vel"],
            "g_lum_len": em["g_len"],
            "cpl_sign": cpl_sign,
            "k_r_s1": float(f"{kr_solv:.3e}") if kr_solv > 0 else 0.0,
            "tau_ns": round(tau_solv, 2) if tau_solv is not None else None,
        })

    return {
        "kind": kind,
        "x_unit": x_unit,
        "y_unit": y_unit,
        "signed": is_chiral,
        "x_min": round(lo, 2),
        "x_max": round(hi, 2),
        "curve": [{"x": round(x, 3), "y": round(y, 5)} for x, y in zip(xs, ys)],
        "sticks": sticks,
        "peaks": peaks,
        "highlights": highlights,
        "states": all_states,
        "route": parsed.get("route", ""),
        "warnings": warnings,
    }


def spectrum_to_csv(sim: dict[str, Any], what: str = "curve") -> str:
    buf = io.StringIO()
    if what == "states":
        cols = [
            "state", "symmetry", "energy_ev", "wavelength_nm", "wavenumber_cm1",
            "f", "r_vel", "r_len", "mu_cgs", "m_cgs", "em_angle_deg",
            "g_vel", "g_len", "k_r_s1", "tau_ns", "mo_summary",
        ]
        w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for row in sim.get("states") or []:
            w.writerow({k: ("" if row.get(k) is None else row.get(k)) for k in cols})
        return buf.getvalue()

    w = csv.writer(buf)
    w.writerow([f"x ({sim.get('x_unit', 'nm')})", f"y ({sim.get('y_unit', '')})"])
    for pt in sim.get("curve") or []:
        w.writerow([pt["x"], pt["y"]])
    return buf.getvalue()
