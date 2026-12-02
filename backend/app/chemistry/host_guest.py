"""Host-Guest complexation initial-guess generator and batch input builder.

Generates diverse, clash-free 3D host-guest complex guesses suitable for
semi-empirical screening (GFN2-xTB / GFN1-xTB / GFN-FF) and subsequent DFT
refinement (Gaussian):

* Principal-axis alignment (SVD) to detect macrocyclic / cage cavities and
  molecular faces automatically.
* Multiple chemically motivated placement modes:
  - ``cavity``: axial head-in / tail-in inclusion + azimuthal / tilted poses
  - ``polar_hbond``: orient polar N/O/S/F sites of guest toward host polar sites
  - ``face_portal``: top/bottom face capping for pi-pi / CH-pi interactions
  - ``surface`` / ``random``: Fibonacci-sphere directions + uniform SO(3) rotations
* Optional RDKit ETKDGv3 multi-conformer sampling for flexible guests (such as
  L-Arg / D-Arg).
* Generates ready-to-run ``.xyz`` files, Gaussian ``.gjf`` inputs, and portable
  ``run_xtb_all.sh`` / ``run_xtb_all.ps1`` scripts.
"""
from __future__ import annotations

import math
import uuid
from typing import Any

import numpy as np

from ..schemas import Atom, MethodSpec, Molecule
from .gjf_writer import generate_gjf

# ---------------------------------------------------------------------------
# Built-in chiral / supramolecular guest presets (verified CIP stereochemistry)
# ---------------------------------------------------------------------------
GUEST_PRESETS: list[dict[str, Any]] = [
    {
        "id": "l-arg-neutral",
        "name": "L-Arg",
        "label_zh": "L-Arg (精氨酸·中性)",
        "label_en": "L-Arg (neutral)",
        "smiles": "N=C(N)NCCC[C@H](N)C(=O)O",
        "charge": 0,
        "multiplicity": 1,
        "group": "arginine",
    },
    {
        "id": "d-arg-neutral",
        "name": "D-Arg",
        "label_zh": "D-Arg (精氨酸·中性)",
        "label_en": "D-Arg (neutral)",
        "smiles": "N=C(N)NCCC[C@@H](N)C(=O)O",
        "charge": 0,
        "multiplicity": 1,
        "group": "arginine",
    },
    {
        "id": "l-arg-zwit",
        "name": "L-Arg (zwitterion)",
        "label_zh": "L-Arg (两性离子, 0)",
        "label_en": "L-Arg (zwitterion, 0)",
        "smiles": "N=C(N)NCCC[C@H]([NH3+])C(=O)[O-]",
        "charge": 0,
        "multiplicity": 1,
        "group": "arginine",
    },
    {
        "id": "d-arg-zwit",
        "name": "D-Arg (zwitterion)",
        "label_zh": "D-Arg (两性离子, 0)",
        "label_en": "D-Arg (zwitterion, 0)",
        "smiles": "N=C(N)NCCC[C@@H]([NH3+])C(=O)[O-]",
        "charge": 0,
        "multiplicity": 1,
        "group": "arginine",
    },
    {
        "id": "l-arg-cation",
        "name": "L-Arg (+1)",
        "label_zh": "L-Arg (生理 pH 质子化, +1)",
        "label_en": "L-Arg (physiological pH, +1)",
        "smiles": "NC(=[NH2+])NCCC[C@H]([NH3+])C(=O)[O-]",
        "charge": 1,
        "multiplicity": 1,
        "group": "arginine",
    },
    {
        "id": "d-arg-cation",
        "name": "D-Arg (+1)",
        "label_zh": "D-Arg (生理 pH 质子化, +1)",
        "label_en": "D-Arg (physiological pH, +1)",
        "smiles": "NC(=[NH2+])NCCC[C@@H]([NH3+])C(=O)[O-]",
        "charge": 1,
        "multiplicity": 1,
        "group": "arginine",
    },
    {
        "id": "l-trp",
        "name": "L-Trp",
        "label_zh": "L-Trp (色氨酸)",
        "label_en": "L-Trp (tryptophan)",
        "smiles": "N[C@@H](Cc1c[nH]c2ccccc12)C(=O)O",
        "charge": 0,
        "multiplicity": 1,
        "group": "amino_acid",
    },
    {
        "id": "d-trp",
        "name": "D-Trp",
        "label_zh": "D-Trp (色氨酸)",
        "label_en": "D-Trp (tryptophan)",
        "smiles": "N[C@H](Cc1c[nH]c2ccccc12)C(=O)O",
        "charge": 0,
        "multiplicity": 1,
        "group": "amino_acid",
    },
    {
        "id": "l-phe",
        "name": "L-Phe",
        "label_zh": "L-Phe (苯丙氨酸)",
        "label_en": "L-Phe (phenylalanine)",
        "smiles": "N[C@@H](Cc1ccccc1)C(=O)O",
        "charge": 0,
        "multiplicity": 1,
        "group": "amino_acid",
    },
    {
        "id": "d-phe",
        "name": "D-Phe",
        "label_zh": "D-Phe (苯丙氨酸)",
        "label_en": "D-Phe (phenylalanine)",
        "smiles": "N[C@H](Cc1ccccc1)C(=O)O",
        "charge": 0,
        "multiplicity": 1,
        "group": "amino_acid",
    },
]

