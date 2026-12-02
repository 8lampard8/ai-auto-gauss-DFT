"""Tests for host-guest complex generation, xTB parsing/ranking, and API workflow.

Run from ``backend/``:  python -m pytest -q
"""
from __future__ import annotations

import io
import time
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.chemistry.host_guest import (
    generate_complex_poses,
    parse_xyz_text,
)
from app.chemistry.importer import from_smiles
from app.exec.xtb_runner import HARTREE_TO_KCAL, parse_xtb_output, rank_run_poses
from app.host_guest_store import delete as delete_run
from app.main import app
from app.molecules_store import delete as delete_molecule, save as save_molecule

SAMPLE_XTB_OUT = """\
      -----------------------------------------------------------
     |                   =====================                   |
     |                           x T B                           |
     |                   =====================                   |
      -----------------------------------------------------------
   *** GEOMETRY OPTIMIZATION CONVERGED AFTER 42 ITERATIONS ***

         :::::::::::::::::::::::::::::::::::::::::::::::::::::
         ::                     SUMMARY                     ::
         :::::::::::::::::::::::::::::::::::::::::::::::::::::
         :: total energy             -48.123456789012 Eh    ::
         :: gradient norm              0.000234567890 Eh/a0 ::
         :: HOMO-LUMO gap              3.845000000000 eV    ::
         :::::::::::::::::::::::::::::::::::::::::::::::::::::
      -------------------------------------------------
     | TOTAL ENERGY              -48.123456789012 Eh   |
     | GRADIENT NORM               0.000234567890 Eh/a0 |
     | HOMO-LUMO GAP               3.845000000000 eV   |
      -------------------------------------------------
 molecular dipole:
                  x           y           z       tot (Debye)
   q only:       0.100       0.200      -0.300
     full:       0.420      -0.150       2.310       2.352
 normal termination of xtb
"""


def _fake_opt_xyz(energy_eh: float, shift: float = 0.0) -> str:
    return (
        "3\n"
        f"energy: {energy_eh:.10f} gnorm: 0.000123 xtb: 6.7.1\n"
        f"O  {0.0 + shift:12.6f}   0.000000   0.117300\n"
        f"H  {0.0 + shift:12.6f}   0.757200  -0.469200\n"
        f"H  {0.0 + shift:12.6f}  -0.757200  -0.469200\n"
    )


def test_parse_xtb_output_full_and_xyz_only():
    p = parse_xtb_output(SAMPLE_XTB_OUT, _fake_opt_xyz(-48.1234567890))
    assert p["energy_eh"] == pytest.approx(-48.123456789012)
    assert p["gnorm"] == pytest.approx(0.000234567890)
    assert p["homo_lumo_gap_ev"] == pytest.approx(3.845)
    assert p["dipole_debye"] == pytest.approx(2.352)
    assert p["converged"] is True
    assert p["cycles"] == 42
    assert p["xyz_opt"].startswith("3\n")

    # xtbopt.xyz alone (no xtb.out) still yields energy & gnorm
    p2 = parse_xtb_output("", _fake_opt_xyz(-50.5))
    assert p2["energy_eh"] == pytest.approx(-50.5)
    assert p2["gnorm"] == pytest.approx(0.000123)
    assert p2["converged"] is True


