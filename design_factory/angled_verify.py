"""Reopen native CAD and neutral STEP with an independent direct OCC reference.

The approved concept is the only geometry input. The independent planar
construction uses world-space wires, faces and extrusion, irrespective of
the producer's stored sketches, group placements, or result metadata.
"""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path[:0] = [sys.argv[1], str(Path(__file__).resolve().parents[1])]

import FreeCAD as App
import Part
from pathlib import Path
import sys

from hashlib import sha256
from fractions import Fraction
from itertools import combinations
from math import dist, isfinite, prod

from design_factory.angled_oracle import bounds, derive
from design_factory.contracts import bounded, json_load, write_json
from design_factory.joinery_verify import (assert_that as require, bounds_of, leaves, near,
                                            object_named, parent_shape, property_values, vector,
                                            visibility, volume_tolerance)
from design_factory.practical_verify import origin_inventory, single

VERSION = "26.3.0"
LIN = .001
IJK = ((1, 0, 0), (0, 1, 0), (0, 0, 1))
CHECKS = ("angled-native-reopened", "angled-native-editable-history",
          "angled-native-all-stages", "angled-native-world-shape", "angled-step-independent",
          "angled-native-step-intersection", "angled-mesh-native-bound")


def vec(coords):
    return App.Vector(*map(float, coords))


def mm(um):
    return [float(q) / 1000 for q in um]


def close(a, b, tolerance=LIN):
    return (len(a) == len(b) and all(isfinite(v) for v in a) and
            dist(a, b) <= tolerance)


def bb_close(a, b):
    return all(near(x, y, LIN) for x, y in zip(a, b))


def pose(obj, origin, axes):
    require(close(vector(obj.Placement.Base), mm(origin)), f"{obj.Name} origin")
    for axis, direction in zip(IJK, axes):
        actual = vector(obj.Placement.Rotation.multVec(vec(axis)))
        require(close(actual, tuple(map(float, direction)), 1e-8), f"{obj.Name} rotation")


def with_deps(obj, want):
    require(not obj.ExpressionEngine and set(obj.OutList) == set(want),
            f"{obj.Name} unexpected native dependencies")


def world(local, p):
    result = mm(p["origin"])
    for position, axis in zip(local, p["axes"]):
        for i in range(3):
            result[i] += float(position) * float(axis[i]) / 1000
    return vec(result)


def direct_prism(p, axis, start, depth, profile):
    zero = [0, 0, 0]
    zero[axis] = start
    normal = [0., 0., 0.]
    normal[axis] = float(depth) / 1000
    points = []
    ij = [i for i in range(3) if i != axis]
    for a, b in profile:
        u = zero[:]
        u[ij[0]], u[ij[1]] = a, b
        points.append(world(u, p))
    require(len(points) >= 3, "independent planar cut lacks a closed polygon")
    wire = Part.makePolygon(points + points[:1])
    extrusion = vec([sum(normal[k] * float(p["axes"][k][i]) for k in range(3)) for i in range(3)])
    return single(Part.Face(wire).extrude(extrusion))


def direct_cell(part, cell):
    return direct_prism(part, cell["axis"], cell["start"], cell["depth"], cell["profile"])


def reference_stage(part, cells):
    """Fuse independently specified remaining prisms, not a copy of the cut chain."""
    require(0 < len(cells) <= 10, "independent native cell count")
    solids = [direct_cell(part, cell) for cell in cells]
    return single(solids[0].fuse(solids[1:]).removeSplitter() if len(solids) > 1 else solids[0])


def cell_volume(cell):
    return signed_area(cell["profile"]) * cell["depth"]


def signed_area(poly):
    # Independent shoelace calculation on the canonical cut boundary.
    return sum(x * v - y * u for (x, y), (u, v) in zip(poly, poly[1:] + poly[:1])) * Fraction(1, 2)


