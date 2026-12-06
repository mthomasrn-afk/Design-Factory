"""Deterministic nominal schedules and local orthographic profiles for v5.

All manufacturing dimensions are source micrometres represented exactly in
millimetres. These are geometry witnesses, not machine control instructions.
"""
from collections import Counter
from io import StringIO
import csv
import json
from xml.etree.ElementTree import Element, SubElement, tostring

from .joinery_contract import DIMS

BOM = ("component_kind", "material_id", "length_mm", "width_mm", "thickness_mm",
       "diameter_mm", "quantity")
CUTLIST = ("component_id", "component_kind", "material_id", "length_mm", "width_mm",
           "thickness_mm", "diameter_mm", "grain_axis", "axis_permutation")
MACHINING = ("component_id", "feature_id", "pattern_id", "primitive_id", "feature_kind",
             "primitive_kind", "face", "datum", "u_mm", "v_mm", "width_mm", "height_mm",
             "diameter_mm", "pilot_diameter_mm", "mouth_diameter_mm", "depth_mm",
             "axial_start_mm", "recess_depth_mm", "included_angle_deg", "termination",
             "tool_id", "tool_kind", "tool_width_or_diameter_mm", "tool_max_depth_mm",
             "edit_parameters", "note")
ROLES = {"bom": "bom.csv", "cutlist": "cutlist.csv", "machining": "machining.csv", "drawing": "drawing.svg"}
FACES = tuple(axis + side for axis in "lwt" for side in ("_min", "_max"))
TITLE = "Nominal woodworking details — not fabrication release"


def local_vector(row, xyz):
    if row is None:
        return tuple(xyz)
    return tuple(xyz["xyz".index(a[-1])] * (-1 if a.startswith("-") else 1)
                 for a in row["axis_permutation"])


def local_point(row, xyz):
    if row is None:
        return tuple(xyz)
    return local_vector(row, tuple(v-o for v, o in zip(xyz, row["position_um"])))


def mm(v):
    if v is None:
        return ""
    a, b = divmod(abs(v), 1000)
    return f"{'-' if v < 0 else ''}{a}.{b:03d}"


def csv_bytes(columns, rows):
    out = StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(rows)
    return out.getvalue().encode()


def solid_dims(component):
    row = component["row"]
    if component["kind"] == "board":
        return tuple(row[k] for k in DIMS) + (None,)
    return row["length_um"], None, None, row["diameter_um"]


def profile(row, p):
    """Convert world primitive bounds to the face datum and entry-depth axis."""
    source = p["source"]
    face = source["face"]
    dims = [row[k] for k in DIMS]
    n = "lwt".index(face[0])
    u, v = (i for i in range(3) if i != n)
    a, b = (local_point(row, p["bounds_um"][r:r+3]) for r in (0, 3))
    lo = [min(x, y) for x, y in zip(a, b)]
    hi = [max(x, y) for x, y in zip(a, b)]
    along = lo[n] if face.endswith("_min") else dims[n] - hi[n]
    axial = hi[n] - lo[n]
    if p["kind"] == "box":
        x, y = lo[u], lo[v]
        w, h = hi[u]-x, hi[v]-y
        radius = end_radius = None
    else:
        center = local_point(row, p["center_um"])
        x, y = center[u], center[v]
        radius, end_radius = p["radius_um"], p["end_radius_um"]
        w = h = None
    termination = source.get("termination")
    if source["kind"] == "through_hole":
        termination = "through"
    if source["kind"] in {"blind_hole", "mortise"}:
        termination = "blind"
    note = {"mortise": "square corners; not a router access claim",
            "tenon": "four shoulder regions; remaining tongue",
            "blind_hole": "nominal flat floor; no drill point",
            "counterbore": "coaxial stepped circular recess",
            "countersink": "nominal 90 degree included circular recess",
            "half_lap": "open rectangular lap; nominal dry fit"}.get(source["kind"], "nominal geometry only")
    return dict(face=face, axes="lwt"[u]+"lwt"[v], face_u=dims[u], face_v=dims[v], normal=dims[n],
                x=x, y=y, width=w, height=h, radius=radius, end_radius=end_radius,
                depth=axial, axial_start=along, termination=termination, note=note)


