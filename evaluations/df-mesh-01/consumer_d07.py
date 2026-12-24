"""DF-MESH-01 consumer-only replay of the frozen D07 LDraw candidate.

Use the existing D07 LDraw loader as upstream fixture intake, not collision authority.
FCL classifications here are *surface-interference candidates*, never certified
penetration or mechanical clearance. No geometry is exported or redistributed.
"""
import argparse
import hashlib
import json
import math
import pathlib
import sys
import time

import numpy as np
import trimesh

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools" / "lego_pipeline"))
from axis_validator import parse, expand  # noqa: E402
from mesh_clearance_d07 import Library, trans  # noqa: E402
from design_factory.mesh_engineering import _collision  # noqa: E402


def mesh_from_triangles(triangles, t, r):
    vertices = np.asarray(triangles, dtype=np.float64).reshape((-1, 3))
    matrix = np.asarray(r, dtype=np.float64)
    vertices = vertices @ matrix.T + np.asarray(t, dtype=np.float64)
    faces = np.arange(len(vertices), dtype=np.int64).reshape((-1, 3))
    obj = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    obj.merge_vertices()
    return obj


def replay(model, source_dir, nearby_ldu=105.0):
    entries = expand(parse(model))
    wheels = [(p, m) for n, p, m, sub, ln in entries if n == "57519.dat"]
    links = [(p, m) for n, p, m, sub, ln in entries if n == "57518.dat"]
    if len(wheels) != 4 or len(links) != 68:
        raise ValueError("frozen D07 parts inventory differs from expected 4 wheels / 68 links")
    lib = Library(source_dir)
    wt = lib.mesh("57519.dat")
    lt = lib.mesh("57518.dat")
    wheel_objects = [mesh_from_triangles(wt, p, m) for p, m in wheels]
    link_objects = [mesh_from_triangles(lt, p, m) for p, m in links]
    results = []
    start = time.monotonic()
    for wi, (wp, wm) in enumerate(wheels):
        for li, (lp, lm) in enumerate(links):
            if math.dist(wp, lp) > nearby_ldu:
                continue
            row = {"wheel": wi, "link": li}
            a, b = wheel_objects[wi], link_objects[li]
            row["wheel_watertight"] = bool(a.is_watertight)
            row["link_watertight"] = bool(b.is_watertight)
            row["triangle_counts"] = [int(len(a.faces)), int(len(b.faces))]
            try:
                collision = _collision(a, b, tolerance=1e-5)
                row.update(collision)
            except Exception as exc:
                row.update(classification="INDETERMINATE_RUNTIME", error=str(exc))
            if not row["wheel_watertight"] or not row["link_watertight"]:
                row["solid_interpretation"] = "INDETERMINATE_OPEN_GEOMETRY"
            else:
                row["solid_interpretation"] = "NOT_CERTIFIED_WITHOUT_PENETRATION_SEPARATION_ORACLE"
            results.append(row)
    return {
        "schema": "df-mesh-01-d07-consumer-v1",
        "model_sha256": hashlib.sha256(model.read_bytes()).hexdigest(),
        "wheels": len(wheels), "links": len(links),
        "sprocket_triangles_each": len(wt), "link_triangles_each": len(lt),
        "source_dependency_count": len(lib.source_hashes),
        "source_sha256": lib.source_hashes,
        "nearby_distance_cutoff_LDU": nearby_ldu,
        "pairs": sorted(results, key=lambda x: (x["wheel"], x["link"])),
        "pairs_examined": len(results),
        "pairs_with_collision_flag": sum(bool(x.get("fcl_collision")) for x in results),
        "runtime_error_pairs": sum(x["classification"] == "INDETERMINATE_RUNTIME" for x in results),
        "continuous_motion": "UNQUALIFIED",
        "mechanical_clearance": "UNQUALIFIED",
        "elapsed_seconds_observation": round(time.monotonic() - start, 3),
        "limitations": [
            "No collision candidate is accepted as proven solid penetration.",
            "No collision-free sample is accepted as continuous clearance.",
            "Pairs outside frozen nearby LDU cutoff remain untested.",
            "Assembly contact geometry, tolerance and motion remain unqualified.",
        ],
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("model", type=pathlib.Path)
    p.add_argument("--source-dir", type=pathlib.Path, required=True)
    p.add_argument("--output", type=pathlib.Path, required=True)
    a = p.parse_args()
    report = replay(a.model, a.source_dir)
    a.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in (
        "wheels", "links", "pairs_examined", "pairs_with_collision_flag", "runtime_error_pairs",
        "mechanical_clearance", "elapsed_seconds_observation")}, sort_keys=True))
    return 2 if report["runtime_error_pairs"] or not report["pairs_examined"] else 0


if __name__ == "__main__":
    sys.exit(main())