def volume_range(q):
    # Exact values and outward intervals are compatible with independent
    # algebraic arithmetic. Convert endpoints only at the OCC boundary.
    lo, hi = bounds(q)
    return float(lo) / 10**9, float(hi) / 10**9


def quantity_matches(in_mm3, q):
    lo, hi = volume_range(q)
    tol = volume_tolerance(hi)
    require(0 < lo <= hi and isfinite(in_mm3) and lo - tol <= in_mm3 <= hi + tol,
            "observed or reference native volume outside approved window")
    return tol


def face_record(f):
    require(type(f.Surface).__name__ == "Plane" and isfinite(f.Area) and f.Area > 0 and
            f.Wires and all(w.isClosed() for w in f.Wires), "invalid or nonplanar native face")
    us, ue, vs, ve = f.ParameterRange
    direction = vector(f.normalAt((us + ue) / 2, (vs + ve) / 2))
    points = [vector(v.Point) for v in f.Vertexes]
    edges = []
    for e in f.Edges:
        require(type(e.Curve).__name__ == "Line" and len(e.Vertexes) == 2 and e.Length > 0,
                "invalid native planar edge")
        edges.append(tuple(vector(v.Point) for v in e.Vertexes))
    area = float(f.Area)
    return direction, points, edges, len(f.Wires), area


def vectors_match(a, b):
    return close(a, b)


def edges_match(a, b):
    return (close(a[0], b[0]) and close(a[1], b[1])) or (close(a[0], b[1]) and close(a[1], b[0]))


def unique(actual, expected, compare):
    if len(actual) != len(expected):
        return False
    rest = list(actual)
    for want in expected:
        hits = [i for i, item in enumerate(rest) if compare(item, want)]
        if len(hits) != 1:
            return False
        del rest[hits[0]]
    return True


def faces_match(a, b):
    return (a[3] == b[3] and close(a[0], b[0], 1e-7) and
            near(a[4], b[4], min(.1, max(.001, b[4] * 1e-9))) and
            unique(a[1], b[1], vectors_match) and unique(a[2], b[2], edges_match))


def compare(shape, ref, q):
    shape, ref = single(shape), single(ref)
    tol = quantity_matches(float(shape.Volume), q)
    quantity_matches(float(ref.Volume), q)
    bb = bounds_of(shape)
    require(bb_close(bb, bounds_of(ref)), "native world bounds differ from independent reference")
    actual, expected = map(lambda obj: [face_record(f) for f in obj.Faces], (shape, ref))
    require(unique(actual, expected, faces_match), "native planar face/edge/normal/vertex inventory")
    missing, excess = float(ref.cut(shape).Volume), float(shape.cut(ref).Volume)
    require(0 <= missing <= tol and 0 <= excess <= tol, "native directional difference over budget")
    return dict(bounds_mm=list(bb), volume_mm3=float(shape.Volume), volume_interval_mm3=list(volume_range(q)),
                missing_mm3=missing, excess_mm3=excess, faces=len(actual),
                face_edges=sum(len(row[2]) for row in actual), face_vertices=sum(len(row[1]) for row in actual))


def sketch_parameters(profile, cut):
    axis = cut["axis"]
    ij = [i for i in range(3) if i != axis]
    a, b = IJK[ij[0]], IJK[ij[1]]
    normal = tuple(int(i == axis) * (-1 if axis == 1 else 1) for i in range(3))
    start = tuple(cut["start"] if i == axis else 0 for i in range(3))
    pose(profile, start, (a, b, normal))
    with_deps(profile, ())
    require(profile.MapMode == "Deactivated" and not profile.AttachmentSupport,
            "unexpected native profile attachment")
    xy = cut["profile"]
    require(profile.GeometryCount == len(xy) and profile.ConstraintCount == len(xy) and
            all(c.Type == "Coincident" for c in profile.Constraints),
            "native editable profile geometry/constraint inventory")
    for i, (s, e) in enumerate(zip(xy, xy[1:] + xy[:1])):
        g = profile.Geometry[i]
        require(type(g).__name__ == "LineSegment" and not profile.getConstruction(i) and
                close(vector(g.StartPoint), mm((*s, 0))) and close(vector(g.EndPoint), mm((*e, 0))),
                "native editable profile vertices differ from independent model")
    require(len(profile.Shape.Wires) == 1 and profile.Shape.Wires[0].isClosed() and
            profile.Shape.isValid(), "native editable profile is not a closed wire")