def machining_rows(data, tools):
    for pid, _, p, f in data:
        s = p["source"]
        radius = f["radius"]
        recess = s.get("recess_depth_um")
        if s["kind"] == "countersink":
            recess = (s["mouth_diameter_um"] - s["pilot_diameter_um"]) // 2
        tool = tools[p["tool_id"]]
        size = next(tool[k] for k in ("cut_width_um", "diameter_um", "max_diameter_um") if k in tool)
        edit = json.dumps(s, sort_keys=True, separators=(",", ":"), allow_nan=False)
        yield (pid, p["feature_id"], p["pattern_id"] or "", p["id"], s["kind"], p["kind"], f["face"], "0,0",
               mm(f["x"]), mm(f["y"]), mm(f["width"]), mm(f["height"]),
               mm(2 * radius if radius is not None else None), mm(s.get("pilot_diameter_um")),
               mm(s.get("mouth_diameter_um")), mm(f["depth"]), mm(f["axial_start"]), mm(recess),
               s.get("included_angle_deg", ""), f["termination"] or "", p["tool_id"], tool["kind"],
               mm(size), mm(tool["max_depth_um"]), edit, f["note"])


def node(parent, tag, attrs=None, **style):
    d = dict(attrs or {}, **style)
    return SubElement(parent, tag, {k: str(v) for k, v in d.items()})


def label(parent, content, x, y):
    node(parent, "text", x=mm(x), y=mm(y)).text = content


def rect(parent, x, y, w, h, tags=None, *, fill="none"):
    return node(parent, "rect", tags, x=mm(x), y=mm(y), width=mm(w), height=mm(h),
                fill=fill, stroke="#283e4b")


def section(parent, p, f, at_x, at_y):
    """Axial cross-section accurate in depth and diameter/width."""
    kinds = p["source"]
    sub = node(parent, "g", {"data-section": p["id"], "data-depth-mm": mm(f["depth"]),
                            "data-axial-start-mm": mm(f["axial_start"])},
               transform=f"translate({mm(at_x)} {mm(at_y)})")
    h = f["depth"]
    if f["radius"] is None:
        rect(sub, 0, 0, f["width"], h, {"data-profile": "rectangle"}, fill="#acd2e5")
    elif p["kind"] == "cylinder":
        rect(sub, -f["radius"], 0, 2*f["radius"], h, {"data-profile": "cylinder"}, fill="#acd2e5")
    else:
        a, b = f["radius"], f["end_radius"]
        points = " ".join(f"{mm(x)},{mm(y)}" for x, y in ((-a, 0), (a, 0), (b, h), (-b, h)))
        node(sub, "polygon", {"data-profile": "cone"}, points=points, fill="#acd2e5", stroke="#283e4b")
    size = f["width"] if f["radius"] is None else 2*f["radius"]
    label(sub, f"{p['id']}: {kinds['kind']}; width/diameter {mm(size)} mm; "
          f"entry +{mm(f['axial_start'])} mm, depth {mm(h)} mm", 0, -2000)


