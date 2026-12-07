"""Canonical exchange and nominal shop documents (no geometry from labels)."""
import csv
from fractions import Fraction
from html import escape
import io
import json
from itertools import product

from .angled_oracle import Interval, bounds, enclosure, finished_faces, quantity

BOM = ("part_id", "material_id", "grain_axis", "quantity",
       "raw_length_um", "raw_width_um", "raw_thickness_um")
CUTLIST = ("part_id", "material_id", "grain_axis", "raw_length_um", "raw_width_um",
           "raw_thickness_um", "outside_length_um", "inside_length_um", "finished_x_um",
           "finished_y_um", "finished_z_um", "finished_volume_um3")
MACHINING = ("part_id", "feature_id", "stage", "family", "end", "reference_face",
             "retained_side", "tool_access", "at_zero_um", "at_max_um", "long_point_um",
             "short_point_um", "angle_deg", "root_width_um", "tip_width_um", "pitch_um",
             "clearance_um", "slope_numerator", "slope_denominator")


def scalar(q, source):
    out = quantity(q)
    if "lo" in out:
        out["source"] = source
    return out


def _wire(obj, source, dimensions=False):
    if isinstance(obj, (Fraction, Interval)) or (dimensions and type(obj) is int):
        return scalar(obj, source)
    if isinstance(obj, dict):
        return {k: _wire(v, f"{source}/{k}", dimensions) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_wire(v, f"{source}/{i}", dimensions) for i, v in enumerate(obj)]
    return obj


def _json(obj):
    return json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("ascii") + b"\n"


def points(part, cells, *, world=True):
    """Evaluate analytic vertices. No mesh data is consulted."""
    for cell in cells:
        ax = cell["axis"]
        transverse = [i for i in range(3) if i != ax]
        for v, height in product(cell["profile"], (cell["start"], cell["start"] + cell["depth"])):
            xyz = [0, 0, 0]
            xyz[ax] = height
            xyz[transverse[0]], xyz[transverse[1]] = v
            yield tuple(part["origin"][j] + sum(part["axes"][i][j] * xyz[i] for i in range(3))
                        for j in range(3)) if world else tuple(xyz)


def envelope(part, cells):
    verts = list(points(part, cells))
    out = []
    for i in range(3):
        limits = [bounds(p[i]) for p in verts]
        out.append((enclosure(min(v[0] for v in limits), min(v[1] for v in limits)),
                    enclosure(max(v[0] for v in limits), max(v[1] for v in limits))))
    return tuple(out)


def exchange(concept, plan, approved_sha):
    header = {"schema_version": 1, "unit": "um", "coordinate_frame": concept["coordinate_frame"],
              "concept_sha256": approved_sha, "kind": plan["kind"]}
    rows = []
    for p in plan["parts"]:
        prefix = "/parts/" + str(len(rows))
        profile = ("profile", "start", "depth")
        def primitive(cell, path):
            return {k: _wire(v, f"{path}/{k}", k in profile) for k, v in cell.items()}
        rows.append({"part_id": p["id"], "material_id": p["material"], "grain_axis": p["grain"],
                     "origin_um": _wire(p["origin"], prefix + "/origin_um", True),
                     "axes": _wire(p["axes"], prefix + "/axes", True),
                     "raw_size_um": _wire(p["size"], prefix + "/raw_size_um", True),
                     "raw_bounds_um": _wire(p["raw_bounds"], prefix + "/raw_bounds_um", True),
                     "finished_bounds_um": _wire(envelope(p, p["stages"][-1]), prefix + "/finished_bounds_um", True),
                     "finished_volume_um3": scalar(p["volume"], prefix + "/finished_volume_um3"),
                     "finished_faces_um": _wire(finished_faces(p, world=True), prefix + "/finished_faces_um", True),
                     "finished_cells": [primitive(v, f"{prefix}/finished_cells/{i}")
                                        for i, v in enumerate(p["stages"][-1])],
                     "cuts": [primitive(v, f"{prefix}/cuts/{i}") for i, v in enumerate(p["cuts"])],
                     "features": _wire(p["features"], prefix + "/features"),
                     "dimensions": _wire(p["dimensions"], prefix + "/dimensions")})
    return {"angled-parts": _json(dict(header, parts=rows)),
            "angled-fit": _json(dict(header, fit=_wire(plan["fit"], "/fit")))}


def _csv(columns, rows, role):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(columns)
    for row_id, row in rows:
        writer.writerow([_json(scalar(row[k], f"/{role}/{row_id}/{k}")).decode().strip()
                         if k in row and k.endswith(("_um", "_um3", "_deg"))
                         else row.get(k, "") for k in columns])
    return stream.getvalue().encode("ascii")


def _number(q):
    # Display-only vector coordinates; CAD and fit retain exact bounds.
    x = float(q) / 1000
    return f"{x:.8f}".rstrip("0").rstrip(".") or "0"