def checked_object(doc, name, label, kind):
    obj = object_named(doc, name, label, kind)
    require(not any(s in ("Invalid", "Error") for s in obj.State), "invalid parametric object state")
    return obj


def inspect_native(doc, plan):
    native, solid, refs, inventory = {}, {}, {}, set()
    for i, p in enumerate(sorted(plan["parts"], key=lambda p: p["id"]), 1):
        pid = p["id"]
        try:
            group = checked_object(doc, f"Board{i:03}", f"{pid} container", "App::Part")
            pose(group, p["origin"], p["axes"])
            property_values(group, dict(PartId=pid, MaterialId=p["material"], GrainAxis=p["grain"]))
            require(visibility(group), "invisible native assembly group")
            origin = origin_inventory(group)
            inventory.update((group.Name, origin.Name, *(o.Name for o in origin.OriginFeatures)))
            initial = checked_object(doc, f"Stock{i:03}", f"{pid} stock" if p["cuts"] else pid, "Part::Box")
            pose(initial, (0, 0, 0), IJK)
            with_deps(initial, ())
            require(close([initial.Length.Value, initial.Width.Value, initial.Height.Value], mm(p["size"])),
                    "native editable stock dimensions")
            require(len(p["stages"]) == len(p["cuts"]) + 1, "independent stage inventory")
            reference = reference_stage(p, p["stages"][0])
            volume = prod(p["size"])
            stages = [dict(compare(parent_shape(initial, group), reference, volume), stage="stock")]
            children = [initial]
            prior = initial
            for j, cut in enumerate(p["cuts"], 1):
                postfix = f"{i:03}_{j:03}"
                fid = cut["id"]
                sketch = checked_object(doc, "Profile" + postfix, f"{pid} profile {fid}", "Sketcher::SketchObject")
                extrusion = checked_object(doc, "Cutter" + postfix, f"{pid} cutter {fid}", "Part::Extrusion")
                label = pid if j == len(p["cuts"]) else f"{pid} cut {fid}"
                feature = checked_object(doc, "Cut" + postfix, label, "Part::Cut")
                for ob in (sketch, extrusion, feature):
                    property_values(ob, dict(FeatureId=fid))
                sketch_parameters(sketch, cut)
                with_deps(extrusion, (sketch,))
                with_deps(feature, (prior, extrusion))
                pose(extrusion, (0, 0, 0), IJK)
                pose(feature, (0, 0, 0), IJK)
                require(extrusion.Base == sketch and extrusion.Solid and not extrusion.Symmetric and
                        str(extrusion.DirMode) == "Custom" and
                        close(vector(extrusion.Dir), IJK[cut["axis"]], 1e-8) and
                        near(extrusion.LengthFwd.Value, float(cut["depth"]) / 1000, LIN) and
                        near(extrusion.LengthRev.Value, 0, 1e-9) and near(extrusion.TaperAngle.Value, 0, 1e-9) and
                        feature.Base == prior and feature.Tool == extrusion and feature.Refine,
                        "native extrusion or boolean edit chain differs from approved feature")
                cut_ref = direct_cell(p, cut)
                removed = cell_volume(cut)
                tool_metrics = compare(parent_shape(extrusion, group), cut_ref, removed)
                reference = reference_stage(p, p["stages"][j])
                expected = sum(map(cell_volume, p["stages"][j]))
                remaining = volume - removed
                a, b = bounds(expected), bounds(remaining)
                require(a[0] <= b[1] and b[0] <= a[1], "independent stage partition volume disagreement")
                volume = expected
                computed = compare(parent_shape(feature, group), reference, volume)
                stages.append(dict(computed, stage=fid, tool=tool_metrics))
                prior = feature
                children.extend((sketch, extrusion, feature))
            final = single(parent_shape(prior, group))
            quantity_matches(float(final.Volume), p["volume"])
            left, right = volume_range(volume), volume_range(p["volume"])
            require(left[0] <= right[1] + 1e-6 and right[0] <= left[1] + 1e-6,
                    "independent final and cumulative cut volumes disagree")
            with_deps(group, (origin, *children))
            require(list(group.Group) == children and
                    all(o.getParentGeoFeatureGroup() == group and visibility(o) == (o == prior) for o in children),
                    "native child inventory, scope, or visibility")
            inventory.update(o.Name for o in children)
            solid[pid], refs[pid] = final, reference
            native[pid] = dict(stages[-1], stages=stages)
        except (ValueError, RuntimeError) as e:
            raise ValueError(f"native component {pid}: {e}") from e
    require({o.Name for o in doc.Objects} == inventory and len(doc.Objects) == len(inventory),
            "unexpected native editable document inventory")
    return native, solid, refs


