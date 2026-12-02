"""Persistent storage for host-guest screening runs (under data/host_guest/)."""
from __future__ import annotations

import datetime
import json
import re
import shutil
import threading
from pathlib import Path
from typing import Any

from .config import HOST_GUEST_DIR
from .security import is_within

_SAFE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_LOCK = threading.RLock()


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def run_dir(run_id: str) -> Path:
    if not _SAFE_ID.match(run_id or ""):
        raise FileNotFoundError(run_id)
    return HOST_GUEST_DIR / run_id


def _meta_path(run_id: str) -> Path:
    return run_dir(run_id) / "run.json"


def save(run: dict[str, Any]) -> dict[str, Any]:
    rid = run["id"]
    d = run_dir(rid)
    d.mkdir(parents=True, exist_ok=True)
    run.setdefault("created_at", _now())
    run["updated_at"] = _now()
    p = _meta_path(rid)
    tmp = p.with_suffix(".json.tmp")
    with _LOCK:
        tmp.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(p)
    return run


def get(run_id: str) -> dict[str, Any] | None:
    try:
        p = _meta_path(run_id)
    except FileNotFoundError:
        return None
    if not p.exists():
        return None
    with _LOCK:
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return None


def update(run_id: str, **fields: Any) -> dict[str, Any] | None:
    with _LOCK:
        r = get(run_id)
        if r is None:
            return None
        r.update(fields)
        return save(r)


def list_all() -> list[dict[str, Any]]:
    """Return lightweight run summaries ordered newest-first."""
    HOST_GUEST_DIR.mkdir(parents=True, exist_ok=True)
    out: list[dict[str, Any]] = []
    for p in sorted(
        HOST_GUEST_DIR.glob("*/run.json"),
        key=lambda x: x.stat().st_mtime,
        reverse=True,
    ):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        poses = r.get("poses") or []
        best = next((x for x in poses if x.get("pose_id") == r.get("best_pose_id")), None)
        out.append({
            "id": r.get("id"),
            "label": r.get("label") or f"{r.get('host_name', '')} + {r.get('guest_name', '')}",
            "host_id": r.get("host_id", ""),
            "host_name": r.get("host_name", ""),
            "guest_id": r.get("guest_id", ""),
            "guest_name": r.get("guest_name", ""),
            "status": r.get("status", "generated"),
            "engine": r.get("engine", "xtb"),
            "method": r.get("method", "gfn2"),
            "solvent": r.get("solvent", ""),
            "n_poses": len(poses),
            "completed": r.get("completed", 0),
            "best_pose_id": r.get("best_pose_id", ""),
            "best_energy_eh": best.get("energy_eh") if best else None,
            "best_binding_kcal": best.get("binding_kcal") if best else None,
            "energy_unit": r.get("energy_unit", "Eh"),
            "created_at": r.get("created_at", ""),
            "updated_at": r.get("updated_at", ""),
            "message": r.get("message", ""),
            "error": r.get("error", ""),
        })
    return out


def delete(run_id: str) -> bool:
    try:
        d = run_dir(run_id)
    except FileNotFoundError:
        return False
    if d.exists() and is_within(d, HOST_GUEST_DIR):
        with _LOCK:
            shutil.rmtree(d, ignore_errors=True)
        return True
    return False
