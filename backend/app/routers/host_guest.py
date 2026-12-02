"""Host-Guest complexation & xTB screening endpoints.

Provides:
- Built-in chiral guest presets (L/D-Arg neutral/zwitterion/+1, L/D-Trp, L/D-Phe)
- Automated multi-guess complex pose generation (.xyz + Gaussian .gjf + xTB scripts)
- xTB simulation (local / WSL2 / SSH) and offline RDKit FF (MMFF94s/UFF) screening
- External xTB output (.out / xtbopt.xyz) upload, parsing, ranking & optimal extraction
- Side-by-side enantiomer / pair binding-energy comparison (e.g. S-TM+L-Arg vs S-TM+D-Arg)
- One-click save optimal conformer to Molecules & ZIP bundle export
"""
from __future__ import annotations

import csv
import io
import math
import re
import uuid
import zipfile
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..chemistry.host_guest import (
    GUEST_PRESETS,
    build_complex_gjf,
    generate_complex_poses,
    make_xtb_scripts,
    parse_xyz_text,
    xyz_to_molecule,
)
from ..chemistry.importer import from_smiles
from ..exec.xtb_runner import (
    HARTREE_TO_KCAL,
    HARTREE_TO_KJ,
    KCAL_TO_KJ,
    RT_KCAL_298,
    cancel_run,
    parse_xtb_output,
    rank_run_poses,
    resolve_xtb_command,
    start_local_xtb,
    start_ssh_xtb,
    start_uff_screening,
)
from ..host_guest_store import (
    delete as delete_run,
    get as get_run,
    list_all as list_runs,
    run_dir,
    save as save_run,
)
from ..molecules_store import load as load_molecule, save as save_molecule
from ..schemas import Molecule, SshProfile
from ..settings_store import load as load_settings

router = APIRouter(tags=["host_guest"])

ALPB_SOLVENTS = [
    "water", "dmso", "dmf", "chcl3", "ch2cl2", "acetonitrile",
    "methanol", "ethanol", "thf", "toluene", "acetone", "hexane",
    "benzene", "ether", "octanol",
]


class GenerateHostGuestRequest(BaseModel):
    host_id: str
    guest_id: str
    label: str = ""
    n_poses: int = Field(default=12, ge=1, le=48)
    mode: Literal["auto", "cavity", "surface", "random"] = "auto"
    min_clearance: float = Field(default=2.0, ge=1.2, le=4.5)
    guest_confs: int = Field(default=3, ge=1, le=6)
    seed: int = 42
    charge: int | None = None
    multiplicity: int | None = None
    method: Literal["gfn2", "gfn1", "gfn0", "gfnff"] = "gfn2"
    opt_level: Literal["crude", "sloppy", "loose", "lax", "normal", "tight", "vtight"] = "normal"
    solvent: str = ""
    threads: int = Field(default=4, ge=1, le=64)
    calc_binding: bool = True
    gjf_functional: str = "B3LYP"
    gjf_basis: str = "Def2SVP"
    gjf_solvent: str = ""
    gjf_counterpoise: bool = False
    auto_simulate: Literal["none", "xtb_local", "xtb_ssh", "rdkit_ff"] = "none"
    ssh_profile_id: str = ""
    remote_xtb_path: str = "xtb"


class SimulateHostGuestRequest(BaseModel):
    engine: Literal["xtb_local", "xtb_ssh", "rdkit_ff"] = "xtb_local"
    method: Literal["gfn2", "gfn1", "gfn0", "gfnff"] = "gfn2"
    opt_level: Literal["crude", "sloppy", "loose", "lax", "normal", "tight", "vtight"] = "normal"
    solvent: str = ""
    threads: int = Field(default=4, ge=1, le=64)
    calc_binding: bool = True
    ssh_profile_id: str = ""
    remote_xtb_path: str = "xtb"


class UploadedOutputFile(BaseModel):
    filename: str
    content: str


class ImportOutputsRequest(BaseModel):
    files: list[UploadedOutputFile] = Field(default_factory=list)


class SavePoseRequest(BaseModel):
    pose_id: str = ""
    use_optimized: bool = True
    name: str = ""


def _find_ssh_profile(pid: str) -> SshProfile | None:
    for p in load_settings().get("ssh_profiles", []):
        if p.get("id") == pid:
            return SshProfile(**p)
    return None


