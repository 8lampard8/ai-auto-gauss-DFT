"""xTB execution, output parsing, Boltzmann ranking, and RDKit FF fallback.

Supports three simulation backends for host-guest pose screening:
1. **Local / WSL2 xTB** (GFN2-xTB, GFN1-xTB, GFN0-xTB, GFN-FF with optional ALPB solvation)
2. **Remote SSH xTB** (runs xTB on a configured HPC SSH profile and fetches xtbopt.xyz + xtb.out)
3. **RDKit UFF / MMFF94 force-field screening** (built-in offline pre-screening when xTB is not installed)
"""
from __future__ import annotations

import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

import numpy as np

from ..chemistry.host_guest import atoms_to_xyz, parse_xyz_text
from ..host_guest_store import get as get_run, run_dir, save as save_run, update as update_run
from .wsl import on_windows

HARTREE_TO_KCAL = 627.5094740631
HARTREE_TO_KJ = 2625.4996394799
KCAL_TO_KJ = 4.184
RT_KCAL_298 = 0.00198720425864083 * 298.15  # ~0.592485 kcal/mol

_LOCK = threading.Lock()
_CANCEL_FLAGS: dict[str, threading.Event] = {}
_ACTIVE_PROCS: dict[str, subprocess.Popen] = {}


def _get_cancel_event(run_id: str) -> threading.Event:
    with _LOCK:
        ev = threading.Event()
        _CANCEL_FLAGS[run_id] = ev
        return ev


def _clear_runtime(run_id: str) -> None:
    with _LOCK:
        _CANCEL_FLAGS.pop(run_id, None)
        _ACTIVE_PROCS.pop(run_id, None)


def cancel_run(run_id: str) -> None:
    with _LOCK:
        ev = _CANCEL_FLAGS.get(run_id)
        if ev:
            ev.set()
        proc = _ACTIVE_PROCS.get(run_id)
    if proc:
        try:
            if on_windows():
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True, timeout=10,
                )
            else:
                proc.terminate()
        except Exception:
            pass
    update_run(run_id, status="cancelled", message="已取消主客体模拟任务。")


# ---------------------------------------------------------------------------
# xTB output parser (works with xtb.out, xtbopt.xyz, or both)
# ---------------------------------------------------------------------------
_RE_TOTAL_E = re.compile(r"\|\s*TOTAL ENERGY\s+(-?\d+\.\d+)\s+Eh", re.I)
_RE_GNORM = re.compile(r"\|\s*GRADIENT NORM\s+(-?\d+\.\d+)\s+Eh", re.I)
_RE_GAP = re.compile(r"\|\s*HOMO-LUMO GAP\s+(-?\d+\.\d+)\s+eV", re.I)
_RE_CONV = re.compile(r"GEOMETRY OPTIMIZATION CONVERGED AFTER\s+(\d+)\s+ITERATIONS", re.I)
_RE_FAIL = re.compile(r"FAILED TO CONVERGE|abnormal termination of xtb|ERROR", re.I)
_RE_XYZ_E = re.compile(r"energy:\s*(-?\d+\.\d+)", re.I)
_RE_XYZ_G = re.compile(r"gnorm:\s*(-?\d+\.\d+)", re.I)
_RE_DIPOLE = re.compile(
    r"molecular dipole:.*?full:\s+-?\d+\.\d+\s+-?\d+\.\d+\s+-?\d+\.\d+\s+(-?\d+\.\d+)",
    re.S | re.I,
)