def inspect_step(path, plan, refs):
    compound = Part.Shape()
    compound.read(str(path))
    remaining = list(leaves(compound, [0]))
    require(len(remaining) == len(refs), "STEP solid inventory mismatch")
    stats, shapes = {}, {}
    for part in sorted(plan["parts"], key=lambda p: p["id"]):
        pid = part["id"]
        hits = []
        for i, test in enumerate(remaining):
            if bb_close(bounds_of(test), bounds_of(refs[pid])):
                try:
                    hits.append((i, compare(test, refs[pid], part["volume"])))
                except ValueError:
                    continue
        require(len(hits) == 1, f"STEP independently matched geometry missing or ambiguous: {pid}")
        i, stats[pid] = hits[0]
        shapes[pid] = remaining.pop(i)
    return stats, shapes


def contacts(shapes):
    proof = []
    for a, b in combinations(sorted(shapes), 2):
        p, q = shapes[a], shapes[b]
        m, n = bounds_of(p), bounds_of(q)
        separated = any(m[i] > n[i + 3] + LIN or n[i] > m[i + 3] + LIN for i in range(3))
        shared = 0. if separated else float(p.common(q).Volume)
        require(0 <= shared <= .001, f"unexpected positive material overlap {a}/{b}")
        proof.append(dict(part_ids=[a, b], intersection_mm3=shared))
    return proof


def observed_quad(shape, desired, reason):
    """Measure one specific native planar face independently of BRep face order."""
    matches = []
    target = [tuple(v) for v in desired]
    for face in shape.Faces:
        points = [vector(v.Point) for v in face.Vertexes]
        if not unique(points, target, vectors_match):
            continue
        direction, _, _, _, area = face_record(face)
        vertices = [next(p for p in points if close(p, q)) for q in target]
        matches.append((direction, area, vertices))
    require(len(matches) == 1, reason)
    return matches[0]