def _write_run_files(run: dict[str, Any]) -> None:
    """Materialize host/guest/pose .xyz, .gjf and xTB batch scripts on disk."""
    d = run_dir(run["id"])
    d.mkdir(parents=True, exist_ok=True)
    (d / "host.xyz").write_text(run["host_xyz"], encoding="utf-8")
    (d / "guest.xyz").write_text(run["guest_xyz"], encoding="utf-8")

    sh_script, ps_script = make_xtb_scripts(
        run_id=run["id"],
        charge=run["charge"],
        multiplicity=run["multiplicity"],
        host_charge=run["host_charge"],
        host_mult=run["host_mult"],
        guest_charge=run["guest_charge"],
        guest_mult=run["guest_mult"],
        method=run.get("method", "gfn2"),
        opt_level=run.get("opt_level", "normal"),
        solvent=run.get("solvent", ""),
        threads=run.get("threads", 4),
        calc_binding=run.get("calc_binding", True),
    )
    (d / "run_xtb_all.sh").write_text(sh_script, encoding="utf-8")
    (d / "run_xtb_all.ps1").write_text(ps_script, encoding="utf-8")

    for p in run.get("poses") or []:
        pdir = d / "poses" / p["pose_id"]
        pdir.mkdir(parents=True, exist_ok=True)
        (pdir / "input.xyz").write_text(p["xyz_initial"], encoding="utf-8")
        (pdir / f"{p['pose_id']}.gjf").write_text(p["gjf"], encoding="utf-8")


# ---------------------------------------------------------------------------
# presets & diagnostics
# ---------------------------------------------------------------------------
@router.get("/host-guest/presets")
def get_presets() -> dict:
    s = load_settings()
    xtb_available = False
    xtb_info = ""
    try:
        mode, exe = resolve_xtb_command(s.get("xtb_path", ""))
        xtb_available = True
        xtb_info = f"{exe} ({mode})"
    except FileNotFoundError:
        xtb_available = False
        xtb_info = ""
    return {
        "guests": GUEST_PRESETS,
        "alpb_solvents": ALPB_SOLVENTS,
        "xtb_available": xtb_available,
        "xtb_info": xtb_info,
    }