def parse_xtb_output(out_text: str = "", opt_xyz_text: str = "") -> dict[str, Any]:
    """Extract energy, gradient norm, gap, dipole, convergence & geometry from xTB outputs."""
    t = out_text or ""
    xyz = (opt_xyz_text or "").strip()

    energy_eh: float | None = None
    gnorm: float | None = None
    gap_ev: float | None = None
    dipole_debye: float | None = None
    converged: bool | None = None
    cycles: int | None = None

    m = None
    for m in _RE_TOTAL_E.finditer(t):
        pass
    if m:
        energy_eh = float(m.group(1))

    m = None
    for m in _RE_GNORM.finditer(t):
        pass
    if m:
        gnorm = float(m.group(1))

    m = None
    for m in _RE_GAP.finditer(t):
        pass
    if m:
        gap_ev = float(m.group(1))

    m = None
    for m in _RE_DIPOLE.finditer(t):
        pass
    if m:
        dipole_debye = float(m.group(1))

    mc = _RE_CONV.search(t)
    if mc:
        converged = True
        cycles = int(mc.group(1))
    elif t and _RE_FAIL.search(t):
        converged = False

    # Fallback / supplement from xtbopt.xyz line 2: "energy: -xxx gnorm: yyy ..."
    if xyz:
        lines = xyz.splitlines()
        comment = lines[1] if len(lines) > 1 else ""
        if energy_eh is None:
            me = _RE_XYZ_E.search(comment)
            if me:
                energy_eh = float(me.group(1))
        if gnorm is None:
            mg = _RE_XYZ_G.search(comment)
            if mg:
                gnorm = float(mg.group(1))
        if converged is None and energy_eh is not None:
            converged = True

    return {
        "energy_eh": energy_eh,
        "gnorm": gnorm,
        "homo_lumo_gap_ev": gap_ev,
        "dipole_debye": dipole_debye,
        "converged": converged,
        "cycles": cycles,
        "xyz_opt": (xyz + "\n") if xyz else "",
    }


# ---------------------------------------------------------------------------
# Ranking, relative energy, Boltzmann weights, binding energy, deduplication
# ---------------------------------------------------------------------------
def _coords_from_pose(pose: dict[str, Any]) -> np.ndarray | None:
    txt = pose.get("xyz_opt") or pose.get("xyz_initial") or ""
    if not txt:
        return None
    try:
        _, coords, _ = parse_xyz_text(txt)
        return coords
    except Exception:
        return None


def _kabsch_rmsd(P: np.ndarray, Q: np.ndarray) -> float:
    if P.shape != Q.shape or len(P) == 0:
        return 999.0
    pc = P - P.mean(axis=0)
    qc = Q - Q.mean(axis=0)
    H = pc.T @ qc
    U, _, Vt = np.linalg.svd(H)
    d = np.sign(np.linalg.det(Vt.T @ U.T))
    D = np.diag([1.0, 1.0, d])
    R = Vt.T @ D @ U.T
    diff = (pc @ R.T) - qc
    return float(math.sqrt(float(np.mean(np.sum(diff * diff, axis=1)))))


def rank_run_poses(run: dict[str, Any]) -> dict[str, Any]:
    """Compute ΔE, Boltzmann populations (298.15 K), binding energy, and best pose."""
    poses: list[dict[str, Any]] = run.get("poses") or []
    unit = run.get("energy_unit", "Eh")
    to_kcal = HARTREE_TO_KCAL if unit == "Eh" else 1.0
    to_kj = HARTREE_TO_KJ if unit == "Eh" else KCAL_TO_KJ

    host_e = run.get("host_energy_eh")
    guest_e = run.get("guest_energy_eh")
    have_iso = host_e is not None and guest_e is not None

    scored = [p for p in poses if p.get("energy_eh") is not None]
    for p in poses:
        p["rank"] = None
        p["rel_kcal"] = None
        p["rel_kj"] = None
        p["boltzmann_pct"] = None
        p["binding_kcal"] = None
        p["is_duplicate"] = False

    if not scored:
        run["best_pose_id"] = ""
        return run

    scored.sort(key=lambda x: float(x["energy_eh"]))
    e_min = float(scored[0]["energy_eh"])

    # Boltzmann weights across all scored poses
    rel_kcals = [(float(p["energy_eh"]) - e_min) * to_kcal for p in scored]
    boltz_raw = [math.exp(-min(de, 500.0) / RT_KCAL_298) for de in rel_kcals]
    z_sum = sum(boltz_raw) or 1.0

    # Mark structural duplicates (same energy within 0.08 kcal/mol + Kabsch RMSD < 0.35 A)
    unique_refs: list[tuple[float, np.ndarray | None]] = []
    for rank_i, (p, de_kcal, bval) in enumerate(zip(scored, rel_kcals, boltz_raw), 1):
        p["rank"] = rank_i
        p["rel_kcal"] = round(de_kcal, 3)
        p["rel_kj"] = round((float(p["energy_eh"]) - e_min) * to_kj, 3)
        p["boltzmann_pct"] = round(100.0 * bval / z_sum, 2)
        if have_iso:
            ebind = (float(p["energy_eh"]) - float(host_e) - float(guest_e)) * to_kcal
            p["binding_kcal"] = round(ebind, 3)

        coords = _coords_from_pose(p)
        dup = False
        for ref_de, ref_coords in unique_refs:
            if abs(de_kcal - ref_de) <= 0.08 and coords is not None and ref_coords is not None:
                if _kabsch_rmsd(coords, ref_coords) < 0.35:
                    dup = True
                    break
        p["is_duplicate"] = dup
        if not dup:
            unique_refs.append((de_kcal, coords))

    # Reorder poses list: ranked first, then unranked by original index
    unscored = [p for p in poses if p.get("energy_eh") is None]
    unscored.sort(key=lambda x: x.get("index", 0))
    run["poses"] = scored + unscored

    # Pick lowest-energy converged pose if available, else overall lowest energy
    conv = [p for p in scored if p.get("converged") is True]
    best = conv[0] if conv else scored[0]
    run["best_pose_id"] = best["pose_id"]
    return run