_POLAR_ELEMENTS = {"N", "O", "S", "F", "P"}


# ---------------------------------------------------------------------------
# XYZ / Molecule conversions
# ---------------------------------------------------------------------------
def atoms_to_xyz(elements: list[str], coords: np.ndarray, comment: str = "") -> str:
    lines = [str(len(elements)), comment or "host-guest complex"]
    for el, (x, y, z) in zip(elements, coords):
        lines.append(f"{el:<2s} {x:14.6f} {y:14.6f} {z:14.6f}")
    return "\n".join(lines) + "\n"


def parse_xyz_text(text: str) -> tuple[list[str], np.ndarray, str]:
    """Parse standard XYZ text into ``(elements, coords_Nx3, comment)``."""
    lines = [ln.rstrip() for ln in (text or "").splitlines()]
    # Skip leading empty lines
    idx = 0
    while idx < len(lines) and not lines[idx].strip():
        idx += 1
    if idx >= len(lines):
        raise ValueError("XYZ 内容为空")
    try:
        n = int(lines[idx].strip().split()[0])
    except ValueError as e:
        raise ValueError(f"XYZ 第一行原子数无效: {lines[idx]!r}") from e
    comment = lines[idx + 1].strip() if idx + 1 < len(lines) else ""
    elements: list[str] = []
    coords: list[list[float]] = []
    for ln in lines[idx + 2:idx + 2 + n]:
        toks = ln.split()
        if len(toks) < 4:
            continue
        el = toks[0]
        x, y, z = float(toks[1]), float(toks[2]), float(toks[3])
        elements.append(el)
        coords.append([x, y, z])
    if not elements:
        raise ValueError("XYZ 未解析到原子坐标")
    return elements, np.asarray(coords, dtype=float), comment


def xyz_to_molecule(
    xyz_text: str,
    name: str,
    charge: int = 0,
    multiplicity: int = 1,
    source: str = "host_guest",
    title: str = "",
) -> Molecule:
    elements, coords, comment = parse_xyz_text(xyz_text)
    atoms = [
        Atom(element=el, x=float(p[0]), y=float(p[1]), z=float(p[2]))
        for el, p in zip(elements, coords)
    ]
    return Molecule(
        id="mol-" + uuid.uuid4().hex[:10],
        name=name,
        source=source,
        charge=charge,
        multiplicity=multiplicity,
        atoms=atoms,
        bonds=[],
        smiles="",
        molblock="",
        xyz=atoms_to_xyz(elements, coords, comment or f"{charge} {multiplicity}"),
        title=title or name,
    )


# ---------------------------------------------------------------------------
# Linear algebra / 3D geometry helpers
# ---------------------------------------------------------------------------
def _mol_arrays(mol: Molecule) -> tuple[list[str], np.ndarray]:
    if not mol.atoms:
        raise ValueError(f"分子「{mol.name}」不含 3D 原子坐标")
    els = [a.element for a in mol.atoms]
    coords = np.array([[a.x, a.y, a.z] for a in mol.atoms], dtype=float)
    return els, coords


