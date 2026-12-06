"""Parent-side recomputation of all material v7 observation fields.

The native verifier separately compares each reopened actual boundary against
a reference solid. Here a forged receipt cannot set its own tolerances, drop
a shape/stage/face/overlap entry, or disguise a placement/volume change.
"""
from fractions import Fraction as Q
from itertools import combinations

from .angled_emit import envelope
from .angled_oracle import bounds
from .contracts import require, shape
from .joinery_scene import numeric

CHECKS = ("angled-native-reopened", "angled-native-editable-history", "angled-native-all-stages",
          "angled-native-world-shape", "angled-step-independent", "angled-native-step-intersection",
          "angled-mesh-native-bound")
METRIC = ("bounds_mm", "volume_mm3", "volume_interval_mm3", "missing_mm3", "excess_mm3",
          "faces", "face_edges", "face_vertices")


def _volume(c):
    # Triangulate the contour algebraically about its first vertex.
    x, y = c["profile"][0]
    area2 = sum((a-x)*(d-y)-(b-y)*(e-x)
                for (a,b), (e,d) in zip(c["profile"][1:], c["profile"][2:]))
    return area2 * Q(1, 2) * c["depth"]


def _cap(volume_mm3):
    return min(.1, max(.001, volume_mm3 * 1e-10))


def _prism_topology(c):
    n = len(c["profile"])
    return n + 2, 6 * n


def _stage_topology(p, index):
    if not index or not p["cuts"][0]["id"].startswith(("pin-slot", "tail-slot")):
        return _prism_topology(p["stages"][index][0])
    if p["cuts"][0]["id"].startswith("pin-slot"):
        return 6 + 4 * index, 24 + 24 * index
    side_notches = 1 + int(index == len(p["cuts"]))
    delta = index*4 - side_notches*2
    return 6 + delta, 24 + 6*delta


def _shape_metrics(row, part, cells, volume, top):
    limits = envelope(part, cells)
    dims = [limits[i][j] for j in range(2) for i in range(3)]
    b = row["bounds_mm"]
    require(type(b) is list and len(b) == 6 and all(
            numeric(actual, float(bounds(q)[0])/1000-.001, float(bounds(q)[1])/1000+.001)
            for actual, q in zip(b, dims)), "ANGLED_NATIVE_BOUNDS")
    lo, hi = (float(q) / 1e9 for q in bounds(volume))
    tol = _cap(hi)
    pair = row["volume_interval_mm3"]
    require(type(pair) is list and len(pair) == 2 and
            all(numeric(a, v-1e-7, v+1e-7) for a, v in zip(pair, (lo, hi)))
            and pair[0] <= pair[1] and numeric(row["volume_mm3"], lo-tol, hi+tol)
            and all(numeric(row[k], 0, tol) for k in ("missing_mm3", "excess_mm3")),
            "ANGLED_NATIVE_VOLUME")
    require(all(type(row[k]) is int for k in ("faces", "face_edges", "face_vertices"))
            and (row["faces"], row["face_edges"], row["face_vertices"]) == (top[0], top[1], top[1]),
            "ANGLED_NATIVE_FACE_INVENTORY")