# ---------------------------------------------------------------------------
# Local / WSL2 xTB execution
# ---------------------------------------------------------------------------
def _win_to_wsl_path(p: Path) -> str:
    s = str(p.resolve()).replace("\\", "/")
    m = re.match(r"^([A-Za-z]):/(.*)", s)
    if m:
        return f"/mnt/{m.group(1).lower()}/{m.group(2)}"
    return s


def resolve_xtb_command(xtb_path: str) -> tuple[str, str]:
    """Return ``(mode, executable)`` where mode is ``'native'`` or ``'wsl'``.

    Raises ``FileNotFoundError`` with an actionable message if xTB cannot be found.
    """
    raw = (xtb_path or "").strip()
    if raw.lower().startswith("wsl:"):
        exe = raw[4:].strip() or "xtb"
        if not on_windows():
            return "native", exe
        if not shutil.which("wsl"):
            raise FileNotFoundError("未找到 wsl.exe，无法通过 WSL 调用 xTB。")
        return "wsl", exe

    if on_windows() and raw.startswith("/"):
        if not shutil.which("wsl"):
            raise FileNotFoundError("配置了 Linux 路径但未找到 wsl.exe。")
        return "wsl", raw

    if raw:
        found = shutil.which(raw) or (raw if Path(raw).exists() else None)
        if found:
            return "native", found
        raise FileNotFoundError(
            f"未找到 xTB 可执行文件: {raw}。请在「设置」确认 xTB 路径，"
            "或安装 xtb（Linux/WSL: conda install -c conda-forge xtb，路径可填 wsl:xtb）。"
        )

    # Auto-detect native PATH first, then WSL xtb on Windows
    found = shutil.which("xtb")
    if found:
        return "native", found
    if on_windows() and shutil.which("wsl"):
        try:
            r = subprocess.run(
                ["wsl", "bash", "-lc", "command -v xtb"],
                capture_output=True, text=True, timeout=2.5,
            )
            if r.returncode == 0 and r.stdout.strip():
                return "wsl", r.stdout.strip().splitlines()[-1]
        except Exception:
            pass
    raise FileNotFoundError(
        "未检测到本地 xTB（PATH 与 WSL 均未找到）。\n"
        "可选方案：\n"
        "1) 在 WSL/Linux 安装: conda install -c conda-forge xtb，并在「设置」填写 xtb 路径（Windows 调 WSL 填 wsl:xtb）；\n"
        "2) 使用「RDKit 力场快速预筛 (UFF)」无需安装 xTB 即可优化与排序；\n"
        "3) 下载全部输入文件 (.zip) 到集群运行 xTB，再通过「导入外部 xTB 输出」回传解析最优构型。"
    )


