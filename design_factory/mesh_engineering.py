"""DF-MESH-01: bounded deterministic mesh/assembly analysis using upstream Trimesh/FCL.
All distances use caller-specified units; no implicit unit conversion.
Fail-closed classifications: a Boolean FCL collision is not proof of penetration.
"""
import argparse
import hashlib
import importlib.metadata
import json
import math
import pathlib
import re
import io
import sys

import numpy as np
import trimesh

SCHEMA = "df-mesh-01-v1"


def _rigid(matrix):
    m = np.asarray(matrix, dtype=float)
    if m.shape != (4, 4) or not np.isfinite(m).all():
        raise ValueError("transform must be finite 4x4")
    if not np.allclose(m[3], [0, 0, 0, 1], atol=1e-10, rtol=0):
        raise ValueError("invalid homogeneous transform")
    r = m[:3, :3]
    if not np.allclose(r.T @ r, np.eye(3), atol=1e-8, rtol=0) or not np.isclose(np.linalg.det(r), 1, atol=1e-8, rtol=0):
        raise ValueError("transform must be rigid and right-handed")
    return m


def _mesh(item, root, transform=None):
    relative = pathlib.Path(item["file"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("mesh path must be relative and confined")
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("invalid or missing mesh path")
    if path.suffix.lower() not in (".stl", ".ply", ".obj", ".off"):
        raise ValueError("unsupported mesh format")
    if path.stat().st_size > 100_000_000:
        raise ValueError("mesh file too large")
    raw = path.read_bytes()
    if len(raw) > 100_000_000:
        raise ValueError("mesh file too large")
    obj = trimesh.load(io.BytesIO(raw), file_type=path.suffix.lower()[1:], force="mesh", process=False, resolver=None, skip_materials=True)
    if not isinstance(obj, trimesh.Trimesh) or not len(obj.faces):
        raise ValueError("non-triangular or empty mesh")
    if not np.isfinite(obj.vertices).all() or np.any(obj.faces < 0) or np.any(obj.faces >= len(obj.vertices)):
        raise ValueError("non-finite or malformed mesh")
    tf = _rigid(transform if transform is not None else item.get("transform", np.eye(4).tolist()))
    mesh = obj.copy()
    source_vertex_count = len(mesh.vertices)
    # STL commonly duplicates each triangle's vertices. Exact-coordinate welding
    # is tracked as a topology normalization, not silent geometry repair.
    mesh.merge_vertices(digits_vertex=12)
    welded_vertices = source_vertex_count - len(mesh.vertices)
    mesh.apply_transform(tf)
    areas = mesh.area_faces
    if not np.isfinite(areas).all() or not math.isfinite(float(mesh.volume)):
        raise ValueError("nonfinite geometry measurements")
    integrity = {
        "vertices": int(len(mesh.vertices)),
        "source_vertices_before_weld": int(source_vertex_count),
        "duplicate_vertices_welded": int(welded_vertices),
        "faces": int(len(mesh.faces)),
        "watertight": bool(mesh.is_watertight),
        "winding_consistent": bool(mesh.is_winding_consistent),
        "connected_bodies": int(mesh.body_count),
        "signed_volume": float(mesh.volume),
        "degenerate_faces": int(np.count_nonzero(areas <= 1e-15)),
        "bounds": mesh.bounds.tolist(),
        "aabb_extents": mesh.extents.tolist(),
    }
    return mesh, integrity, hashlib.sha256(raw).hexdigest()


def _potential_containment(a, b, tolerance):
    """Conservative broad-phase guard: nested AABBs are not proof of separation."""
    x, y = a.bounds, b.bounds
    return bool(
        (np.all(x[0] <= y[0] + tolerance) and np.all(x[1] >= y[1] - tolerance))
        or (np.all(y[0] <= x[0] + tolerance) and np.all(y[1] >= x[1] - tolerance))
    )


def _collision(a, b, tolerance):
    try:
        import fcl  # noqa: F401
    except ImportError as exc:
        raise RuntimeError("python-fcl unavailable; collision/clearance unqualified") from exc
    manager = trimesh.collision.CollisionManager()
    manager.add_object("a", a)
    colliding, contacts = manager.in_collision_single(b, return_data=True)
    try:
        distance = float(manager.min_distance_single(b))
        if not math.isfinite(distance):
            raise ValueError("non-finite FCL separation")
    except Exception as exc:
        raise RuntimeError("FCL distance failed") from exc
    # FCL reports distance zero for contact/overlap; do not fabricate penetration depth.
    points = sorted(
        [list(map(float, c.point)) for c in contacts if hasattr(c, "point")],
        key=lambda p: tuple(p),
    )[:20]
    if colliding:
        classification = "CONTACT_OR_PENETRATION_UNRESOLVED"
    elif _potential_containment(a, b, tolerance):
        classification = "INDETERMINATE_POSSIBLE_CONTAINMENT"
    elif distance <= tolerance:
        classification = "NEAR_CONTACT_INDETERMINATE"
    else:
        classification = "SEPARATED"
    return {
        "classification": classification,
        "fcl_collision": bool(colliding),
        "minimum_distance": max(0.0, distance),
        "contact_points_sample": points,
        "contact_points_truncated": len(contacts) > len(points),
        "penetration_depth_qualified": False,
    }


def evaluate(spec, root=pathlib.Path(".")):
    if not isinstance(spec, dict):
        raise ValueError("object required")
    unit = spec.get("unit")
    if unit not in ("mm","cm","m","in"):
        raise ValueError("explicit unit required")
    tol = float(spec.get("tolerance", -1))
    if not math.isfinite(tol) or tol <= 0:
        raise ValueError("positive finite tolerance required")
    required = float(spec.get("minimum_clearance", tol))
    if not math.isfinite(required) or required <= 0:
        raise ValueError("positive finite minimum_clearance required")
    items = spec.get("parts", [])
    if not isinstance(items, list) or not all(isinstance(i, dict) and isinstance(i.get("id"), str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", i["id"]) and isinstance(i.get("file"), str) and (i.get("parent") is None or isinstance(i.get("parent"), str)) for i in items):
        raise ValueError("invalid part records")
    if not 1 <= len(items) <= 64:
        raise ValueError("1..64 parts required")
    if len({i["id"] for i in items}) != len(items):
        raise ValueError("part ids must be unique")
    by_id = {item["id"]: item for item in items}
    transform_cache = {}

    def world_transform(name, active=()):
        if name in active:
            raise ValueError("cyclic assembly parent relationship")
        if name not in by_id:
            raise ValueError("unknown assembly parent")
        if name in transform_cache:
            return transform_cache[name]
        item = by_id[name]
        local = _rigid(item.get("transform", np.eye(4).tolist()))
        parent = item.get("parent")
        result = world_transform(parent, active + (name,)) @ local if parent else local
        transform_cache[name] = result
        return result

    meshes = {}
    parts = {}
    for item in items:
        name = item["id"]
        mesh, info, digest = _mesh(item, root, world_transform(name))
        meshes[name] = mesh
        parts[name] = dict(info, source_sha256=digest)
    pairs = {}
    names = sorted(meshes)
    for ai, a in enumerate(names):
        for b in names[ai + 1:]:
            # AABBs that are separated still need the exact distance query.
            if parts[a]["degenerate_faces"] or parts[b]["degenerate_faces"]:
                pairs[a + "|" + b] = {"classification": "INDETERMINATE_DEGENERATE_GEOMETRY"}
            elif not parts[a]["watertight"] or not parts[b]["watertight"]:
                pairs[a + "|" + b] = {"classification": "INDETERMINATE_OPEN_GEOMETRY"}
            elif any(not parts[n]["winding_consistent"] or parts[n]["signed_volume"] <= 0 or parts[n]["connected_bodies"] != 1 for n in (a,b)):
                pairs[a + "|" + b] = {"classification": "INDETERMINATE_ORIENTATION_OR_COMPONENTS"}
            else:
                pairs[a + "|" + b] = _collision(meshes[a], meshes[b], tol)
            row = pairs[a + "|" + b]
            row["minimum_clearance_required"] = required
            if row["classification"] == "SEPARATED":
                d = row["minimum_distance"]
                row["clearance"] = "ACCEPTED" if d >= required + tol else ("INSUFFICIENT" if d < required - tol else "INDETERMINATE_THRESHOLD")
            else:
                row["clearance"] = "UNRESOLVED_OR_INTERFERENCE"
    return {
        "schema": SCHEMA,
        "unit": unit,
        "tolerance": tol,
        "minimum_clearance": required,
        "relationships": {name: by_id[name].get("parent") for name in names},
        "clearance_status": "ACCEPTED" if pairs and all(row["clearance"] == "ACCEPTED" for row in pairs.values()) else "NOT_ACCEPTED",
        "versions": {"trimesh": trimesh.__version__, "numpy": np.__version__,
                     "python_fcl": importlib.metadata.version("python-fcl"),
                     "scipy": importlib.metadata.version("scipy")},
        "parts": parts,
        "pairs": pairs,
        "continuous_collision": "NOT_TESTED",
        "engineering_acceptance": "UNQUALIFIED",
    }


def main(input_path, output_path):
    """Explicit no-clobber CLI; zero means pairwise clearance accepted, not mechanical qualification."""
    try:
        import fcl
        import scipy
        for name, expected in {"trimesh":"5.2.6","numpy":"2.3.5","scipy":"1.16.3","python-fcl":"0.7.0.11","cython":"3.3.2"}.items():
            if importlib.metadata.version(name) != expected:
                raise RuntimeError("unsupported dependency version")
        spec_path = pathlib.Path(input_path).resolve()
        output = pathlib.Path(output_path)
        if output.exists() or output.is_symlink() or output.resolve() == spec_path or spec_path.stat().st_size > 65536:
            raise ValueError("invalid input or existing output")
        spec_raw = spec_path.read_bytes()
        if len(spec_raw) > 65536:
            raise ValueError("input size")
        report = evaluate(json.loads(spec_raw), spec_path.parent)
        report["input_sha256"] = hashlib.sha256(spec_raw).hexdigest()
        data = (json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
        with output.open("xb") as f:
            f.write(data)
        accepted = report["clearance_status"] == "ACCEPTED"
        print(json.dumps({"schema":SCHEMA,"status":"EVALUATED","clearance_status":report["clearance_status"],"pairs":len(report["pairs"])}))
        return 0 if accepted else 1
    except (OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        print(json.dumps({"schema":SCHEMA,"status":"INVALID_INPUT","error_type":type(exc).__name__}),file=sys.stderr)
        return 2
    except (RuntimeError, ImportError, importlib.metadata.PackageNotFoundError) as exc:
        print(json.dumps({"schema":SCHEMA,"status":"BLOCKED","error_type":type(exc).__name__}),file=sys.stderr)
        return 6