def fit_faces(plan, shapes, concept):
    spec = concept["specification"]
    fit = plan["fit"]
    checks = []
    for seam in fit.get("seams", []):
        origin = spec["origin_um"]
        outer, inner = seam["outer"], seam["inner"]
        z = (0, spec["thickness_um"])
        points = [mm((p[0] + origin[0], p[1] + origin[1], h + origin[2]))
                  for h in z for p in (outer, inner)]
        ids = (seam["part"], seam["neighbor"])
        a, b = [observed_quad(shapes[pid], points, f"native miter seam face absent: {pid}") for pid in ids]
        require(close(a[0], tuple(-n for n in b[0]), 1e-7), "native miter seam normals not opposed")
        lo, hi = bounds(seam["area_um2"])
        require(all(float(lo) / 1e6 - .001 <= p[1] <= float(hi) / 1e6 + .001 for p in (a, b)),
                "native miter seam area differs from interval reference")
        checks.append(dict(kind="miter-seam", part_ids=list(ids), face_areas_mm2=[a[1], b[1]]))
    if concept["kind"] == "through_dovetail":
        l, d, t = (spec[n] for n in ("tail_body_length_um", "pin_thickness_um", "tail_thickness_um"))
        offset = spec["origin_um"]
        ids = (spec["tail_part_id"], spec["pin_part_id"])
        for i, (band, socket) in enumerate(zip(fit["tail_bands_um"], fit["pin_slots_um"]), 1):
            for side in (0, 1):
                faces = []
                for pid, row in zip(ids, (band, socket)):
                    root, tip = row[side], row[side + 2]
                    q = [(l, root, 0), (l + d, tip, 0), (l, root, t), (l + d, tip, t)]
                    q = [mm(tuple(a + b for a, b in zip(p, offset))) for p in q]
                    faces.append(observed_quad(shapes[pid], q, f"native dovetail flank missing: {pid} {i:02}"))
                a, b = faces
                require(close(a[0], tuple(-n for n in b[0]), 1e-7), "native dovetail flank normals not opposed")
                directed_gap = [(q[1] - p[1]) * (-1 if side == 0 else 1) for p, q in zip(a[2], b[2])]
                expected = spec["clearance_um"] / 1000
                require(all(near(g, expected, LIN) for g in directed_gap),
                        "observed native dovetail lateral clearance differs from approved clearance")
                normal_gap = [abs(sum(n * (q - p) for n, p, q in zip(a[0], pv, qv)))
                              for pv, qv in zip(a[2], b[2])]
                lo, hi = mm(bounds(fit["normal_gap_um"]))
                require(all(lo - LIN <= x <= hi + LIN for x in normal_gap),
                        "observed native dovetail normal clearance outside independent interval")
                checks.append(dict(kind="through-dovetail-flank", part_ids=list(ids), tail=i, side=side,
                                   clearance_y_mm=directed_gap, clearance_normal_mm=normal_gap,
                                   face_areas_mm2=[a[1], b[1]]))
    return checks


def main(out, concept, metrics):
    from design_factory.angled_tessellate import emit
    version = ".".join(filter(None, App.Version()[:3]))
    if version != VERSION:
        print(f"UNSUPPORTED_NATIVE_VERSION: {version}", flush=True)
        raise SystemExit(64)
    source = json_load(concept, 65536)
    approved = sha256(bounded(concept, 65536)).hexdigest()
    plan = derive(source)
    doc = App.openDocument(str(out / "assembly.FCStd"))
    try:
        native, solids, refs = inspect_native(doc, plan)
        observed = contacts(solids)
        native_fit = fit_faces(plan, solids, source)
        regenerated = emit(solids, plan, approved)
    finally:
        App.closeDocument(doc.Name)
    step, step_solids = inspect_step(out / "assembly.step", plan, refs)
    step_contacts = contacts(step_solids)
    step_fit = fit_faces(plan, step_solids, source)
    require(regenerated == bounded(out / "angled-mesh.json", 4 << 20),
            "presented triangles differ from actual independently reopened FCStd tessellation")
    import json
    mesh = json.loads(regenerated)
    counts = {k: sum(len(p[source]) for p in mesh["parts"])
              for k, source in (("vertices", "vertices_um"), ("triangles", "triangles"))}
    write_json(metrics, dict(tool_version=version, checks=list(CHECKS), native=native, step=step,
                             native_contacts=observed, step_contacts=step_contacts, mesh=counts,
                             native_fit=native_fit, step_fit=step_fit))


if __name__ == "__main__":
    main(*map(Path, sys.argv[2:5]))