def _xtb_cli_args(
    xyz_name: str,
    charge: int,
    multiplicity: int,
    method: str,
    opt_level: str,
    solvent: str,
    threads: int,
) -> list[str]:
    args = [xyz_name, "--opt", opt_level or "normal"]
    m = (method or "gfn2").lower()
    if m == "gfnff":
        args.append("--gfnff")
    elif m in ("gfn0", "gfn1", "gfn2"):
        args.extend(["--gfn", m.replace("gfn", "")])
    else:
        args.extend(["--gfn", "2"])
    args.extend(["--chrg", str(int(charge)), "--uhf", str(max(0, int(multiplicity) - 1))])
    if solvent:
        args.extend(["--alpb", solvent])
    if threads and int(threads) > 0:
        args.extend(["-P", str(int(threads))])
    return args


def _run_xtb_once(
    run_id: str,
    work_dir: Path,
    xyz_text: str,
    mode: str,
    exe: str,
    charge: int,
    multiplicity: int,
    method: str,
    opt_level: str,
    solvent: str,
    threads: int,
    timeout: int = 900,
) -> tuple[dict[str, Any], str, str]:
    """Run xTB in ``work_dir``; return ``(parsed_dict, out_tail, error_msg)``."""
    work_dir.mkdir(parents=True, exist_ok=True)
    (work_dir / "input.xyz").write_text(xyz_text, encoding="utf-8")
    out_file = work_dir / "xtb.out"
    opt_file = work_dir / "xtbopt.xyz"
    if opt_file.exists():
        opt_file.unlink()

    args = _xtb_cli_args("input.xyz", charge, multiplicity, method, opt_level, solvent, threads)
    env = os.environ.copy()
    env["OMP_NUM_THREADS"] = str(max(1, int(threads)))
    env["OMP_STACKSIZE"] = "2G"

    if mode == "wsl":
        wsl_cwd = _win_to_wsl_path(work_dir)
        quoted = " ".join(shlex.quote(a) for a in [exe, *args])
        cmd = [
            "wsl", "bash", "-lc",
            f"cd {shlex.quote(wsl_cwd)} && OMP_NUM_THREADS={max(1, int(threads))} OMP_STACKSIZE=2G {quoted}",
        ]
        popen_cwd = str(work_dir)
    else:
        cmd = [exe, *args]
        popen_cwd = str(work_dir)

    try:
        with open(out_file, "w", encoding="utf-8") as fp:
            proc = subprocess.Popen(
                cmd, cwd=popen_cwd, env=env,
                stdout=fp, stderr=subprocess.STDOUT,
            )
            with _LOCK:
                _ACTIVE_PROCS[run_id] = proc
            try:
                rc = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                return {}, "", f"xTB 运行超时 (>{timeout}s)"
            finally:
                with _LOCK:
                    _ACTIVE_PROCS.pop(run_id, None)
    except Exception as e:
        return {}, "", f"启动 xTB 失败: {e}"

    out_text = out_file.read_text(encoding="utf-8", errors="ignore") if out_file.exists() else ""
    opt_text = opt_file.read_text(encoding="utf-8", errors="ignore") if opt_file.exists() else ""
    parsed = parse_xtb_output(out_text, opt_text)
    tail = "\n".join(out_text.splitlines()[-30:])
    err = ""
    if parsed["energy_eh"] is None:
        err = f"xTB 退出码 {rc}，未解析到总能量"
    return parsed, tail, err