def _svg(concept, plan):
    # Two bounded plan/elevation projections plus editable-cut reference panels.
    # Float evaluation here is for vector drawing only, never the inverse path.
    parts = plan["parts"]
    bounds = [envelope(p, p["stages"][-1]) for p in parts]
    min_x = min(float(r[0][0]) for r in bounds) / 1000
    max_x = max(float(r[0][1]) for r in bounds) / 1000
    min_y = min(float(r[1][0]) for r in bounds) / 1000
    max_y = max(float(r[1][1]) for r in bounds) / 1000
    min_z = min(float(r[2][0]) for r in bounds) / 1000
    max_z = max(float(r[2][1]) for r in bounds) / 1000
    width = max(max_x - min_x, 220) + 24
    yspan = max(max_y - min_y, 5)
    zspan = max(max_z - min_z, 5)
    nfeatures = sum(len(p["features"]) for p in parts)
    panel_start = yspan + zspan + 60
    height = panel_start + 12 * nfeatures + 18
    def projected(ps, other):
        return " ".join(f"{x/1000-min_x+10:.8f},{y:.8f}" for x, y in
                        ((float(q[0]), (max_y-float(q[1])/1000+18) if other == 1
                          else (max_z-float(q[2])/1000+yspan+42)) for q in ps))
    def polygon(ref, text):
        return f'<polygon data-ref="{ref}" points="{text}"/>'
    def hull(vertices, other):
        pairs = sorted({(float(v[0]), float(v[other])) for v in vertices})
        def half(sequence):
            result = []
            for x, y in sequence:
                while len(result) > 1:
                    a, b = result[-2:]
                    if (b[0]-a[0])*(y-a[1]) - (b[1]-a[1])*(x-a[0]) > 0:
                        break
                    result.pop()
                result.append((x, y))
            return result
        return [tuple(x if j == 0 else y if j == other else 0 for j in range(3))
                for x, y in half(pairs)[:-1] + half(reversed(pairs))[:-1]]
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:.8f} {height:.8f}" data-unit="mm">',
           f'<title>{escape(concept["label"])}</title>',
           '<g fill="#dde9ef" stroke="#284151" stroke-width="0.25">']
    for p in parts:
        ref = "part:" + p["id"]
        for c in p["stages"][-1]:
            q = list(points(p, [c]))
            for i in (1, 2):
                out.append(polygon(ref, projected(hull(q, i), i)))
    out += ['</g>', '<g font-family="sans-serif" font-size="3" fill="#142633">',
            '<text x="10" y="8">Plan (XY): nominal geometry</text>',
            f'<text x="10" y="{yspan+32:.8f}">Elevation (XZ): nominal geometry</text>',
            f'<text x="10" y="{panel_start-6:.8f}">End and socket details; local profiles not to common scale</text>']
    counter = 0
    for p in parts:
        cuts = {cut["id"]: cut for cut in p["cuts"]}
        for feature in p["features"]:
            ref = "feature:" + p["id"] + ":" + feature["id"]
            y = panel_start + 12 * counter
            out.append(f'<text data-ref="{ref}" x="10" y="{y:.8f}">{p["id"]} / {feature["id"]}</text>')
            if feature["id"] in cuts:
                cut = cuts[feature["id"]]
                x0, y0 = (min(float(v[i]) for v in cut["profile"]) for i in range(2))
                dx, dy = (max(float(v[i]) for v in cut["profile"]) - (x0,y0)[i] for i in range(2))
                coords = " ".join(f"{64+max(1,40*(float(x)-x0)/dx):.8f},{y+2-6*(float(z)-y0)/dy:.8f}"
                                  for x, z in cut["profile"])
                out.append(f'<polygon data-ref="{ref}" points="{coords}" fill="#dde9ef" stroke="#284151" stroke-width="0.25"/>')
            fields = (("At 0", "at_zero_um"), ("At max", "at_max_um")) if "at_zero_um" in feature else (
                ("Root", "root_width_um"), ("Tip", "tip_width_um"), ("Gap", "clearance_um"))
            dims = " / ".join(f"{label} {_number(feature[key])} mm" for label, key in fields)
            a = feature.get("angle_deg", feature.get("geometric_angle_deg", 0))
            out.append(f'<text data-ref="{ref}" x="108" y="{y:.8f}">{dims}; nominal {float(a):.4f} deg</text>')
            counter += 1
    out += [f'<text x="10" y="{height-5:.8f}">Not a cutting or print-scale instruction. Tool access not assessed.</text>', '</g></svg>']
    return ("\n".join(out) + "\n").encode("ascii")


def build_documents(concept, plan):
    bom, cutlist, machining = [], [], []
    for p in plan["parts"]:
        pid = p["id"]
        stock = {"part_id": pid, "material_id": p["material"], "grain_axis": p["grain"],
                 **dict(zip(BOM[-3:], p["size"]))}
        bom.append((pid, dict(stock, quantity=1)))
        cut = {**stock, "finished_volume_um3": p["volume"],
               **{f"finished_{axis}_um": hi-lo
                  for axis, (lo, hi) in zip("xyz", envelope(p, p["stages"][-1]))}}
        for column, key in (("outside_length_um", "outer_edge_um"), ("inside_length_um", "inner_edge_um")):
            if key in p["dimensions"]:
                cut[column] = p["dimensions"][key]
        cutlist.append((pid, cut))
        stages = {c["id"]: i for i, c in enumerate(p["cuts"], 1)}
        for f in p["features"]:
            entry = {"part_id": pid, "feature_id": f["id"], "stage": stages.get(f["id"], 0),
                     "family": f["kind"], "reference_face": f["reference_face"],
                     "retained_side": f.get("retained_side", "outside-cutter"),
                     "end": f["id"].split("-", 1)[0] if f["id"] in ("min-end", "max-end") else "through",
                     "tool_access": "not_assessed"}
            for k in ("at_zero_um", "at_max_um", "long_point_um", "short_point_um", "angle_deg",
                      "root_width_um", "tip_width_um", "pitch_um", "clearance_um"):
                if k in f:
                    entry[k] = f[k]
            if "slope" in f:
                entry.update(slope_numerator=f["slope"].numerator, slope_denominator=f["slope"].denominator,
                             angle_deg=f["geometric_angle_deg"])
            machining.append((pid + ":" + f["id"], entry))
    return {"bom": _csv(BOM, bom, "bom"), "cutlist": _csv(CUTLIST, cutlist, "cutlist"),
            "machining": _csv(MACHINING, machining, "machining"), "drawing": _svg(concept, plan)}
