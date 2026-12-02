"""Unit & FastAPI integration tests for optical / chiroptical spectra
(UV-Vis, Fluorescence, CD/ECD, CPL) parsing, simulation & .gjf recommendation.

Run from ``backend/``:  python -m pytest -v
"""
from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.chemistry.importer import from_smiles
from app.chemistry.spectra import (
    AU_D_TO_1E40_CGS,
    AU_M_TO_1E20_CGS,
    parse_gaussian_spectra,
    simulate_spectrum,
)
from app.jobs_store import create as create_job, delete as delete_job
from app.main import app
from app.molecules_store import delete as delete_molecule, save as save_molecule

# Realistic Gaussian 16 opt td(nstates=4,root=1) log with 2 optimization steps
# (Step 1 = vertical absorption at S0 geometry; Step 2 = converged S1 minimum).
SAMPLE_OPT_TD_LOG = """\
 Entering Gaussian System, Link 0=g16
 ----------------------------------------------------------------------
 #p opt td(nstates=4,root=1) cam-b3lyp Def2TZVP em=gd3bj scrf=(pcm,solv
 ent=chloroform)
 ----------------------------------------------------------------------
    42 alpha electrons       42 beta electrons

 Ground to excited state transition electric dipole moments (Au):
       state          X           Y           Z        Dip. S.      Osc.
         1         0.1000      1.5000      0.0000      2.2600      0.2000
         2        -0.5000      0.2000      0.1000      0.3000      0.0320

 Excitation energies and oscillator strengths:

 Excited State   1:      Singlet-A      3.5424 eV  350.00 nm  f=0.2000  <S**2>=0.000
      42 -> 43         0.69200
 This state for optimization and/or second-order correction.

 Excited State   2:      Singlet-A      4.4280 eV  280.00 nm  f=0.0320  <S**2>=0.000
      41 -> 43         0.68000

 --- Optimization Step 2 (converged S1 minimum) ---

 Ground to excited state transition electric dipole moments (Au):
       state          X           Y           Z        Dip. S.      Osc.
         1         0.0000      1.4142      0.0000      2.0000      0.1450
         2         1.2000      0.0000      0.0000      1.4400      0.1500
         3         0.0000      0.0000      2.0000      4.0000      0.5200

 Ground to excited state transition magnetic dipole moments (Au):
       state          X           Y           Z
         1         0.0000      0.0500      0.0000
         2         0.0800      0.0000      0.0000
         3         0.0000      0.0000     -0.0600

 1/2[<0|r|b>*<b|rxl|0> + (<0|rxdel|b>*<b|r|0>)*] (Au)
 Rotatory Strengths (R) in cgs (10**-40 erg-esu-cm/Gauss)
       state          XX          YY          ZZ     R(velocity)     E-M Angle
         1         0.0000    100.0000      0.0000      33.3333       12.50
         2       -90.0000      0.0000      0.0000     -45.2500      158.30
         3         0.0000      0.0000     168.0000      56.0000       21.40

 <0|r|b>*<b|rxl|0> (Au)
 Rotatory Strengths (R) in cgs (10**-40 erg-esu-cm/Gauss)
       state          XX          YY          ZZ     R(length)
         1         0.0000    100.0000      0.0000      33.3360
         2       -90.0000      0.0000      0.0000     -45.2586
         3         0.0000      0.0000    -170.0000     -56.5732

 Excitation energies and oscillator strengths:

 Excited State   1:      Singlet-A      2.9520 eV  420.00 nm  f=0.1450  <S**2>=0.000
      42 -> 43         0.69500
      41 -> 44         0.10000
 This state for optimization and/or second-order correction.

 Excited State   2:      Singlet-A      3.8745 eV  320.00 nm  f=0.1500  <S**2>=0.000
      41 -> 43         0.67000

 Excited State   3:      Singlet-A      4.7686 eV  260.00 nm  f=0.5200  <S**2>=0.000
      42 -> 44         0.68500
 Normal termination of Gaussian 16
"""

# Minimal single-point TD log without dipole tables (e.g. non-#p or trimmed log)
SAMPLE_MINIMAL_TD_LOG = """\
 ----------------------------------------------------------------------
 # opt B3LYP/Def2SVP
 ----------------------------------------------------------------------
 Normal termination of Gaussian 16
 --Link1--
 ----------------------------------------------------------------------
 # td(nstates=3) PBE1PBE/Def2TZVP
 ----------------------------------------------------------------------
    10 alpha electrons       10 beta electrons

 Excitation energies and oscillator strengths:

 Excited State   1:      Singlet-A      4.1328 eV  300.00 nm  f=0.3500  <S**2>=0.000
      10 -> 11         0.70000

 Excited State   2:      Singlet-A      5.1660 eV  240.00 nm  f=0.1200  <S**2>=0.000
       9 -> 11         0.65000
 Normal termination of Gaussian 16
"""