def drawing(plan, data):
    compiled, exits = {}, {}
    for pid, _, p, f in data:
        face = f["face"]
        compiled.setdefault((pid, face), []).append((p, f))
        if (f["termination"] == "through" and f["end_radius"] is not None
                and f["axial_start"] + f["depth"] == f["normal"]):
            opposite = face[0] + ("_max" if face.endswith("_min") else "_min")
            exits.setdefault((pid, opposite), []).append((p, f))
    root = Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "data-unit": "mm",
                           "font-size": "7", "font-family": "sans-serif"})
    node(root, "title").text = TITLE
    label(root, TITLE, 12000, 15000)
    label(root, "Face coordinates use local stock datum (0,0). Axial depth inward. Dimensions in mm.", 12000, 29000)
    max_u = max(max(x for x in solid_dims(c) if x is not None) for c in plan["components"].values())
    lane = max_u + 240000
    y = 55000
    for pid, c in sorted(plan["components"].items()):
        r = c["row"]
        if c["kind"] == "pin":
            d, length = r["diameter_um"], r["length_um"]
            sub = node(root, "g", {"data-component": pid, "data-face": "pin"},
                       transform=f"translate({mm(15000)} {mm(y)})")
            label(sub, f"{pid}: wooden pin {mm(d)} mm diameter, length {mm(length)} mm, axis {r['axis']}", 0, -6000)
            rect(sub, 0, 0, length, d, {"data-profile": "pin-axial"}, fill="#acd2e5")
            node(sub, "circle", {"data-profile": "pin-end"}, cx=mm(length+d+5000),
                 cy=mm(d//2), r=mm(d//2), fill="#acd2e5", stroke="#283e4b")
            y += d + 40000
            continue
        dims = [r[key] for key in DIMS]
        label(root, f"{pid}: blank {mm(dims[0])} × {mm(dims[1])} × {mm(dims[2])} mm; "
              f"grain {r['grain_axis']}; axes {'/'.join(r['axis_permutation'])}", 15000, y)
        y += 25000
        for left, right in zip(FACES[::2], FACES[1::2]):
            height = 0
            for col, face in enumerate((left, right)):
                n = "lwt".index(face[0]); u, v = (i for i in range(3) if i != n)
                sub = node(root, "g", {"data-component": pid, "data-face": face,
                                       "data-axes": "lwt"[u]+"lwt"[v], "data-datum": "0,0"},
                           transform=f"translate({mm(15000+col*lane)} {mm(y)})")
                label(sub, f"{face}: {'lwt'[u].upper()} right, {'lwt'[v].upper()} down, datum (0,0); "
                      f"{mm(dims[u])} × {mm(dims[v])} mm", 0, -7000)
                rect(sub, 0, 0, dims[u], dims[v], {"data-stock": "outline"})
                # Draw larger nested outlines first: no concealed compound cutter profile.
                primitives = compiled.get((pid, face), ())
                for p, f in sorted(primitives, key=lambda pf: (-(pf[1]["radius"] or 0), pf[0]["id"])):
                    tags = {"data-primitive": p["id"], "data-feature": p["feature_id"],
                            "data-pattern": p["pattern_id"] or ""}
                    if f["radius"] is None:
                        rect(sub, f["x"], f["y"], f["width"], f["height"], tags, fill="#acd2e5")
                    else:
                        node(sub, "circle", tags, cx=mm(f["x"]), cy=mm(f["y"]), r=mm(f["radius"]),
                             fill="none", stroke="#283e4b")
                # Mark the actual open exit on the opposite face, including
                # the narrow terminal pilot of a stepped or tapered recess.
                for p, f in exits.get((pid, face), ()):
                    node(sub, "circle", {"data-exit-of": p["id"], "data-feature": p["feature_id"]},
                         cx=mm(f["x"]), cy=mm(f["y"]), r=mm(f["end_radius"]),
                         fill="none", stroke="#283e4b")
                at = dims[v]+14000
                for p, f in primitives:
                    section(sub, p, f, max(0, f["radius"] or 0), at)
                    at += f["depth"]+14000
                height = max(height, at)
            y += height+22000
    root.set("viewBox", f"0 0 {mm(2*lane+30000)} {mm(y+20000)}")
    return tostring(root, encoding="utf-8") + b"\n"


def schedules(plan, raw=None):
    """Return the four canonical supporting payloads, bound by the CLI."""
    tools = plan.get("tools", raw["tools"] if raw is not None else None)
    if tools is None:
        raise ValueError("tool table absent from practical plan")
    if type(tools) is list:
        tools = {r["tool_id"]: r for r in tools}
    comps = plan["components"]
    grouped = Counter((c["kind"], c["row"]["material_id"], *solid_dims(c)) for c in comps.values())
    bom = [(kind, mat, *(mm(v) for v in vals), n) for (kind,mat,*vals),n in sorted(grouped.items())]
    cutlist, data = [], []
    for pid, c in sorted(comps.items()):
        r = c["row"]
        cutlist.append((pid,c["kind"],r["material_id"],*(mm(x) for x in solid_dims(c)),
                        r.get("grain_axis",""), ",".join(r.get("axis_permutation", ())) or r.get("axis","")))
        data.extend((pid, r, p, profile(r, p)) for p in c["cuts"])
    return {"bom": csv_bytes(BOM,bom), "cutlist": csv_bytes(CUTLIST,cutlist),
            "machining": csv_bytes(MACHINING,machining_rows(data,tools)), "drawing": drawing(plan,data)}


def emit(out, raw, plan):
    for role, content in schedules(plan, raw).items():
        with (out / ROLES[role]).open("xb") as stream:
            stream.write(content)