def start_local_xtb(
    run_id: str,
    xtb_path: str,
    method: str = "gfn2",
    opt_level: str = "normal",
    solvent: str = "",
    threads: int = 4,
    calc_binding: bool = True,
) -> dict[str, Any]:
    """Validate xTB executable and kick off background local/WSL screening."""
    mode, exe = resolve_xtb_command(xtb_path)
    run = get_run(run_id)
    if run is None:
        raise FileNotFoundError(run_id)

    run["status"] = "running"
    run["engine"] = f"xtb ({mode})"
    run["method"] = method
    run["opt_level"] = opt_level
    run["solvent"] = solvent
    run["energy_unit"] = "Eh"
    run["completed"] = 0
    run["error"] = ""
    run["message"] = f"正在使用 {exe} ({method.upper()}) 模拟 {len(run['poses'])} 个构型…"
    save_run(run)

    cancel_ev = _get_cancel_event(run_id)

    def worker() -> None:
        try:
            rdir = run_dir(run_id)
            cur = get_run(run_id)
            if cur is None:
                return

            # 1. Optional isolated host & guest optimization for binding energy
            if calc_binding and not cancel_ev.is_set():
                update_run(run_id, message="正在优化孤立主体 (Host) 以计算结合能…")
                hp, _, _ = _run_xtb_once(
                    run_id, rdir / "isolated" / "host", cur["host_xyz"],
                    mode, exe, cur["host_charge"], cur["host_mult"],
                    method, opt_level, solvent, threads,
                )
                if hp.get("energy_eh") is not None:
                    cur["host_energy_eh"] = hp["energy_eh"]
                if not cancel_ev.is_set():
                    update_run(run_id, message="正在优化孤立客体 (Guest) 以计算结合能…")
                    gp, _, _ = _run_xtb_once(
                        run_id, rdir / "isolated" / "guest", cur["guest_xyz"],
                        mode, exe, cur["guest_charge"], cur["guest_mult"],
                        method, opt_level, solvent, threads,
                    )
                    if gp.get("energy_eh") is not None:
                        cur["guest_energy_eh"] = gp["energy_eh"]
                save_run(cur)

            # 2. Optimize each complex pose
            poses = cur.get("poses") or []
            total = len(poses)
            done = 0
            for p in poses:
                if cancel_ev.is_set():
                    return
                pid = p["pose_id"]
                p["status"] = "running"
                cur["message"] = f"正在优化 {pid} ({done + 1}/{total})…"
                save_run(cur)

                parsed, tail, err = _run_xtb_once(
                    run_id, rdir / "poses" / pid, p["xyz_initial"],
                    mode, exe, cur["charge"], cur["multiplicity"],
                    method, opt_level, solvent, threads,
                )
                if cancel_ev.is_set():
                    return
                p["out_tail"] = tail
                p["error"] = err
                if parsed.get("energy_eh") is not None:
                    p["status"] = "succeeded"
                    p["energy_eh"] = parsed["energy_eh"]
                    p["gnorm"] = parsed.get("gnorm")
                    p["homo_lumo_gap_ev"] = parsed.get("homo_lumo_gap_ev")
                    p["dipole_debye"] = parsed.get("dipole_debye")
                    p["converged"] = parsed.get("converged")
                    if parsed.get("xyz_opt"):
                        p["xyz_opt"] = parsed["xyz_opt"]
                else:
                    p["status"] = "failed"
                done += 1
                cur["completed"] = done
                rank_run_poses(cur)
                save_run(cur)

            n_ok = sum(1 for p in cur["poses"] if p.get("energy_eh") is not None)
            cur["status"] = "succeeded" if n_ok > 0 else "failed"
            cur["message"] = (
                f"xTB 筛选完成：{n_ok}/{total} 个构型成功，最优构型为 {cur.get('best_pose_id')}。"
                if n_ok > 0
                else "所有构型 xTB 优化均失败，请检查日志与电荷/多重度设置。"
            )
            save_run(cur)
        except Exception as e:
            update_run(run_id, status="failed", error=f"xTB 批量运行异常: {e}")
        finally:
            _clear_runtime(run_id)

    threading.Thread(target=worker, daemon=True).start()
    return get_run(run_id) or run