def _fit(rows, plan):
    fit = plan["fit"]
    want = fit.get("seams")
    if want is not None:
        require(type(rows) is list and len(rows) == len(want), "ANGLED_NATIVE_SEAM_INVENTORY")
        for row, seam in zip(rows, want):
            shape(row, ("kind", "part_ids", "face_areas_mm2"))
            a = float(seam["area_um2"]) / 1e6
            tol = min(.1, max(.001, abs(a)*1e-9))
            require(row["kind"] == "miter-seam" and row["part_ids"] ==
                    [seam["part"], seam["neighbor"]] and type(row["face_areas_mm2"]) is list
                    and len(row["face_areas_mm2"]) == 2 and all(
                        numeric(x, a-tol, a+tol) for x in row["face_areas_mm2"]),
                    "ANGLED_NATIVE_SEAM_GEOMETRY")
    elif plan["kind"] == "through_dovetail":
        pair, = fit["pairs"]
        tail, pin = (next(p for p in plan["parts"] if p["id"] == pair[k]) for k in ("first","second"))
        from math import sqrt
        nominal_area = float(pin["size"][0] * tail["size"][2]) * sqrt(1+float(fit["slope"])**2) / 1e6
        tol = min(.1, max(.001, nominal_area*1e-9))
        require(type(rows) is list and len(rows)==2*len(fit["tail_bands_um"]), "ANGLED_NATIVE_FLANK_INVENTORY")
        for i,row in enumerate(rows):
            shape(row, ("kind", "part_ids", "tail", "side", "clearance_y_mm",
                        "clearance_normal_mm", "face_areas_mm2"))
            require(row["kind"] == "through-dovetail-flank" and row["part_ids"] ==
                    [tail["id"],pin["id"]] and type(row["tail"]) is int and row["tail"] == 1+i//2
                    and type(row["side"]) is int and row["side"] == i%2, "ANGLED_NATIVE_FLANK_IDENTITY")
            for col, quantity in (("clearance_y_mm",fit["clearance_um"]),
                                  ("clearance_normal_mm",fit["normal_gap_um"])):
                lo,hi = (float(x)/1000 for x in bounds(quantity))
                require(type(row[col]) is list and len(row[col])==4 and all(
                        numeric(x,lo-.001,hi+.001) for x in row[col]), "ANGLED_NATIVE_FLANK_GAP")
            require(type(row["face_areas_mm2"]) is list and len(row["face_areas_mm2"])==2 and
                    all(numeric(x,nominal_area-tol,nominal_area+tol) for x in row["face_areas_mm2"]),
                    "ANGLED_NATIVE_FLANK_AREA")
    else:
        require(rows == [], "ANGLED_NATIVE_UNEXPECTED_FIT")


def assess(metrics, plan, mesh, *, source=False):
    extra = ("preflight_seconds",) if source else ()
    shape(metrics, ("tool_version", "checks", "native", "step", "native_contacts",
                    "step_contacts", "native_fit", "step_fit", "mesh", *extra))
    require(metrics["tool_version"] == "26.3.0" and metrics["checks"] == list(CHECKS))
    if source:
        require(numeric(metrics["preflight_seconds"], 0, 90))
    parts = {p["id"]: p for p in plan["parts"]}
    for key in ("native", "step"):
        require(type(metrics[key]) is dict and set(metrics[key]) == set(parts),
                "ANGLED_NATIVE_COMPONENT_INVENTORY")
    pairs = list(combinations(sorted(parts), 2))
    for key in ("native_contacts", "step_contacts"):
        rows = metrics[key]
        require(type(rows) is list and len(rows) == len(pairs), "ANGLED_NATIVE_PAIR_INVENTORY")
        for row, pair in zip(rows, pairs):
            shape(row, ("part_ids", "intersection_mm3"))
            require(row["part_ids"] == list(pair) and numeric(row["intersection_mm3"], 0, .001),
                    "ANGLED_NATIVE_INTERSECTION")
    for pid, part in parts.items():
        steps = metrics["native"][pid]["stages"]
        cuts = part["cuts"]
        require(type(steps) is list and len(steps) == len(cuts)+1)
        for i, (row, cells) in enumerate(zip(steps, part["stages"])):
            shape(row, (*METRIC, "stage", *(("tool",) if i else ())))
            require(row["stage"] == (cuts[i-1]["id"] if i else "stock"))
            _shape_metrics(row, part, cells, sum(_volume(c) for c in cells), _stage_topology(part, i))
            if i:
                cut = cuts[i-1]
                shape(row["tool"], METRIC)
                _shape_metrics(row["tool"], part, [cut], _volume(cut), _prism_topology(cut))
        require({k:v for k,v in metrics["native"][pid].items() if k != "stages"} == steps[-1])
        step = metrics["step"][pid]
        shape(step, METRIC)
        _shape_metrics(step, part, part["stages"][-1], part["volume"], _stage_topology(part, len(cuts)))
    for key in ("native_fit", "step_fit"):
        _fit(metrics[key], plan)
    shape(metrics["mesh"], ("vertices", "triangles"))
    require(all(type(metrics["mesh"][k]) is int and metrics["mesh"][k] ==
                sum(len(p[f]) for p in mesh["parts"]) for k, f in
                (("vertices", "vertices_um"), ("triangles", "triangles"))),
            "ANGLED_NATIVE_MESH_RECEIPT")