def test_parse_opt_td_and_all_four_spectra():
    parsed = parse_gaussian_spectra(SAMPLE_OPT_TD_LOG)
    assert parsed["is_opt_td"] is True
    assert parsed["n_td_steps"] == 2
    assert parsed["target_root"] == 1
    assert parsed["has_rotatory"] is True
    assert parsed["has_dipoles"] is True
    assert parsed["has_magnetic"] is True
    assert len(parsed["states"]) == 3

    s1 = parsed["states"][0]
    assert s1["wavelength_nm"] == pytest.approx(420.0, abs=0.1)
    assert "H→L" in s1["mo_summary"]
    assert s1["r_vel"] == pytest.approx(33.3333, abs=1e-3)
    assert s1["em_angle_deg"] == pytest.approx(12.5, abs=0.01)

    # Exact g_lum check: 4 R / (D_cgs + |m|_cgs^2)
    d_cgs = 2.0 * AU_D_TO_1E40_CGS
    m_cgs = 0.05 * AU_M_TO_1E20_CGS
    expected_g = 4.0 * 33.3333 / (d_cgs + m_cgs ** 2)
    assert s1["g_vel"] == pytest.approx(expected_g, rel=1e-3)

    # 1. UV-Vis
    uv = simulate_spectrum(parsed, kind="uvvis", fwhm_ev=0.35, x_unit="nm")
    assert uv["signed"] is False
    assert uv["highlights"]["brightest_state"] == 3
    assert uv["highlights"]["eps_max"] > 10000
    assert len(uv["curve"]) == 500
    assert len(uv["peaks"]) >= 1

    # 2. Fluorescence (auto Stokes shift from step 1 350 nm -> final 420 nm)
    fl = simulate_spectrum(parsed, kind="fluorescence", fwhm_ev=0.30, x_unit="nm", emit_state=1)
    assert fl["warnings"] == []
    assert fl["highlights"]["lambda_em_nm"] == pytest.approx(420.0, abs=0.2)
    assert fl["highlights"]["lambda_abs_init_nm"] == pytest.approx(350.0, abs=0.2)
    assert fl["highlights"]["stokes_nm"] == pytest.approx(70.0, abs=0.5)
    assert fl["highlights"]["k_r_s1"] > 1e7
    assert fl["highlights"]["tau_ns"] is not None and fl["highlights"]["tau_ns"] > 0
    assert max(p["y"] for p in fl["curve"]) == pytest.approx(100.0, abs=0.5)

    # 3. CD / ECD (signed curve with both positive & negative Cotton bands)
    ecd = simulate_spectrum(parsed, kind="ecd", fwhm_ev=0.35, gauge="velocity", x_unit="nm")
    assert ecd["signed"] is True
    assert ecd["highlights"]["pos_peak_de"] > 0
    assert ecd["highlights"]["neg_peak_de"] < 0

    ecd_len = simulate_spectrum(parsed, kind="ecd", fwhm_ev=0.35, gauge="length", x_unit="nm")
    assert ecd_len["sticks"][2]["r_val"] == pytest.approx(-56.5732, abs=1e-3)

    # 4. CPL (S1 minimum chiroptical emission)
    cpl = simulate_spectrum(parsed, kind="cpl", fwhm_ev=0.30, gauge="velocity", emit_state=1)
    assert cpl["signed"] is True
    assert cpl["warnings"] == []
    assert cpl["highlights"]["cpl_sign"] == "+"
    assert cpl["highlights"]["g_lum"] == pytest.approx(expected_g, rel=1e-3)
    assert cpl["highlights"]["em_angle_deg"] == pytest.approx(12.5, abs=0.01)

    # 5. GaussView default broadening (HWHM = 0.333 eV <=> FWHM = 0.666 eV <=> sigma = 0.400 eV)
    ecd_gv = simulate_spectrum(parsed, kind="ecd")
    assert ecd_gv["highlights"]["fwhm_ev"] == pytest.approx(0.666, abs=1e-3)
    assert ecd_gv["highlights"]["hwhm_ev"] == pytest.approx(0.333, abs=1e-3)
    assert ecd_gv["highlights"]["sigma_ev"] == pytest.approx(0.400, abs=1e-3)

    # 6. Lorentzian peak height is lower than Gaussian by sqrt(pi * ln 2) (~1.4757) for equal area
    uv_g = simulate_spectrum(parsed, kind="uvvis", fwhm_ev=0.5, lineshape="gaussian", x_unit="ev")
    uv_l = simulate_spectrum(parsed, kind="uvvis", fwhm_ev=0.5, lineshape="lorentzian", x_unit="ev")
    assert uv_l["highlights"]["eps_max"] < uv_g["highlights"]["eps_max"]