# ---------------------------------------------------------------------------
# Remote SSH xTB execution
# ---------------------------------------------------------------------------
def start_ssh_xtb(
    run_id: str,
    profile,
    xtb_bin: str = "xtb",
    method: str = "gfn2",
    opt_level: str = "normal",
    solvent: str = "",
    threads: int = 4,
    calc_binding: bool = True,
) -> dict[str, Any]:
    """Run xTB screening remotely on an SSH node and pull back all results."""
    from .ssh_runner import _connect, _resolve_remote_dir

    run = get_run(run_id)
    if run is None:
        raise FileNotFoundError(run_id)

    # Verify SSH connection up front so auth issues return immediately
    client = _connect(profile)

    run["status"] = "running"
    run["engine"] = f"xtb (ssh:{profile.host})"
    run["method"] = method
    run["opt_level"] = opt_level
    run["solvent"] = solvent
    run["energy_unit"] = "Eh"
    run["completed"] = 0
    run["error"] = ""
    run["message"] = f"已连接 {profile.host}，正在上传构型并运行 xTB…"
    save_run(run)

    cancel_ev = _get_cancel_event(run_id)

    def _run_remote(sftp, remote_dir: str, local_dir: Path, xyz_text: str,
                    chrg: int, mult: int) -> tuple[dict[str, Any], str, str]:
        local_dir.mkdir(parents=True, exist_ok=True)
        in_local = local_dir / "input.xyz"
        in_local.write_text(xyz_text, encoding="utf-8")

        qdir = shlex.quote(remote_dir)
        _, mo, _ = client.exec_command(f"mkdir -p -- {qdir}")
        mo.channel.recv_exit_status()
        sftp.put(str(in_local), f"{remote_dir}/input.xyz")

        args = _xtb_cli_args("input.xyz", chrg, mult, method, opt_level, solvent, threads)
        qcmd = " ".join(shlex.quote(a) for a in [xtb_bin or "xtb", *args])
        _, so, _ = client.exec_command(
            f"cd -- {qdir} && OMP_NUM_THREADS={max(1, int(threads))} OMP_STACKSIZE=2G {qcmd} > xtb.out 2>&1"
        )
        rc = so.channel.recv_exit_status()

        out_local = local_dir / "xtb.out"
        opt_local = local_dir / "xtbopt.xyz"
        try:
            sftp.get(f"{remote_dir}/xtb.out", str(out_local))
        except Exception:
            pass
        try:
            sftp.get(f"{remote_dir}/xtbopt.xyz", str(opt_local))
        except Exception:
            pass
        out_text = out_local.read_text(encoding="utf-8", errors="ignore") if out_local.exists() else ""
        opt_text = opt_local.read_text(encoding="utf-8", errors="ignore") if opt_local.exists() else ""
        parsed = parse_xtb_output(out_text, opt_text)
        tail = "\n".join(out_text.splitlines()[-30:])
        err = "" if parsed.get("energy_eh") is not None else f"远程 xTB 退出码 {rc}，未解析到能量"
        return parsed, tail, err

    def worker() -> None:
        try:
            base = _resolve_remote_dir(client, profile.scratch_dir)
            r_root = f"{base}/host_guest/{run_id}"
            sftp = client.open_sftp()
            rdir = run_dir(run_id)
            cur = get_run(run_id)
            if cur is None:
                return

            if calc_binding and not cancel_ev.is_set():
                update_run(run_id, message=f"[{profile.host}] 优化孤立主体/客体…")
                hp, _, _ = _run_remote(
                    sftp, f"{r_root}/isolated/host", rdir / "isolated" / "host",
                    cur["host_xyz"], cur["host_charge"], cur["host_mult"],
                )
                if hp.get("energy_eh") is not None:
                    cur["host_energy_eh"] = hp["energy_eh"]
                if not cancel_ev.is_set():
                    gp, _, _ = _run_remote(
                        sftp, f"{r_root}/isolated/guest", rdir / "isolated" / "guest",
                        cur["guest_xyz"], cur["guest_charge"], cur["guest_mult"],
                    )
                    if gp.get("energy_eh") is not None:
                        cur["guest_energy_eh"] = gp["energy_eh"]
                save_run(cur)

            poses = cur.get("poses") or []
            total = len(poses)
            done = 0
            for p in poses:
                if cancel_ev.is_set():
                    return
                pid = p["pose_id"]
                p["status"] = "running"
                cur["message"] = f"[{profile.host}] 正在优化 {pid} ({done + 1}/{total})…"
                save_run(cur)

                parsed, tail, err = _run_remote(
                    sftp, f"{r_root}/poses/{pid}", rdir / "poses" / pid,
                    p["xyz_initial"], cur["charge"], cur["multiplicity"],
                )
                if cancel_ev.is_set():
                    return
                p["out_tail"] = tail
                p["error"] = err
                if parsed.get("energy_eh") is not None:
                    p["status"] = "succeeded"
                    p["energy_eh"] = parsed["energy_eh"]
                    p["gnorm"] = parsed.get("gnorm")
                    p["homo_lumo_gap_ev"] = parsed.get("homo_lumo_gap_ev")
                    p["dipole_debye"] = parsed.get("dipole_debye")
                    p["converged"] = parsed.get("converged")
                    if parsed.get("xyz_opt"):
                        p["xyz_opt"] = parsed["xyz_opt"]
                else:
                    p["status"] = "failed"
                done += 1
                cur["completed"] = done
                rank_run_poses(cur)
                save_run(cur)

            sftp.close()
            n_ok = sum(1 for p in cur["poses"] if p.get("energy_eh") is not None)
            cur["status"] = "succeeded" if n_ok > 0 else "failed"
            cur["message"] = (
                f"远程 xTB ({profile.host}) 完成：{n_ok}/{total} 成功，最优构型 {cur.get('best_pose_id')}。"
                if n_ok > 0 else "远程 xTB 所有构型均失败。"
            )
            save_run(cur)
        except Exception as e:
            update_run(run_id, status="failed", error=f"SSH xTB 运行异常: {e}")
        finally:
            try:
                client.close()
            except Exception:
                pass
            _clear_runtime(run_id)

    threading.Thread(target=worker, daemon=True).start()
    return get_run(run_id) or run