def test_rank_run_poses_boltzmann_and_binding():
    run = {
        "energy_unit": "Eh",
        "host_energy_eh": -30.0000,
        "guest_energy_eh": -18.0000,
        "poses": [
            {"pose_id": "pose_01", "index": 1, "energy_eh": -48.0100, "converged": True,
             "xyz_opt": _fake_opt_xyz(-48.0100)},
            {"pose_id": "pose_02", "index": 2, "energy_eh": -48.0200, "converged": True,
             "xyz_opt": _fake_opt_xyz(-48.0200, shift=1.0)},
            {"pose_id": "pose_03", "index": 3, "energy_eh": -48.01999, "converged": True,
             "xyz_opt": _fake_opt_xyz(-48.01999, shift=1.0)},  # duplicate of pose_02
            {"pose_id": "pose_04", "index": 4, "energy_eh": None, "converged": False, "xyz_opt": ""},
        ],
    }
    rank_run_poses(run)
    assert run["best_pose_id"] == "pose_02"
    p_best = run["poses"][0]
    assert p_best["pose_id"] == "pose_02"
    assert p_best["rank"] == 1
    assert p_best["rel_kcal"] == pytest.approx(0.0)
    assert p_best["binding_kcal"] == pytest.approx(-0.02 * HARTREE_TO_KCAL, abs=1e-2)
    assert run["poses"][1]["is_duplicate"] is True
    assert sum(p["boltzmann_pct"] for p in run["poses"][:3]) == pytest.approx(100.0, abs=0.1)


def test_generate_complex_poses_with_counterpoise():
    # Crown-ether-like macrocycle + L-Arg
    host = from_smiles("C1COCCOCCOCCOCCO1", "15-crown-5")
    guest = from_smiles("N=C(N)NCCC[C@H](N)C(=O)O", "L-Arg")
    gen = generate_complex_poses(
        host, guest,
        n_poses=8, mode="auto", min_clearance=2.0, guest_confs=2,
        gjf_counterpoise=True,
    )
    assert len(gen["poses"]) == 8
    assert len({p["strategy"] for p in gen["poses"]}) >= 3
    assert gen["n_host_atoms"] == len(host.atoms)
    assert gen["n_guest_atoms"] == len(guest.atoms)
    for p in gen["poses"]:
        els, coords, _ = parse_xyz_text(p["xyz_initial"])
        assert len(els) == len(host.atoms) + len(guest.atoms)
        assert coords.shape == (len(els), 3)
        assert p["min_inter_dist"] >= 1.5
        assert "counterpoise=2" in p["gjf"]
        assert "(Fragment=1)" in p["gjf"] and "(Fragment=2)" in p["gjf"]