@router.post("/host-guest/import-preset/{preset_id}", response_model=Molecule)
def import_guest_preset(preset_id: str) -> Molecule:
    preset = next((g for g in GUEST_PRESETS if g["id"] == preset_id), None)
    if preset is None:
        raise HTTPException(404, f"未找到客体预设: {preset_id}")
    try:
        mol = from_smiles(preset["smiles"], name=preset["name"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    return save_molecule(mol)


# ---------------------------------------------------------------------------
# runs CRUD & pose generation
# ---------------------------------------------------------------------------
@router.get("/host-guest/runs")
def list_host_guest_runs() -> dict:
    return {"runs": list_runs()}


@router.get("/host-guest/compare")
def compare_runs(run_a: str, run_b: str) -> dict:
    ra = get_run(run_a)
    rb = get_run(run_b)
    if ra is None:
        raise HTTPException(404, f"run {run_a} not found")
    if rb is None:
        raise HTTPException(404, f"run {run_b} not found")

    def _stats(r: dict[str, Any]) -> dict[str, Any]:
        poses = r.get("poses") or []
        best = next((p for p in poses if p.get("pose_id") == r.get("best_pose_id")), None)
        scored = [p for p in poses if p.get("energy_eh") is not None]
        boltz_avg = None
        if scored:
            w_sum = sum(float(p.get("boltzmann_pct") or 0.0) for p in scored)
            if w_sum > 0:
                boltz_avg = sum(
                    float(p["energy_eh"]) * float(p.get("boltzmann_pct") or 0.0) / w_sum
                    for p in scored
                )
        return {
            "id": r["id"],
            "label": r.get("label") or f"{r.get('host_name')} + {r.get('guest_name')}",
            "host_name": r.get("host_name"),
            "guest_name": r.get("guest_name"),
            "method": r.get("method"),
            "solvent": r.get("solvent", ""),
            "energy_unit": r.get("energy_unit", "Eh"),
            "best_pose_id": r.get("best_pose_id", ""),
            "best_energy": best.get("energy_eh") if best else None,
            "boltz_avg_energy": round(boltz_avg, 6) if boltz_avg is not None else None,
            "best_binding_kcal": best.get("binding_kcal") if best else None,
            "host_energy": r.get("host_energy_eh"),
            "guest_energy": r.get("guest_energy_eh"),
            "n_succeeded": len(scored),
            "n_poses": len(poses),
        }

    sa, sb = _stats(ra), _stats(rb)
    warnings: list[str] = []
    if sa["energy_unit"] != sb["energy_unit"] or sa["method"] != sb["method"]:
        warnings.append(
            f"两组计算方法或单位不同 ({sa['method']}/{sa['energy_unit']} vs {sb['method']}/{sb['energy_unit']})，对比仅供参考。"
        )
    if sa["solvent"] != sb["solvent"]:
        warnings.append(f"两组溶剂设置不同 ({sa['solvent'] or '气相'} vs {sb['solvent'] or '气相'})。")

    to_kcal = HARTREE_TO_KCAL if sa["energy_unit"] == "Eh" else 1.0
    to_kj = HARTREE_TO_KJ if sa["energy_unit"] == "Eh" else KCAL_TO_KJ

    dd_total_kcal: float | None = None
    dd_total_kj: float | None = None
    dd_bind_kcal: float | None = None
    dd_bind_kj: float | None = None
    preferred = ""
    selectivity_ratio: float | None = None

    if sa["best_energy"] is not None and sb["best_energy"] is not None and sa["energy_unit"] == sb["energy_unit"]:
        diff = float(sa["best_energy"]) - float(sb["best_energy"])
        dd_total_kcal = round(diff * to_kcal, 3)
        dd_total_kj = round(diff * to_kj, 3)

    if sa["best_binding_kcal"] is not None and sb["best_binding_kcal"] is not None:
        dd_bind_kcal = round(float(sa["best_binding_kcal"]) - float(sb["best_binding_kcal"]), 3)
        dd_bind_kj = round(dd_bind_kcal * KCAL_TO_KJ, 3)

    ref_dd = dd_bind_kcal if dd_bind_kcal is not None else dd_total_kcal
    if ref_dd is not None:
        if abs(ref_dd) < 0.05:
            preferred = "tie"
            selectivity_ratio = 1.0
        elif ref_dd < 0:
            preferred = "A"
            selectivity_ratio = round(math.exp(min(abs(ref_dd), 30.0) / RT_KCAL_298), 2)
        else:
            preferred = "B"
            selectivity_ratio = round(math.exp(min(abs(ref_dd), 30.0) / RT_KCAL_298), 2)

    return {
        "run_a": sa,
        "run_b": sb,
        "dd_total_kcal": dd_total_kcal,
        "dd_total_kj": dd_total_kj,
        "dd_binding_kcal": dd_bind_kcal,
        "dd_binding_kj": dd_bind_kj,
        "preferred": preferred,
        "selectivity_ratio_298k": selectivity_ratio,
        "warnings": warnings,
    }


@router.get("/host-guest/runs/{run_id}")
def get_host_guest_run(run_id: str) -> dict:
    r = get_run(run_id)
    if r is None:
        raise HTTPException(404, f"host-guest run {run_id} not found")
    return r


@router.post("/host-guest/generate")
def generate_host_guest(req: GenerateHostGuestRequest) -> dict:
    try:
        host = load_molecule(req.host_id)
    except FileNotFoundError:
        raise HTTPException(404, f"主体分子 {req.host_id} 不存在")
    try:
        guest = load_molecule(req.guest_id)
    except FileNotFoundError:
        raise HTTPException(404, f"客体分子 {req.guest_id} 不存在")

    try:
        gen = generate_complex_poses(
            host=host,
            guest=guest,
            n_poses=req.n_poses,
            mode=req.mode,
            min_clearance=req.min_clearance,
            guest_confs=req.guest_confs,
            seed=req.seed,
            charge=req.charge,
            multiplicity=req.multiplicity,
            gjf_functional=req.gjf_functional,
            gjf_basis=req.gjf_basis,
            gjf_solvent=req.gjf_solvent,
            gjf_counterpoise=req.gjf_counterpoise,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))

    run_id = "hg-" + uuid.uuid4().hex[:10]
    label = req.label.strip() or f"{host.name} + {guest.name}"
    run: dict[str, Any] = {
        "id": run_id,
        "label": label,
        "host_id": host.id,
        "guest_id": guest.id,
        "status": "generated",
        "engine": "none",
        "method": req.method,
        "opt_level": req.opt_level,
        "solvent": req.solvent,
        "threads": req.threads,
        "calc_binding": req.calc_binding,
        "mode": req.mode,
        "min_clearance": req.min_clearance,
        "gjf_functional": req.gjf_functional,
        "gjf_basis": req.gjf_basis,
        "gjf_solvent": req.gjf_solvent,
        "gjf_counterpoise": req.gjf_counterpoise,
        "energy_unit": "Eh",
        "completed": 0,
        "host_energy_eh": None,
        "guest_energy_eh": None,
        "best_pose_id": gen["poses"][0]["pose_id"] if gen["poses"] else "",
        "message": f"已生成 {len(gen['poses'])} 个主客体猜测构型与输入文件。",
        "error": "",
        **gen,
    }
    _write_run_files(run)
    save_run(run)

    if req.auto_simulate != "none":
        return _dispatch_simulation(
            run_id=run_id,
            engine=req.auto_simulate,
            method=req.method,
            opt_level=req.opt_level,
            solvent=req.solvent,
            threads=req.threads,
            calc_binding=req.calc_binding,
            ssh_profile_id=req.ssh_profile_id,
            remote_xtb_path=req.remote_xtb_path,
            host_molblock=host.molblock,
            guest_molblock=guest.molblock,
        )
    return run


def _dispatch_simulation(
    run_id: str,
    engine: str,
    method: str,
    opt_level: str,
    solvent: str,
    threads: int,
    calc_binding: bool,
    ssh_profile_id: str = "",
    remote_xtb_path: str = "xtb",
    host_molblock: str = "",
    guest_molblock: str = "",
) -> dict[str, Any]:
    if engine == "rdkit_ff":
        return start_uff_screening(
            run_id,
            host_molblock=host_molblock,
            guest_molblock=guest_molblock,
            calc_binding=calc_binding,
        )
    if engine == "xtb_local":
        xtb_path = load_settings().get("xtb_path", "")
        try:
            return start_local_xtb(
                run_id,
                xtb_path=xtb_path,
                method=method,
                opt_level=opt_level,
                solvent=solvent,
                threads=threads,
                calc_binding=calc_binding,
            )
        except FileNotFoundError as e:
            raise HTTPException(400, str(e))
    if engine == "xtb_ssh":
        if not ssh_profile_id:
            raise HTTPException(400, "SSH xTB 运行需要选择 SSH 节点")
        profile = _find_ssh_profile(ssh_profile_id)
        if profile is None:
            raise HTTPException(404, f"SSH 节点 {ssh_profile_id} 不存在")
        try:
            return start_ssh_xtb(
                run_id,
                profile=profile,
                xtb_bin=remote_xtb_path or "xtb",
                method=method,
                opt_level=opt_level,
                solvent=solvent,
                threads=threads,
                calc_binding=calc_binding,
            )
        except Exception as e:
            raise HTTPException(400, f"SSH 连接失败: {e}")
    raise HTTPException(400, f"未知模拟引擎: {engine}")


@router.post("/host-guest/runs/{run_id}/simulate")
def simulate_host_guest(run_id: str, req: SimulateHostGuestRequest) -> dict:
    run = get_run(run_id)
    if run is None:
        raise HTTPException(404, f"host-guest run {run_id} not found")
    if run.get("status") == "running":
        raise HTTPException(409, "该任务正在运行中，请等待完成或先取消")

    host_mb, guest_mb = "", ""
    try:
        host_mb = load_molecule(run.get("host_id", "")).molblock
    except Exception:
        pass
    try:
        guest_mb = load_molecule(run.get("guest_id", "")).molblock
    except Exception:
        pass

    return _dispatch_simulation(
        run_id=run_id,
        engine=req.engine,
        method=req.method,
        opt_level=req.opt_level,
        solvent=req.solvent,
        threads=req.threads,
        calc_binding=req.calc_binding,
        ssh_profile_id=req.ssh_profile_id,
        remote_xtb_path=req.remote_xtb_path,
        host_molblock=host_mb,
        guest_molblock=guest_mb,
    )


@router.post("/host-guest/runs/{run_id}/cancel")
def cancel_host_guest(run_id: str) -> dict:
    run = get_run(run_id)
    if run is None:
        raise HTTPException(404, f"host-guest run {run_id} not found")
    cancel_run(run_id)
    return get_run(run_id) or run


# ---------------------------------------------------------------------------
# Import external xTB outputs (e.g. from HPC cluster) & rank optimal conformer
# ---------------------------------------------------------------------------
def _extract_pose_key(filename: str) -> str:
    """Identify whether an uploaded filename corresponds to host, guest, or pose_XX."""
    norm = filename.replace("\\", "/").lower()
    m = re.search(r"pose[_-]?(\d+)", norm)
    if m:
        return f"pose_{int(m.group(1)):02d}"
    if "host" in norm and "guest" not in norm:
        return "__host__"
    if "guest" in norm and "host" not in norm:
        return "__guest__"
    # Fall back to stem without extension
    base = norm.rsplit("/", 1)[-1]
    stem = re.sub(r"\.(xyz|out|log|txt)$", "", base)
    stem = re.sub(r"[_-]?(xtbopt|xtb)$", "", stem)
    return stem or base


@router.post("/host-guest/runs/{run_id}/import-outputs")
def import_xtb_outputs(run_id: str, req: ImportOutputsRequest) -> dict:
    run = get_run(run_id)
    if run is None:
        raise HTTPException(404, f"host-guest run {run_id} not found")
    if not req.files:
        raise HTTPException(400, "未上传任何 xTB 输出文件")

    grouped: dict[str, dict[str, str]] = {}
    for f in req.files:
        key = _extract_pose_key(f.filename)
        bucket = grouped.setdefault(key, {"out": "", "xyz": ""})
        low = f.filename.lower()
        if low.endswith(".xyz"):
            bucket["xyz"] = f.content
        else:
            bucket["out"] = f.content

    poses_by_id = {p["pose_id"]: p for p in (run.get("poses") or [])}
    parsed_count = 0

    for key, files in grouped.items():
        parsed = parse_xtb_output(files["out"], files["xyz"])
        if key == "__host__":
            if parsed.get("energy_eh") is not None:
                run["host_energy_eh"] = parsed["energy_eh"]
            continue
        if key == "__guest__":
            if parsed.get("energy_eh") is not None:
                run["guest_energy_eh"] = parsed["energy_eh"]
            continue

        target = poses_by_id.get(key)
        if target is None:
            # Create a new pose entry if user uploaded custom-named xtbopt.xyz/xtb.out
            new_idx = len(run["poses"]) + 1
            pid = key if re.match(r"^[A-Za-z0-9_-]{1,32}$", key) else f"ext_{new_idx:02d}"
            target = {
                "pose_id": pid,
                "index": new_idx,
                "strategy": "imported_xtb",
                "guest_conf_idx": 0,
                "min_inter_dist": None,
                "center_dist": None,
                "status": "pending",
                "energy_eh": None,
                "rel_kcal": None,
                "rel_kj": None,
                "binding_kcal": None,
                "boltzmann_pct": None,
                "homo_lumo_gap_ev": None,
                "dipole_debye": None,
                "gnorm": None,
                "converged": None,
                "is_duplicate": False,
                "xyz_initial": parsed.get("xyz_opt") or "",
                "xyz_opt": "",
                "gjf": "",
                "out_tail": "",
                "error": "",
            }
            run["poses"].append(target)
            poses_by_id[pid] = target

        if files["out"]:
            target["out_tail"] = "\n".join(files["out"].splitlines()[-30:])
        if parsed.get("energy_eh") is not None:
            target["status"] = "succeeded"
            target["energy_eh"] = parsed["energy_eh"]
            target["gnorm"] = parsed.get("gnorm")
            target["homo_lumo_gap_ev"] = parsed.get("homo_lumo_gap_ev")
            target["dipole_debye"] = parsed.get("dipole_debye")
            target["converged"] = parsed.get("converged")
            if parsed.get("xyz_opt"):
                target["xyz_opt"] = parsed["xyz_opt"]
            target["error"] = ""
            parsed_count += 1
        elif parsed.get("xyz_opt"):
            target["xyz_opt"] = parsed["xyz_opt"]

    if parsed_count == 0 and run.get("host_energy_eh") is None and run.get("guest_energy_eh") is None:
        raise HTTPException(
            400,
            "未能从上传文件中解析到 xTB 能量（请确认上传的是 xtb.out 或含 'energy:' 注释行的 xtbopt.xyz）。",
        )

    run["energy_unit"] = "Eh"
    run["engine"] = "xtb (imported)"
    run["completed"] = sum(1 for p in run["poses"] if p.get("energy_eh") is not None)
    rank_run_poses(run)
    run["status"] = "succeeded" if run["completed"] > 0 else run.get("status", "generated")
    run["message"] = (
        f"已导入并解析 {parsed_count} 个 xTB 构型输出，当前最优构型为 {run.get('best_pose_id')}。"
    )
    save_run(run)
    return run


# ---------------------------------------------------------------------------
# Save optimal (or chosen) conformer directly as a Molecule
# ---------------------------------------------------------------------------
@router.post("/host-guest/runs/{run_id}/save-pose")
def save_pose_as_molecule(run_id: str, req: SavePoseRequest) -> dict:
    run = get_run(run_id)
    if run is None:
        raise HTTPException(404, f"host-guest run {run_id} not found")
    poses = run.get("poses") or []
    pid = req.pose_id or run.get("best_pose_id") or (poses[0]["pose_id"] if poses else "")
    pose = next((p for p in poses if p["pose_id"] == pid), None)
    if pose is None:
        raise HTTPException(404, f"构型 {pid} 不存在")

    xyz_text = (pose.get("xyz_opt") if req.use_optimized else "") or pose.get("xyz_initial") or ""
    if not xyz_text:
        raise HTTPException(400, "该构型不含 XYZ 坐标")

    tag = "best" if pid == run.get("best_pose_id") else pid
    opt_tag = "opt" if (req.use_optimized and pose.get("xyz_opt")) else "init"
    mol_name = req.name.strip() or f"{run.get('label', run_id)} ({tag}-{opt_tag})"

    mol = xyz_to_molecule(
        xyz_text,
        name=mol_name,
        charge=int(run.get("charge", 0)),
        multiplicity=int(run.get("multiplicity", 1)),
        source="host_guest",
        title=f"{mol_name} | host=1-{run.get('n_host_atoms', 0)} guest={run.get('n_host_atoms', 0) + 1}-{run.get('n_host_atoms', 0) + run.get('n_guest_atoms', 0)}",
    )
    saved = save_molecule(mol)

    # Also build a fresh Gaussian gjf from the optimal geometry
    gjf_text = pose.get("gjf") or ""
    try:
        els, coords, _ = parse_xyz_text(xyz_text)
        nh = int(run.get("n_host_atoms", 0))
        if 0 < nh < len(els):
            scrf = f"scrf=(pcm,solvent={run['gjf_solvent']})" if run.get("gjf_solvent") else ""
            gjf_text = build_complex_gjf(
                host_els=els[:nh],
                host_coords=coords[:nh],
                guest_els=els[nh:],
                guest_coords=coords[nh:],
                title=mol_name,
                charge=int(run.get("charge", 0)),
                multiplicity=int(run.get("multiplicity", 1)),
                host_charge=int(run.get("host_charge", 0)),
                host_mult=int(run.get("host_mult", 1)),
                guest_charge=int(run.get("guest_charge", 0)),
                guest_mult=int(run.get("guest_mult", 1)),
                functional=run.get("gjf_functional", "B3LYP"),
                basis=run.get("gjf_basis", "Def2SVP"),
                scrf=scrf,
                counterpoise=bool(run.get("gjf_counterpoise", False)),
            )
    except Exception:
        pass

    return {"molecule": saved.model_dump(), "gjf": gjf_text, "pose_id": pid}


# ---------------------------------------------------------------------------
# Download complete ZIP bundle (inputs + scripts + outputs + summary.csv)
# ---------------------------------------------------------------------------
@router.get("/host-guest/runs/{run_id}/download-bundle")
def download_bundle(run_id: str) -> Response:
    run = get_run(run_id)
    if run is None:
        raise HTTPException(404, f"host-guest run {run_id} not found")

    sh_script, ps_script = make_xtb_scripts(
        run_id=run["id"],
        charge=run["charge"],
        multiplicity=run["multiplicity"],
        host_charge=run["host_charge"],
        host_mult=run["host_mult"],
        guest_charge=run["guest_charge"],
        guest_mult=run["guest_mult"],
        method=run.get("method", "gfn2"),
        opt_level=run.get("opt_level", "normal"),
        solvent=run.get("solvent", ""),
        threads=run.get("threads", 4),
        calc_binding=run.get("calc_binding", True),
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("host.xyz", run.get("host_xyz", ""))
        zf.writestr("guest.xyz", run.get("guest_xyz", ""))
        zf.writestr("run_xtb_all.sh", sh_script)
        zf.writestr("run_xtb_all.ps1", ps_script)

        csv_buf = io.StringIO()
        cols = [
            "rank", "pose_id", "strategy", "status", "energy", "energy_unit",
            "rel_kcal", "rel_kj", "binding_kcal", "boltzmann_pct",
            "homo_lumo_gap_ev", "dipole_debye", "gnorm", "converged", "is_duplicate",
        ]
        writer = csv.DictWriter(csv_buf, fieldnames=cols)
        writer.writeheader()

        best_pose = None
        for p in run.get("poses") or []:
            pid = p["pose_id"]
            zf.writestr(f"poses/{pid}/input.xyz", p.get("xyz_initial", ""))
            if p.get("gjf"):
                zf.writestr(f"poses/{pid}/{pid}.gjf", p["gjf"])
            if p.get("xyz_opt"):
                zf.writestr(f"poses/{pid}/xtbopt.xyz", p["xyz_opt"])
            if p.get("out_tail"):
                zf.writestr(f"poses/{pid}/xtb_tail.out", p["out_tail"])
            if pid == run.get("best_pose_id"):
                best_pose = p
            writer.writerow({
                "rank": p.get("rank") or "",
                "pose_id": pid,
                "strategy": p.get("strategy", ""),
                "status": p.get("status", ""),
                "energy": p.get("energy_eh") if p.get("energy_eh") is not None else "",
                "energy_unit": run.get("energy_unit", "Eh"),
                "rel_kcal": p.get("rel_kcal") if p.get("rel_kcal") is not None else "",
                "rel_kj": p.get("rel_kj") if p.get("rel_kj") is not None else "",
                "binding_kcal": p.get("binding_kcal") if p.get("binding_kcal") is not None else "",
                "boltzmann_pct": p.get("boltzmann_pct") if p.get("boltzmann_pct") is not None else "",
                "homo_lumo_gap_ev": p.get("homo_lumo_gap_ev") if p.get("homo_lumo_gap_ev") is not None else "",
                "dipole_debye": p.get("dipole_debye") if p.get("dipole_debye") is not None else "",
                "gnorm": p.get("gnorm") if p.get("gnorm") is not None else "",
                "converged": p.get("converged") if p.get("converged") is not None else "",
                "is_duplicate": p.get("is_duplicate", False),
            })

        zf.writestr("summary.csv", csv_buf.getvalue().encode("utf-8-sig"))
        if best_pose:
            best_xyz = best_pose.get("xyz_opt") or best_pose.get("xyz_initial") or ""
            if best_xyz:
                zf.writestr("best_conformer.xyz", best_xyz)
                best_gjf = best_pose.get("gjf") or ""
                try:
                    els, coords, _ = parse_xyz_text(best_xyz)
                    nh = int(run.get("n_host_atoms", 0))
                    if 0 < nh < len(els):
                        scrf = f"scrf=(pcm,solvent={run['gjf_solvent']})" if run.get("gjf_solvent") else ""
                        best_gjf = build_complex_gjf(
                            host_els=els[:nh], host_coords=coords[:nh],
                            guest_els=els[nh:], guest_coords=coords[nh:],
                            title=f"{run.get('label', run_id)} best ({best_pose['pose_id']})",
                            charge=int(run.get("charge", 0)),
                            multiplicity=int(run.get("multiplicity", 1)),
                            host_charge=int(run.get("host_charge", 0)),
                            host_mult=int(run.get("host_mult", 1)),
                            guest_charge=int(run.get("guest_charge", 0)),
                            guest_mult=int(run.get("guest_mult", 1)),
                            functional=run.get("gjf_functional", "B3LYP"),
                            basis=run.get("gjf_basis", "Def2SVP"),
                            scrf=scrf,
                            counterpoise=bool(run.get("gjf_counterpoise", False)),
                        )
                except Exception:
                    pass
                if best_gjf:
                    zf.writestr("best_conformer.gjf", best_gjf)

    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", run.get("label") or run_id).strip("_") or run_id
    return Response(
        content=buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe}_host_guest.zip"'},
    )


@router.delete("/host-guest/runs/{run_id}")
def delete_host_guest_run(run_id: str) -> dict:
    r = get_run(run_id)
    if r and r.get("status") == "running":
        cancel_run(run_id)
    delete_run(run_id)
    return {"ok": True}