# ---------------------------------------------------------------------------
# Built-in RDKit UFF / MMFF94 force-field screening (offline fallback)
# ---------------------------------------------------------------------------
def _rdkit_mol_with_bonds(xyz_text: str, charge: int, molblock: str = ""):
    from rdkit import Chem
    from rdkit.Chem import rdDetermineBonds

    if molblock:
        m = Chem.MolFromMolBlock(molblock, removeHs=False, sanitize=True)
        if m is not None and m.GetNumConformers() > 0:
            return m
    raw = Chem.MolFromXYZBlock(xyz_text)
    if raw is None:
        raise ValueError("无法解析 XYZ 构象")
    m = Chem.Mol(raw)
    try:
        rdDetermineBonds.DetermineBonds(m, charge=int(charge))
        Chem.SanitizeMol(m)
        return m
    except Exception:
        m = Chem.Mol(raw)
        rdDetermineBonds.DetermineConnectivity(m)
        m.UpdatePropertyCache(strict=False)
        return m


def _ff_optimize_mol(m, max_iters: int = 500) -> tuple[float, np.ndarray, bool]:
    """Optimize RDKit Mol with MMFF94s/MMFF94 if parameterized, else UFF.
    Returns ``(energy_kcal, coords_Nx3, converged)``."""
    from rdkit import Chem
    from rdkit.Chem import AllChem

    try:
        Chem.SanitizeMol(m)
    except Exception:
        m.UpdatePropertyCache(strict=False)
        Chem.GetSymmSSSR(m)

    ff = None
    try:
        if AllChem.MMFFHasAllMoleculeParams(m):
            props = AllChem.MMFFGetMoleculeProperties(m, mmffVariant="MMFF94s")
            if props is not None:
                ff = AllChem.MMFFGetMoleculeForceField(
                    m, props, ignoreInterfragInteractions=False
                )
    except Exception:
        ff = None
    if ff is None:
        ff = AllChem.UFFGetMoleculeForceField(m, ignoreInterfragInteractions=False)
    if ff is None:
        raise ValueError("RDKit 力场无法为该体系分配参数")

    rc = ff.Minimize(maxIts=max_iters)
    energy = float(ff.CalcEnergy())
    conf = m.GetConformer()
    coords = np.array(
        [[conf.GetAtomPosition(i).x, conf.GetAtomPosition(i).y, conf.GetAtomPosition(i).z]
         for i in range(m.GetNumAtoms())],
        dtype=float,
    )
    return energy, coords, (rc == 0)


