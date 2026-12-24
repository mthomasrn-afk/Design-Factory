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
import sys

import numpy as np
import trimesh

SCHEMA = "df-mesh-01-v1"


def _rigid(matrix):
    m = np.asarray(matrix, dtype=float)
    if m.shape != (4, 4) or not np.isfinite(m).all():
        raise ValueError("transform must be finite 4x4")
    if not np.allclose(m[3], [0, 0, 0, 1], atol=1e-10):
        raise ValueError("invalid homogeneous transform")
    r = m[:3, :3]
    if not np.allclose(r.T @ r, np.eye(3), atol=1e-8) or not np.isclose(np.linalg.det(r), 1, atol=1e-8):
        raise ValueError("transform must be rigid and right-handed")
    return m


def _mesh(item, root, transform=None):
    path = (root / item["file"]).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("invalid or missing mesh path")
    if path.suffix.lower() not in (".stl", ".ply", ".obj", ".off", ".glb"):
        raise ValueError("unsupported mesh format")
    raw = path.read_bytes()
    if len(raw) > 100_000_000:
        raise ValueError("mesh file too large")
    obj = trimesh.load(path, force="mesh", process=False)
    if not isinstance(obj, trimesh.Trimesh) or not len(obj.faces):
        raise ValueError("non-triangular or empty mesh")
    if not np.isfinite(obj.vertices).all() or np.any(obj.faces < 0) or np.any(obj.faces >= len(obj.vertices)):
        raise ValueError("non-finite or malformed mesh")
    tf = _rigid(transform if transform is not None else item.get("transform", np.eye(4).tolist()))
    mesh = obj.copy()
    source_vertex_count = len(mesh.vertices)
    # STL commonly duplicates each triangle's vertices. Exact-coordinate welding
    # is tracked as a topology normalization, not silent geometry repair.
    mesh.merge_vertices()
    welded_vertices = source_vertex_count - len(mesh.vertices)
    mesh.apply_transform(tf)
    areas = mesh.area_faces
    integrity = {
        "vertices": int(len(mesh.vertices)),
        "source_vertices_before_weld": int(source_vertex_count),
        "duplicate_vertices_welded": int(welded_vertices),
        "faces": int(len(mesh.faces)),
        "watertight": bool(mesh.is_watertight),
        "winding_consistent": bool(mesh.is_winding_consistent),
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
        "minimum_distance": distance,
        "contact_points_sample": points,
        "contact_points_truncated": len(contacts) > len(points),
        "penetration_depth_qualified": False,
    }


def evaluate(spec, root=pathlib.Path(".")):
    unit = spec.get("unit")
    if not isinstance(unit, str) or not unit.strip():
        raise ValueError("explicit unit required")
    tol = float(spec.get("tolerance", -1))
    if not math.isfinite(tol) or tol <= 0:
        raise ValueError("positive finite tolerance required")
    items = spec.get("parts", [])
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
            else:
                pairs[a + "|" + b] = _collision(meshes[a], meshes[b], tol)
    return {
        "schema": SCHEMA,
        "unit": unit,
        "tolerance": tol,
        "versions": {"trimesh": trimesh.__version__, "numpy": np.__version__,
                     "python_fcl": importlib.metadata.version("python-fcl"),
                     "scipy": importlib.metadata.version("scipy")},
        "parts": parts,
        "pairs": pairs,
        "continuous_collision": "NOT_TESTED",
        "engineering_acceptance": "UNQUALIFIED",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("spec", type=pathlib.Path)
    p.add_argument("--output", type=pathlib.Path, required=True)
    args = p.parse_args()
    try:
        spec_path = args.spec.resolve()
        report = evaluate(json.loads(spec_path.read_text(encoding="utf-8")), spec_path.parent)
        args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps({"schema": SCHEMA, "status": "EVALUATED", "pairs": len(report["pairs"])}))
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        print(json.dumps({"schema": SCHEMA, "status": "BLOCKED", "error": str(exc)}), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