def principal_frame(coords: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return ``(centroid, axes)`` where rows of ``axes`` are unit principal axes
    ordered by decreasing variance (``axes[0]`` longest, ``axes[2]`` normal)."""
    center = coords.mean(axis=0)
    shifted = coords - center
    if len(coords) < 3:
        return center, np.eye(3)
    _, _, vt = np.linalg.svd(shifted, full_matrices=False)
    axes = vt.copy()
    if np.linalg.det(axes) < 0:
        axes[2] *= -1.0
    return center, axes


def detect_cavity(host_coords: np.ndarray) -> dict[str, Any]:
    """Heuristic check for an internal cavity (macrocycle, cage, pillararene, etc.)."""
    center, axes = principal_frame(host_coords)
    dists = np.linalg.norm(host_coords - center, axis=1)
    r_min = float(dists.min()) if len(dists) else 0.0
    r_max = float(dists.max()) if len(dists) else 0.0
    proj = (host_coords - center) @ axes.T
    spans = (proj.max(axis=0) - proj.min(axis=0)).tolist()
    return {
        "has_cavity": r_min >= 2.0,
        "center_clearance": round(r_min, 3),
        "radius_max": round(r_max, 3),
        "spans": [round(float(s), 3) for s in spans],
    }


def _random_rotation(rng: np.random.Generator) -> np.ndarray:
    """Uniform random rotation matrix in SO(3) (Shoemake quaternion method)."""
    u1, u2, u3 = rng.random(3)
    q = np.array([
        math.sqrt(1.0 - u1) * math.sin(2.0 * math.pi * u2),
        math.sqrt(1.0 - u1) * math.cos(2.0 * math.pi * u2),
        math.sqrt(u1) * math.sin(2.0 * math.pi * u3),
        math.sqrt(u1) * math.cos(2.0 * math.pi * u3),
    ])
    x, y, z, w = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ], dtype=float)


def _rotation_around_axis(axis: np.ndarray, angle_rad: float) -> np.ndarray:
    """Rodrigues rotation matrix around a unit axis."""
    u = axis / (np.linalg.norm(axis) + 1e-12)
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    ux, uy, uz = u
    K = np.array([[0, -uz, uy], [uz, 0, -ux], [-uy, ux, 0]], dtype=float)
    return c * np.eye(3) + s * K + (1.0 - c) * np.outer(u, u)


def _align_vector(v_from: np.ndarray, v_to: np.ndarray) -> np.ndarray:
    """Rotation matrix mapping unit vector ``v_from`` onto ``v_to``."""
    a = v_from / (np.linalg.norm(v_from) + 1e-12)
    b = v_to / (np.linalg.norm(v_to) + 1e-12)
    dot = float(np.clip(np.dot(a, b), -1.0, 1.0))
    if dot > 0.999999:
        return np.eye(3)
    if dot < -0.999999:
        # Pick any axis orthogonal to a
        ortho = np.array([1.0, 0.0, 0.0]) if abs(a[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        axis = np.cross(a, ortho)
        return _rotation_around_axis(axis, math.pi)
    axis = np.cross(a, b)
    angle = math.acos(dot)
    return _rotation_around_axis(axis, angle)


def _fibonacci_sphere(n: int) -> list[np.ndarray]:
    if n <= 0:
        return []
    if n == 1:
        return [np.array([0.0, 0.0, 1.0])]
    golden = math.pi * (3.0 - math.sqrt(5.0))
    pts: list[np.ndarray] = []
    for i in range(n):
        y = 1.0 - (i / float(n - 1)) * 2.0
        r = math.sqrt(max(0.0, 1.0 - y * y))
        theta = golden * i
        pts.append(np.array([math.cos(theta) * r, y, math.sin(theta) * r], dtype=float))
    return pts


def min_inter_distance(host_coords: np.ndarray, guest_coords: np.ndarray) -> float:
    diff = host_coords[:, None, :] - guest_coords[None, :, :]
    d2 = np.einsum("ijk,ijk->ij", diff, diff)
    return float(math.sqrt(float(d2.min())))


def _slide_to_contact(
    host_coords: np.ndarray,
    guest_centered: np.ndarray,
    host_center: np.ndarray,
    direction: np.ndarray,
    min_clearance: float,
    start_dist: float = 0.0,
    max_dist: float = 22.0,
) -> tuple[np.ndarray, float]:
    """Translate ``guest_centered`` from ``host_center + start_dist * dir`` outward
    until minimum host-guest distance is at least ``min_clearance``."""
    u = direction / (np.linalg.norm(direction) + 1e-12)
    step = 0.45
    t = start_dist
    best_pos = host_center + t * u
    placed = guest_centered + best_pos
    d = min_inter_distance(host_coords, placed)
    if d >= min_clearance:
        # If starting far out, gently pull inward toward contact shell.
        lo, hi = 0.0, t
        if t > 0.5:
            for _ in range(10):
                mid = 0.5 * (lo + hi)
                cand = guest_centered + (host_center + mid * u)
                if min_inter_distance(host_coords, cand) >= min_clearance:
                    hi = mid
                else:
                    lo = mid
            placed = guest_centered + (host_center + hi * u)
            d = min_inter_distance(host_coords, placed)
        return placed, d

    prev_t = t
    while t < max_dist:
        prev_t = t
        t += step
        placed = guest_centered + (host_center + t * u)
        d = min_inter_distance(host_coords, placed)
        if d >= min_clearance:
            # Refine contact bracket [prev_t, t]
            lo, hi = prev_t, t
            for _ in range(8):
                mid = 0.5 * (lo + hi)
                cand = guest_centered + (host_center + mid * u)
                if min_inter_distance(host_coords, cand) >= min_clearance:
                    hi = mid
                else:
                    lo = mid
            placed = guest_centered + (host_center + hi * u)
            d = min_inter_distance(host_coords, placed)
            return placed, d
    return placed, d


# ---------------------------------------------------------------------------
# Guest conformer sampling (RDKit ETKDGv3)
# ---------------------------------------------------------------------------
def sample_guest_conformers(
    guest: Molecule,
    max_confs: int = 3,
    seed: int = 42,
) -> list[np.ndarray]:
    """Return a list of centered 3D coordinate arrays for the guest.

    Always puts the guest's existing 3D coordinates first, then adds up to
    ``max_confs - 1`` additional low-energy RDKit conformers if possible.
    """
    _, base_coords = _mol_arrays(guest)
    base_centered = base_coords - base_coords.mean(axis=0)
    confs: list[np.ndarray] = [base_centered]
    if max_confs <= 1:
        return confs

    try:
        from rdkit import Chem
        from rdkit.Chem import AllChem

        m = None
        if guest.molblock:
            m = Chem.MolFromMolBlock(guest.molblock, removeHs=False, sanitize=True)
        if m is None or m.GetNumAtoms() != len(guest.atoms):
            return confs

        params = AllChem.ETKDGv3()
        params.randomSeed = int(seed)
        params.pruneRmsThresh = 0.75
        params.numThreads = 0
        n_try = max(max_confs * 4, 8)
        cids = list(AllChem.EmbedMultipleConfs(m, numConfs=n_try, params=params))
        if not cids:
            return confs

        scored: list[tuple[float, np.ndarray]] = []
        has_mmff = AllChem.MMFFHasAllMoleculeParams(m)
        for cid in cids:
            e = 0.0
            try:
                if has_mmff:
                    props = AllChem.MMFFGetMoleculeProperties(m)
                    ff = AllChem.MMFFGetMoleculeForceField(m, props, confId=cid)
                    if ff is not None:
                        ff.Minimize(maxIts=250)
                        e = float(ff.CalcEnergy())
                else:
                    ff = AllChem.UFFGetMoleculeForceField(m, confId=cid)
                    if ff is not None:
                        ff.Minimize(maxIts=250)
                        e = float(ff.CalcEnergy())
            except Exception:
                pass
            c = m.GetConformer(cid)
            arr = np.array(
                [[c.GetAtomPosition(i).x, c.GetAtomPosition(i).y, c.GetAtomPosition(i).z]
                 for i in range(m.GetNumAtoms())],
                dtype=float,
            )
            arr -= arr.mean(axis=0)
            scored.append((e, arr))

        scored.sort(key=lambda x: x[0])
        for _, arr in scored:
            if len(confs) >= max_confs:
                break
            # Keep conformers that differ meaningfully from existing ones
            if all(float(np.sqrt(np.mean(np.sum((arr - prev) ** 2, axis=1)))) > 0.6 for prev in confs):
                confs.append(arr)
    except Exception:
        pass
    return confs


# ---------------------------------------------------------------------------
# Main multi-guess generator
# ---------------------------------------------------------------------------
def generate_complex_poses(
    host: Molecule,
    guest: Molecule,
    n_poses: int = 12,
    mode: str = "auto",
    min_clearance: float = 2.0,
    guest_confs: int = 3,
    seed: int = 42,
    charge: int | None = None,
    multiplicity: int | None = None,
    gjf_functional: str = "B3LYP",
    gjf_basis: str = "Def2SVP",
    gjf_solvent: str = "",
    gjf_counterpoise: bool = False,
) -> dict[str, Any]:
    """Generate ``n_poses`` distinct host-guest complex guesses + input files."""
    n_poses = max(1, min(int(n_poses), 48))
    min_clearance = max(1.2, min(float(min_clearance), 4.5))
    rng = np.random.default_rng(int(seed))

    host_els, host_coords = _mol_arrays(host)
    guest_els, _ = _mol_arrays(guest)
    total_charge = charge if charge is not None else (host.charge + guest.charge)
    total_mult = (
        multiplicity
        if multiplicity is not None
        else max(1, (host.multiplicity - 1) + (guest.multiplicity - 1) + 1)
    )

    host_center, host_axes = principal_frame(host_coords)
    cavity = detect_cavity(host_coords)
    confs = sample_guest_conformers(guest, max_confs=max(1, min(int(guest_confs), 6)), seed=seed)

    # Precompute polar indices for polar-guided placement
    host_polar = [i for i, el in enumerate(host_els) if el in _POLAR_ELEMENTS]
    guest_polar = [i for i, el in enumerate(guest_els) if el in _POLAR_ELEMENTS]

    candidates: list[tuple[str, int, np.ndarray, float]] = []

    def _add_candidate(strategy: str, conf_idx: int, placed_guest: np.ndarray, dmin: float) -> None:
        if dmin < max(1.15, min_clearance - 0.5):
            return
        g_center = placed_guest.mean(axis=0)
        # Skip near-identical guesses (same guest centroid & orientation)
        for _, _, prev_g, _ in candidates:
            if float(np.linalg.norm(g_center - prev_g.mean(axis=0))) < 0.45:
                rmsd = float(np.sqrt(np.mean(np.sum((placed_guest - prev_g) ** 2, axis=1))))
                if rmsd < 0.75:
                    return
        candidates.append((strategy, conf_idx, placed_guest, dmin))

    normal = host_axes[2]
    axis1 = host_axes[0]
    axis2 = host_axes[1]

    # 1) Cavity / axial inclusion poses (head-in, tail-in, tilted, azimuthal)
    want_cavity = mode == "cavity" or (mode == "auto" and (cavity["has_cavity"] or len(host_els) >= 18))
    if want_cavity:
        cavity_quota = n_poses if mode == "cavity" else max(2, round(n_poses * 0.35))
        per_flip = max(1, (cavity_quota + 1) // 2)
        az_angles = [0.0, math.pi / 2, math.pi, 3 * math.pi / 2]
        shifts = [0.0, 1.2, -1.2, 2.2, -2.2]
        idx_c = 0
        for flip_label, flip_sign in (("cavity_head_in", 1.0), ("cavity_tail_in", -1.0)):
            flip_added = 0
            for shift in shifts:
                for az in az_angles:
                    if len(candidates) >= cavity_quota or flip_added >= per_flip:
                        break
                    cidx = idx_c % len(confs)
                    idx_c += 1
                    g0 = confs[cidx]
                    _, g_axes = principal_frame(g0)
                    R_align = _align_vector(g_axes[0], flip_sign * normal)
                    R_az = _rotation_around_axis(normal, az)
                    g_rot = (g0 @ R_align.T) @ R_az.T
                    # Gentle tilt on alternating poses to break symmetry
                    if idx_c % 2 == 0:
                        R_tilt = _rotation_around_axis(axis1, 0.35)
                        g_rot = g_rot @ R_tilt.T
                    slide_dir = normal if shift >= 0 else -normal
                    placed, dmin = _slide_to_contact(
                        host_coords, g_rot, host_center, slide_dir,
                        min_clearance=min_clearance if not cavity["has_cavity"] else max(1.6, min_clearance - 0.3),
                        start_dist=abs(shift),
                    )
                    before = len(candidates)
                    _add_candidate(f"{flip_label}", cidx, placed, dmin)
                    if len(candidates) > before:
                        flip_added += 1
                if len(candidates) >= cavity_quota or flip_added >= per_flip:
                    break

    # 2) Polar / H-bond contact poses
    if mode in ("auto", "surface") and host_polar and guest_polar and len(candidates) < n_poses:
        polar_quota = len(candidates) + max(1, round(n_poses * 0.25))
        hp_order = list(host_polar)
        rng.shuffle(hp_order)
        gp_order = list(guest_polar)
        rng.shuffle(gp_order)
        for k in range(min(len(hp_order) * 2, n_poses)):
            if len(candidates) >= polar_quota or len(candidates) >= n_poses:
                break
            cidx = k % len(confs)
            g0 = confs[cidx]
            hi = hp_order[k % len(hp_order)]
            gi = gp_order[k % len(gp_order)]
            h_vec = host_coords[hi] - host_center
            if np.linalg.norm(h_vec) < 0.3:
                h_vec = normal if (k % 2 == 0) else -normal
            h_dir = h_vec / np.linalg.norm(h_vec)
            g_vec = g0[gi]
            if np.linalg.norm(g_vec) < 0.3:
                R = _random_rotation(rng)
            else:
                R_face = _align_vector(g_vec, -h_dir)
                R_spin = _rotation_around_axis(h_dir, float(rng.uniform(0, 2 * math.pi)))
                R = R_spin @ R_face
            g_rot = g0 @ R.T
            placed, dmin = _slide_to_contact(
                host_coords, g_rot, host_coords[hi], h_dir,
                min_clearance=max(min_clearance, 2.0), start_dist=2.2,
            )
            _add_candidate("polar_hbond", cidx, placed, dmin)

    # 3) Face / portal capping poses (top +e3, bottom -e3, equatorial)
    if mode in ("auto", "surface") and len(candidates) < n_poses:
        face_dirs = [
            ("face_top", normal),
            ("face_bottom", -normal),
            ("side_axis1_pos", axis1),
            ("side_axis1_neg", -axis1),
            ("side_axis2_pos", axis2),
            ("side_axis2_neg", -axis2),
        ]
        for fi, (fname, fdir) in enumerate(face_dirs):
            if len(candidates) >= n_poses:
                break
            cidx = fi % len(confs)
            g0 = confs[cidx]
            _, g_axes = principal_frame(g0)
            # Lay guest flat on face (parallel to host plane)
            R_flat = _align_vector(g_axes[2], fdir)
            R_spin = _rotation_around_axis(fdir, fi * math.pi / 3.0)
            g_rot = (g0 @ R_flat.T) @ R_spin.T
            placed, dmin = _slide_to_contact(
                host_coords, g_rot, host_center, fdir,
                min_clearance=min_clearance, start_dist=1.8,
            )
            _add_candidate(fname, cidx, placed, dmin)

    # 4) Fibonacci sphere + uniform SO(3) random poses to fill remaining quota
    rem = max(n_poses - len(candidates), 0)
    if rem > 0:
        dirs = _fibonacci_sphere(rem * 2 + 4)
        rng.shuffle(dirs)
        attempt = 0
        while len(candidates) < n_poses and attempt < n_poses * 8:
            dvec = dirs[attempt % len(dirs)]
            cidx = attempt % len(confs)
            attempt += 1
            g0 = confs[cidx]
            R = _random_rotation(rng)
            g_rot = g0 @ R.T
            strat = "random_so3" if mode == "random" else "surface_fib"
            placed, dmin = _slide_to_contact(
                host_coords, g_rot, host_center, dvec,
                min_clearance=min_clearance, start_dist=1.0,
            )
            _add_candidate(strat, cidx, placed, dmin)

    # Build final pose payloads (XYZ + Gaussian gjf)
    combined_els = host_els + guest_els
    n_host = len(host_els)
    n_guest = len(guest_els)
    scrf = f"scrf=(pcm,solvent={gjf_solvent})" if gjf_solvent else ""
    extra_kw = "counterpoise=2" if gjf_counterpoise else ""

    poses: list[dict[str, Any]] = []
    for idx, (strategy, conf_idx, placed_guest, dmin) in enumerate(candidates[:n_poses], 1):
        pose_id = f"pose_{idx:02d}"
        coords = np.vstack([host_coords, placed_guest])
        center_dist = float(np.linalg.norm(placed_guest.mean(axis=0) - host_center))
        comment = (
            f"{host.name}+{guest.name} | {pose_id} ({strategy}) "
            f"| chrg={total_charge} mult={total_mult} "
            f"| host=1-{n_host} guest={n_host + 1}-{n_host + n_guest}"
        )
        xyz_text = atoms_to_xyz(combined_els, coords, comment)
        gjf_text = build_complex_gjf(
            host_els=host_els,
            host_coords=host_coords,
            guest_els=guest_els,
            guest_coords=placed_guest,
            title=f"{host.name}+{guest.name} {pose_id} ({strategy})",
            charge=total_charge,
            multiplicity=total_mult,
            host_charge=host.charge,
            host_mult=host.multiplicity,
            guest_charge=guest.charge,
            guest_mult=guest.multiplicity,
            functional=gjf_functional,
            basis=gjf_basis,
            scrf=scrf,
            extra=extra_kw,
            counterpoise=gjf_counterpoise,
        )
        poses.append({
            "pose_id": pose_id,
            "index": idx,
            "strategy": strategy,
            "guest_conf_idx": conf_idx,
            "min_inter_dist": round(dmin, 3),
            "center_dist": round(center_dist, 3),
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
            "xyz_initial": xyz_text,
            "xyz_opt": "",
            "gjf": gjf_text,
            "out_tail": "",
            "error": "",
        })

    host_xyz = atoms_to_xyz(host_els, host_coords, f"{host.name} | chrg={host.charge} mult={host.multiplicity}")
    guest_xyz = atoms_to_xyz(guest_els, confs[0] + guest_center_offset(guest), f"{guest.name} | chrg={guest.charge} mult={guest.multiplicity}")

    return {
        "host_name": host.name,
        "guest_name": guest.name,
        "n_host_atoms": n_host,
        "n_guest_atoms": n_guest,
        "host_charge": host.charge,
        "host_mult": host.multiplicity,
        "guest_charge": guest.charge,
        "guest_mult": guest.multiplicity,
        "charge": total_charge,
        "multiplicity": total_mult,
        "cavity": cavity,
        "n_guest_confs": len(confs),
        "host_xyz": host_xyz,
        "guest_xyz": guest_xyz,
        "poses": poses,
    }


def guest_center_offset(guest: Molecule) -> np.ndarray:
    _, c = _mol_arrays(guest)
    return c.mean(axis=0)


def build_complex_gjf(
    host_els: list[str],
    host_coords: np.ndarray,
    guest_els: list[str],
    guest_coords: np.ndarray,
    title: str,
    charge: int,
    multiplicity: int,
    host_charge: int = 0,
    host_mult: int = 1,
    guest_charge: int = 0,
    guest_mult: int = 1,
    functional: str = "B3LYP",
    basis: str = "Def2SVP",
    scrf: str = "",
    extra: str = "",
    counterpoise: bool = False,
) -> str:
    """Build a Gaussian .gjf for a host-guest complex (supporting optional BSSE counterpoise=2)."""
    if not counterpoise:
        atoms = [
            Atom(element=el, x=float(p[0]), y=float(p[1]), z=float(p[2]))
            for el, p in list(zip(host_els, host_coords)) + list(zip(guest_els, guest_coords))
        ]
        mol = Molecule(id="tmp", name=title, charge=charge, multiplicity=multiplicity, atoms=atoms)
        spec = MethodSpec(
            functional=functional,
            basis=basis,
            route="opt",
            dispersion="em=gd3bj",
            scrf=scrf,
            extra=extra,
            charge=charge,
            multiplicity=multiplicity,
            title=title,
        )
        return generate_gjf(mol, spec)

    from .basis_sets import normalize_basis

    nbasis = normalize_basis(basis)
    route_parts = ["opt", f"{functional} {nbasis}", "em=gd3bj", "counterpoise=2"]
    if scrf:
        route_parts.append(scrf)
    lines = [
        "%chk=job.chk",
        "%mem=8GB",
        "%nprocshared=4",
        "# " + " ".join(route_parts),
        "",
        title,
        "",
        f"{charge} {multiplicity} {host_charge} {host_mult} {guest_charge} {guest_mult}",
    ]
    for el, p in zip(host_els, host_coords):
        lines.append(f"{el}(Fragment=1)   {p[0]:>14.6f} {p[1]:>14.6f} {p[2]:>14.6f}")
    for el, p in zip(guest_els, guest_coords):
        lines.append(f"{el}(Fragment=2)   {p[0]:>14.6f} {p[1]:>14.6f} {p[2]:>14.6f}")
    return "\n".join(lines) + "\n\n"


def make_xtb_scripts(
    run_id: str,
    charge: int,
    multiplicity: int,
    host_charge: int,
    host_mult: int,
    guest_charge: int,
    guest_mult: int,
    method: str = "gfn2",
    opt_level: str = "normal",
    solvent: str = "",
    threads: int = 4,
    calc_binding: bool = True,
) -> tuple[str, str]:
    """Generate portable bash and PowerShell batch scripts to run xTB on all poses."""
    gfn_flag = "--gfnff" if method == "gfnff" else f"--gfn {method.replace('gfn', '')}"
    solv_flag = f"--alpb {solvent}" if solvent else ""
    uhf = max(0, multiplicity - 1)
    h_uhf = max(0, host_mult - 1)
    g_uhf = max(0, guest_mult - 1)

    sh_lines = [
        "#!/usr/bin/env bash",
        f"# Batch xTB host-guest screening script for {run_id}",
        "set -euo pipefail",
        'cd "$(dirname "$0")"',
        f"THREADS={int(threads)}",
        f'COMMON_FLAGS="--opt {opt_level} {gfn_flag} {solv_flag} -P $THREADS"',
        "",
    ]
    if calc_binding:
        sh_lines += [
            'echo "[host] optimizing isolated host..."',
            f"(mkdir -p isolated/host && cp host.xyz isolated/host/input.xyz && cd isolated/host && xtb input.xyz $COMMON_FLAGS --chrg {host_charge} --uhf {h_uhf} > xtb.out 2>&1 || true)",
            'echo "[guest] optimizing isolated guest..."',
            f"(mkdir -p isolated/guest && cp guest.xyz isolated/guest/input.xyz && cd isolated/guest && xtb input.xyz $COMMON_FLAGS --chrg {guest_charge} --uhf {g_uhf} > xtb.out 2>&1 || true)",
            "",
        ]
    sh_lines += [
        "for d in poses/pose_*; do",
        '  [ -d "$d" ] || continue',
        '  echo "[$d] running xtb..."',
        f'  (cd "$d" && xtb input.xyz $COMMON_FLAGS --chrg {charge} --uhf {uhf} > xtb.out 2>&1 || true)',
        "done",
        'echo "Done! Upload poses/*/xtbopt.xyz and xtb.out back to ai-auto-gauss-DFT to rank & extract optimal conformer."',
        "",
    ]

    ps_lines = [
        f"# Batch xTB host-guest screening script for {run_id}",
        '$ErrorActionPreference = "Continue"',
        '$Root = Split-Path -Parent $MyInvocation.MyCommand.Path',
        f'$ArgsCommon = @("--opt", "{opt_level}", "{gfn_flag.split()[0]}"'
        + (f', "{gfn_flag.split()[1]}"' if " " in gfn_flag else "")
        + (f', "--alpb", "{solvent}"' if solvent else "")
        + f', "-P", "{int(threads)}")',
        "",
        'Get-ChildItem (Join-Path $Root "poses") -Directory | Sort-Object Name | ForEach-Object {',
        '  Write-Host "[$($_.Name)] running xtb..."',
        '  Push-Location $_.FullName',
        f'  & xtb input.xyz @ArgsCommon --chrg {charge} --uhf {uhf} *> xtb.out',
        '  Pop-Location',
        '}',
        'Write-Host "Done!"',
        "",
    ]
    return "\n".join(sh_lines), "\n".join(ps_lines)