def start_uff_screening(
    run_id: str,
    host_molblock: str = "",
    guest_molblock: str = "",
    calc_binding: bool = True,
) -> dict[str, Any]:
    """Run built-in RDKit MMFF94s/UFF optimization & ranking across all poses."""
    from rdkit import Chem

    run = get_run(run_id)
    if run is None:
        raise FileNotFoundError(run_id)

    run["status"] = "running"
    run["engine"] = "rdkit-ff"
    run["method"] = "MMFF94s/UFF"
    run["energy_unit"] = "kcal/mol"
    run["completed"] = 0
    run["error"] = ""
    run["message"] = f"正在使用 RDKit 力场 (MMFF94s/UFF) 预优化 {len(run['poses'])} 个构型…"
    save_run(run)

    cancel_ev = _get_cancel_event(run_id)

    def worker() -> None:
        try:
            cur = get_run(run_id)
            if cur is None:
                return
            h_tpl = _rdkit_mol_with_bonds(cur["host_xyz"], cur["host_charge"], host_molblock)
            g_tpl = _rdkit_mol_with_bonds(cur["guest_xyz"], cur["guest_charge"], guest_molblock)
            n_h = h_tpl.GetNumAtoms()

            if calc_binding and not cancel_ev.is_set():
                try:
                    he, _, _ = _ff_optimize_mol(Chem.Mol(h_tpl))
                    ge, _, _ = _ff_optimize_mol(Chem.Mol(g_tpl))
                    cur["host_energy_eh"] = round(he, 4)
                    cur["guest_energy_eh"] = round(ge, 4)
                    save_run(cur)
                except Exception:
                    pass

            # Combined topology template (host + guest, no covalent bonds between them)
            combo_tpl = Chem.CombineMols(h_tpl, g_tpl)
            poses = cur.get("poses") or []
            total = len(poses)
            done = 0
            for p in poses:
                if cancel_ev.is_set():
                    return
                p["status"] = "running"
                cur["message"] = f"正在力场优化 {p['pose_id']} ({done + 1}/{total})…"
                save_run(cur)
                try:
                    els, coords, comment = parse_xyz_text(p["xyz_initial"])
                    m = Chem.Mol(combo_tpl)
                    if m.GetNumAtoms() != len(els):
                        # Fallback if molblock atom order/count differed
                        m = _rdkit_mol_with_bonds(p["xyz_initial"], cur["charge"])
                    else:
                        conf = m.GetConformer()
                        for i, (x, y, z) in enumerate(coords):
                            conf.SetAtomPosition(i, (float(x), float(y), float(z)))
                    e_kcal, opt_coords, conv = _ff_optimize_mol(m, max_iters=600)
                    p["status"] = "succeeded"
                    p["energy_eh"] = round(e_kcal, 4)
                    p["converged"] = conv
                    p["xyz_opt"] = atoms_to_xyz(
                        els, opt_coords,
                        f"energy_kcal: {e_kcal:.4f} | {p['pose_id']} (RDKit FF) | host=1-{n_h}",
                    )
                    p["out_tail"] = f"RDKit MMFF94s/UFF optimization: E = {e_kcal:.4f} kcal/mol (converged={conv})"
                    p["error"] = ""
                except Exception as e:
                    p["status"] = "failed"
                    p["error"] = str(e)
                done += 1
                cur["completed"] = done
                rank_run_poses(cur)
                save_run(cur)

            n_ok = sum(1 for p in cur["poses"] if p.get("energy_eh") is not None)
            cur["status"] = "succeeded" if n_ok > 0 else "failed"
            cur["message"] = (
                f"力场预筛完成：{n_ok}/{total} 成功，最优构型为 {cur.get('best_pose_id')}。"
                "（如需更精确半经验能量，可安装 xTB 后点击「运行 xTB」或导出输入文件到集群运行）"
                if n_ok > 0 else "力场预筛失败。"
            )
            save_run(cur)
        except Exception as e:
            update_run(run_id, status="failed", error=f"RDKit 力场预筛异常: {e}")
        finally:
            _clear_runtime(run_id)

    threading.Thread(target=worker, daemon=True).start()
    return get_run(run_id) or run