def test_host_guest_api_full_lifecycle():
    client = TestClient(app)
    created_mols: list[str] = []
    created_runs: list[str] = []

    try:
        # 1. Presets endpoint
        r = client.get("/api/host-guest/presets")
        assert r.status_code == 200
        ids = [g["id"] for g in r.json()["guests"]]
        assert "l-arg-neutral" in ids and "d-arg-neutral" in ids

        # 2. Import chiral host + L-Arg + D-Arg
        host = save_molecule(from_smiles("C1COCCOCCOCCOCCO1", "TestHost"))
        created_mols.append(host.id)

        rl = client.post("/api/host-guest/import-preset/l-arg-neutral")
        rd = client.post("/api/host-guest/import-preset/d-arg-neutral")
        assert rl.status_code == 200 and rd.status_code == 200
        l_arg, d_arg = rl.json(), rd.json()
        created_mols.extend([l_arg["id"], d_arg["id"]])

        # 3. Generate multi-guess inputs for Host+L-Arg and Host+D-Arg
        g_l = client.post("/api/host-guest/generate", json={
            "host_id": host.id, "guest_id": l_arg["id"],
            "label": "TestHost + L-Arg", "n_poses": 4, "guest_confs": 2,
            "auto_simulate": "none",
        })
        g_d = client.post("/api/host-guest/generate", json={
            "host_id": host.id, "guest_id": d_arg["id"],
            "label": "TestHost + D-Arg", "n_poses": 4, "guest_confs": 2,
            "auto_simulate": "none",
        })
        assert g_l.status_code == 200 and g_d.status_code == 200
        run_l, run_d = g_l.json(), g_d.json()
        created_runs.extend([run_l["id"], run_d["id"]])
        assert len(run_l["poses"]) == 4

        # 4. Import external xTB outputs for both runs & verify optimal ranking
        p1_xyz = run_l["poses"][0]["xyz_initial"]
        p2_xyz = run_l["poses"][1]["xyz_initial"]
        p2_opt = p2_xyz.splitlines()[0] + "\nenergy: -120.035000 gnorm: 0.0001\n" + "\n".join(p2_xyz.splitlines()[2:]) + "\n"
        p1_opt = p1_xyz.splitlines()[0] + "\nenergy: -120.020000 gnorm: 0.0002\n" + "\n".join(p1_xyz.splitlines()[2:]) + "\n"

        imp_l = client.post(f"/api/host-guest/runs/{run_l['id']}/import-outputs", json={
            "files": [
                {"filename": "host.out", "content": "| TOTAL ENERGY -80.000000 Eh |"},
                {"filename": "guest.out", "content": "| TOTAL ENERGY -40.000000 Eh |"},
                {"filename": "poses/pose_01/xtbopt.xyz", "content": p1_opt},
                {"filename": "poses/pose_02/xtbopt.xyz", "content": p2_opt},
            ],
        })
        assert imp_l.status_code == 200
        res_l = imp_l.json()
        assert res_l["best_pose_id"] == "pose_02"
        assert res_l["poses"][0]["binding_kcal"] == pytest.approx(-0.035 * HARTREE_TO_KCAL, abs=0.05)

        imp_d = client.post(f"/api/host-guest/runs/{run_d['id']}/import-outputs", json={
            "files": [
                {"filename": "host.out", "content": "| TOTAL ENERGY -80.000000 Eh |"},
                {"filename": "guest.out", "content": "| TOTAL ENERGY -40.000000 Eh |"},
                {"filename": "poses/pose_01/xtbopt.xyz", "content": p1_opt},
            ],
        })
        assert imp_d.status_code == 200

        # 5. Compare Host+L-Arg vs Host+D-Arg
        cmp_r = client.get(f"/api/host-guest/compare?run_a={run_l['id']}&run_b={run_d['id']}")
        assert cmp_r.status_code == 200
        cmp_d = cmp_r.json()
        assert cmp_d["preferred"] == "A"
        assert cmp_d["dd_binding_kcal"] < 0
        assert cmp_d["selectivity_ratio_298k"] > 1.0

        # 6. Save best conformer to Molecules
        sv = client.post(f"/api/host-guest/runs/{run_l['id']}/save-pose", json={"use_optimized": True})
        assert sv.status_code == 200
        saved_mol = sv.json()["molecule"]
        created_mols.append(saved_mol["id"])
        assert len(saved_mol["atoms"]) == len(host.atoms) + len(l_arg["atoms"])
        assert "%chk=job.chk" in sv.json()["gjf"]

        # 7. Download ZIP bundle
        zp = client.get(f"/api/host-guest/runs/{run_l['id']}/download-bundle")
        assert zp.status_code == 200
        with zipfile.ZipFile(io.BytesIO(zp.content)) as zf:
            names = set(zf.namelist())
            assert {"host.xyz", "guest.xyz", "run_xtb_all.sh", "summary.csv",
                    "best_conformer.xyz", "best_conformer.gjf"} <= names

        # 8. Built-in RDKit FF simulation works offline
        g_ff = client.post("/api/host-guest/generate", json={
            "host_id": host.id, "guest_id": l_arg["id"],
            "n_poses": 2, "guest_confs": 1, "auto_simulate": "rdkit_ff",
        })
        assert g_ff.status_code == 200
        ff_id = g_ff.json()["id"]
        created_runs.append(ff_id)
        for _ in range(40):
            st = client.get(f"/api/host-guest/runs/{ff_id}").json()
            if st["status"] in ("succeeded", "failed"):
                break
            time.sleep(0.15)
        assert st["status"] == "succeeded"
        assert st["best_pose_id"] in ("pose_01", "pose_02")
        assert st["poses"][0]["xyz_opt"] != ""
        # Inter-fragment interactions must be active (binding energy != 0)
        assert st["poses"][0]["binding_kcal"] is not None
        assert st["poses"][0]["binding_kcal"] < -0.5
    finally:
        for rid in created_runs:
            delete_run(rid)
        for mid in created_mols:
            delete_molecule(mid)
