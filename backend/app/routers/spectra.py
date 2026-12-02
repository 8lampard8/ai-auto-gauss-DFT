"""Optical & chiroptical spectra endpoints (UV-Vis, Fluorescence, CD/ECD, CPL).

Supports:
- Reading Gaussian .log/.out files (either directly uploaded or from a saved job)
  and simulating broadened UV-Vis, Fluorescence, CD (ECD), and CPL spectra.
- Exporting broadened curves or excited-state transition tables as CSV.
- Recommending & generating tailored Gaussian 16 .gjf input files (including
  #p and optional 2-step --Link1-- workflows) for each target spectrum type.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from ..chemistry.basis_sets import validate_basis
from ..chemistry.method_recommender import SPECTRUM_PRESETS, recommend_spectrum_gjf
from ..chemistry.spectra import parse_gaussian_spectra, simulate_spectrum, spectrum_to_csv
from ..jobs_store import get as get_job
from ..molecules_store import load as load_molecule

router = APIRouter(tags=["spectra"])

SpectrumKind = Literal["uvvis", "fluorescence", "ecd", "cpl"]


class ParseSpectrumRequest(BaseModel):
    content: str = ""
    filename: str = ""
    job_id: str = ""
    kind: SpectrumKind = "uvvis"
    fwhm_ev: float = 0.666  # GaussView default: HWHM = 0.333 eV (sigma = 0.400 eV)
    lineshape: Literal["gaussian", "lorentzian"] = "gaussian"
    x_unit: Literal["nm", "ev", "cm1"] = "nm"
    x_min: float | None = None
    x_max: float | None = None
    n_points: int = 500
    shift_ev: float = 0.0
    gauge: Literal["velocity", "length"] = "velocity"
    emit_state: int = 1
    refractive_index: float = 1.0


class ExportSpectrumCsvRequest(ParseSpectrumRequest):
    what: Literal["curve", "states"] = "curve"


class RecommendSpectrumGjfRequest(BaseModel):
    molecule_id: str
    spectrum_type: SpectrumKind = "uvvis"
    solvent: str = ""
    accuracy: Literal["fast", "standard", "high"] = "standard"
    nstates: int | None = None
    root: int = 1
    two_step_link1: bool = False
    charge: int | None = None
    multiplicity: int | None = None
    memory: str = "8GB"
    nproc: int = 4


def _load_log_text(req: ParseSpectrumRequest) -> tuple[str, str]:
    if (req.content or "").strip():
        name = (req.filename.rsplit(".", 1)[0] if req.filename else "") or "uploaded_log"
        return req.content, name
    if req.job_id:
        job = get_job(req.job_id)
        if job is None:
            raise HTTPException(404, f"job {req.job_id} not found")
        log_path = job.get("log_path") or ""
        if not log_path or not Path(log_path).exists():
            raise HTTPException(400, "该任务尚无 Gaussian 日志 (.log)，无法解析光谱")
        text = Path(log_path).read_text(encoding="utf-8", errors="ignore")
        if not text.strip():
            raise HTTPException(400, "Gaussian 日志为空")
        name = job.get("molecule_name") or req.job_id
        return text, name
    raise HTTPException(400, "请上传 Gaussian .log/.out 文件或选择一个已有任务")


def _parse_and_sim(req: ParseSpectrumRequest) -> dict:
    text, source_name = _load_log_text(req)
    try:
        parsed = parse_gaussian_spectra(text)
    except ValueError as e:
        raise HTTPException(400, str(e))

    sim = simulate_spectrum(
        parsed,
        kind=req.kind,
        fwhm_ev=req.fwhm_ev,
        lineshape=req.lineshape,
        x_unit=req.x_unit,
        x_min=req.x_min,
        x_max=req.x_max,
        n_points=req.n_points,
        shift_ev=req.shift_ev,
        gauge=req.gauge,
        emit_state=req.emit_state,
        refractive_index=req.refractive_index,
    )
    sim["source_name"] = source_name
    sim["has_rotatory"] = parsed.get("has_rotatory", False)
    sim["has_dipoles"] = parsed.get("has_dipoles", False)
    sim["has_magnetic"] = parsed.get("has_magnetic", False)
    sim["is_opt_td"] = parsed.get("is_opt_td", False)
    sim["n_td_steps"] = parsed.get("n_td_steps", 1)
    sim["target_root"] = parsed.get("target_root", 1)
    return sim


@router.get("/spectra/presets")
def list_spectrum_presets() -> dict:
    return {"presets": list(SPECTRUM_PRESETS.values())}


@router.post("/spectra/recommend-gjf")
def recommend_spectrum_input(req: RecommendSpectrumGjfRequest) -> dict:
    try:
        mol = load_molecule(req.molecule_id)
    except FileNotFoundError:
        raise HTTPException(404, f"molecule {req.molecule_id} not found")
    try:
        res = recommend_spectrum_gjf(
            mol,
            req.spectrum_type,
            solvent=req.solvent,
            accuracy=req.accuracy,
            nstates=req.nstates,
            root=req.root,
            two_step_link1=req.two_step_link1,
            charge=req.charge,
            multiplicity=req.multiplicity,
            memory=req.memory,
            nproc=req.nproc,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    ok, msg = validate_basis(res["spec"].basis)
    res["basis_valid"] = ok
    res["basis_warning"] = "" if ok else msg
    return res


@router.post("/spectra/parse")
def parse_spectrum(req: ParseSpectrumRequest) -> dict:
    return _parse_and_sim(req)


@router.post("/spectra/export-csv")
def export_spectrum_csv(req: ExportSpectrumCsvRequest) -> Response:
    sim = _parse_and_sim(req)
    csv_text = spectrum_to_csv(sim, what=req.what)
    safe_kind = req.kind
    suffix = "states" if req.what == "states" else "curve"
    filename = f"{safe_kind}_{suffix}.csv"
    return Response(
        content=csv_text.encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