def test_minimal_two_link_s0_then_td_and_warnings():
    parsed = parse_gaussian_spectra(SAMPLE_MINIMAL_TD_LOG)
    # Step 1 was ground-state opt (no td), Step 2 was vertical td -> NOT opt td!
    assert parsed["is_opt_td"] is False
    assert parsed["has_rotatory"] is False
    assert parsed["has_dipoles"] is False
    assert parsed["states"][0]["d_au"] > 0  # exact fallback from f and dE

    # Requesting CPL on a non-opt-td log without R should emit two helpful warnings
    cpl = simulate_spectrum(parsed, kind="cpl")
    assert len(cpl["warnings"]) == 2

    # Requesting Fluorescence warns about non-opt-td
    fl = simulate_spectrum(parsed, kind="fluorescence")
    assert len(fl["warnings"]) == 1


def test_spectra_api_endpoints_end_to_end(tmp_path: Path):
    client = TestClient(app)

    # 1. Presets list
    r_pre = client.get("/api/spectra/presets")
    assert r_pre.status_code == 200
    ids = [p["id"] for p in r_pre.json()["presets"]]
    assert ids == ["uvvis", "fluorescence", "ecd", "cpl"]

    mol = save_molecule(from_smiles("CC(N)C(=O)O", "test_alanine"))
    jid = "job-test-spec01"
    log_file = tmp_path / "chiral_cpl.log"
    log_file.write_text(SAMPLE_OPT_TD_LOG, encoding="utf-8")
    delete_job(jid)
    create_job(
        jid,
        status="succeeded",
        kind="local",
        molecule_id=mol.id,
        molecule_name="test_alanine",
        spec_label="CAM-B3LYP/Def2TZVP",
        log_path=str(log_file),
    )

    try:
        # 2. Recommend .gjf for all 4 spectrum types (including 2-step --Link1--)
        for st, two_step in [
            ("uvvis", False),
            ("uvvis", True),
            ("fluorescence", True),
            ("ecd", False),
            ("cpl", True),
        ]:
            r_rec = client.post("/api/spectra/recommend-gjf", json={
                "molecule_id": mol.id,
                "spectrum_type": st,
                "solvent": "chloroform",
                "accuracy": "standard",
                "two_step_link1": two_step,
            })
            assert r_rec.status_code == 200
            d = r_rec.json()
            assert d["basis_valid"] is True
            assert "#p " in d["gjf"]
            assert "scrf=(pcm,solvent=chloroform)" in d["gjf"]
            if two_step:
                assert "--Link1--" in d["gjf"]
                assert "geom=check guess=read" in d["gjf"]
                assert len(d["workflow_steps"]) == 2
            else:
                assert "--Link1--" not in d["gjf"]
            if st in ("fluorescence", "cpl"):
                assert "opt td(" in d["gjf"]

        # 3. Standard /api/gjf/recommend + /api/gjf/generate also support ecd/cpl with #p
        r_m = client.post("/api/gjf/recommend", json={
            "molecule_id": mol.id,
            "task": "cpl",
            "solvent": "water",
            "accuracy": "high",
        })
        assert r_m.status_code == 200
        spec = r_m.json()
        assert spec["functional"] == "wB97XD"
        assert spec["dispersion"] == ""
        assert "opt td(" in spec["route"]

        r_g = client.post("/api/gjf/generate", json={"molecule_id": mol.id, "spec": spec})
        assert r_g.status_code == 200
        assert r_g.json()["gjf"].find("#p ") != -1

        # 4. Parse spectrum from job_id
        r_job = client.post("/api/spectra/parse", json={
            "job_id": jid,
            "kind": "cpl",
            "x_unit": "nm",
            "gauge": "velocity",
        })
        assert r_job.status_code == 200
        dj = r_job.json()
        assert dj["kind"] == "cpl"
        assert dj["highlights"]["cpl_sign"] == "+"
        assert dj["highlights"]["g_lum"] > 0

        # 5. Parse spectrum from uploaded content (eV unit, Lorentzian)
        r_up = client.post("/api/spectra/parse", json={
            "content": SAMPLE_OPT_TD_LOG,
            "filename": "demo_cpl.log",
            "kind": "ecd",
            "lineshape": "lorentzian",
            "x_unit": "ev",
        })
        assert r_up.status_code == 200
        assert r_up.json()["source_name"] == "demo_cpl"
        assert r_up.json()["x_unit"] == "ev"

        # 6. Export CSV (curve & states)
        r_csv1 = client.post("/api/spectra/export-csv", json={
            "job_id": jid,
            "kind": "uvvis",
            "what": "curve",
        })
        assert r_csv1.status_code == 200
        assert r_csv1.content.startswith(b"\xef\xbb\xbf")
        rows1 = list(csv.reader(io.StringIO(r_csv1.content.decode("utf-8-sig"))))
        assert len(rows1) == 501  # header + 500 points

        r_csv2 = client.post("/api/spectra/export-csv", json={
            "job_id": jid,
            "kind": "cpl",
            "what": "states",
        })
        assert r_csv2.status_code == 200
        rows2 = list(csv.DictReader(io.StringIO(r_csv2.content.decode("utf-8-sig"))))
        assert len(rows2) == 3
        assert "g_vel" in rows2[0] and "mo_summary" in rows2[0]
    finally:
        delete_molecule(mol.id)
        delete_job(jid)
