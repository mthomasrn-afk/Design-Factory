"""Independent native/STEP validation of bounded stock parts; no producer imports."""
import sys
sys.path.insert(0, sys.argv[1])
import FreeCAD as App
import Part

# FreeCAD initialization can alter names in __main__; bind imports afterward.
from copy import deepcopy
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from oracle import ABS_VOL, REL_VOL, approx

AXES = "xyz"
DIMENSIONS = ("stock_length_mm", "stock_width_mm", "stock_thickness_mm")
MAX_EXTENT = 8192


def expectation(spec):
    """Read dimensions from the original concept, not from mesh or producer data."""
    expected = {}
    for part in spec["parts"]:
        origin = tuple(part["position_mm"])
        basis = tuple(AXES.index(axis) for axis in part["axis_permutation"])
        local = tuple(part[dim] for dim in DIMENSIONS)
        world = [0, 0, 0]
        for local_axis, world_axis in enumerate(basis):
            world[world_axis] = local[local_axis]
        bounds = origin + tuple(o + d for o, d in zip(origin, world))
        expected[part["part_id"]] = {
            "origin": origin,
            "basis": basis,
            "dimensions": local,
            "bounds": bounds,
            "volume_mm3": math.prod(local),
            "material": part["material_id"],
            "grain": part["grain_axis"],
            "permutation": ",".join(part["axis_permutation"]),
        }
    return expected


def measured(shape):
    if (shape.ShapeType != "Solid" or not shape.isValid() or len(shape.Solids) != 1
            or len(shape.Faces) != 6 or len(shape.Edges) != 12 or len(shape.Vertexes) != 8):
        raise ValueError("stock shape not a single valid box")
    bb = shape.BoundBox
    bounds = (bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax)
    points = [vec(v.Point) for v in shape.Vertexes]
    return bounds, float(shape.Volume), points


def vec(vector):
    return (float(vector.x), float(vector.y), float(vector.z))


def matches(observed, expected):
    bounds, volume, points = observed
    want = expected["bounds"]
    if (not approx(bounds, want)
            or not math.isclose(volume, expected["volume_mm3"], rel_tol=REL_VOL, abs_tol=ABS_VOL)):
        return False
    remaining = [(x, y, z) for x in (want[0], want[3])
                 for y in (want[1], want[4]) for z in (want[2], want[5])]
    for point in points:
        hit = [i for i, target in enumerate(remaining) if approx(point, target)]
        if len(hit) != 1:
            return False
        remaining.pop(hit[0])
    return not remaining


def observed_stats(measurement):
    bounds, volume, _ = measurement
    return {"bounds_mm": bounds, "volume_mm3": volume}


def native(doc, expected):
    doc.recompute()
    if len(doc.Objects) != len(expected):
        raise ValueError("stock native object count mismatch")
    observed = {}
    for box in doc.Objects:
        label = box.Label
        if box.TypeId != "Part::Box" or label in observed or label not in expected:
            raise ValueError("stock native object type or identity mismatch")
        want = expected[label]
        if ((box.MaterialLabel, box.GrainAxis, box.AxisPermutation)
                != (want["material"], want["grain"], want["permutation"])):
            raise ValueError("stock native metadata mismatch")
        dims = (box.Length.Value, box.Width.Value, box.Height.Value)
        if not approx(dims, want["dimensions"]) or not approx(vec(box.Placement.Base), want["origin"]):
            raise ValueError("stock native editable dimensions or placement mismatch")
        for local, world in enumerate(want["basis"]):
            src = tuple(float(j == local) for j in range(3))
            dst = tuple(float(j == world) for j in range(3))
            if not approx(vec(box.Placement.Rotation.multVec(App.Vector(*src))), dst):
                raise ValueError("stock native orientation mismatch")
        item = measured(box.Shape)
        if not matches(item, want):
            raise ValueError("stock native solid geometry mismatch")
        observed[label] = observed_stats(item)
    return observed


def solid_leaves(shape, count, depth=0):
    """Reject free non-solid topology; accept only solid leaves in compound(s)."""
    if depth > 16:
        raise ValueError("STEP nesting exceeds verifier bound")
    if shape.ShapeType == "Compound":
        if not shape.isValid():
            raise ValueError("invalid STEP compound")
        for child in shape.childShapes():
            yield from solid_leaves(child, count, depth + 1)
    elif shape.ShapeType == "Solid":
        count[0] += 1
        if count[0] > 16:
            raise ValueError("STEP solid count exceeds verifier bound")
        yield shape
    else:
        raise ValueError("unexpected non-solid STEP geometry")


def step(p, expected):
    compound = Part.Shape()
    compound.read(str(p))
    remaining = [measured(shape) for shape in solid_leaves(compound, [0])]
    if len(remaining) != len(expected):
        raise ValueError("stock STEP solid count mismatch")
    observed = {}
    for part_id, want in expected.items():
        hits = [i for i, shape in enumerate(remaining) if matches(shape, want)]
        if len(hits) != 1:
            raise ValueError("stock STEP geometry/placement does not match uniquely")
        observed[part_id] = observed_stats(remaining.pop(hits[0]))
    return observed


def safe_geometry(expected):
    stack = [entry["bounds"] for entry in expected.values()]
    for i, a in enumerate(stack):
        if min(a[:3]) < 0 or max(a[3:]) > MAX_EXTENT:
            return False
        if any(all(min(a[k+3], b[k+3]) > max(a[k], b[k]) for k in range(3)) for b in stack[:i]):
            return False
    return True


def scoped_reposition(spec, preferred_ids, axes):
    for idx in preferred_ids:
        for axis in axes:
            for delta in (1, -1):
                edited = deepcopy(spec)
                edited["parts"][idx]["position_mm"][axis] += delta
                if safe_geometry(expectation(edited)):
                    part = edited["parts"][idx]
                    return edited, part["part_id"], "position_mm", axis, delta
    raise ValueError("no valid controlled stock reposition")


def edit_dimension(spec):
    candidates = [(p[key], p["part_id"], local, i)
                  for i, p in enumerate(spec["parts"]) for local, key in enumerate(DIMENSIONS)
                  if p[key] > 1]
    if candidates:
        _, part_id, local, idx = min(candidates)
        edited = deepcopy(spec)
        key = DIMENSIONS[local]
        edited["parts"][idx][key] -= 1
        if not safe_geometry(expectation(edited)):
            raise ValueError("controlled dimension edit exceeded stock geometry bounds")
        return edited, part_id, key, local, -1
    ids = sorted(range(len(spec["parts"])), key=lambda i: spec["parts"][i]["part_id"])
    return scoped_reposition(spec, ids, (2, 1, 0))


def verify_edited(original, scratch, edit, before, case):
    modified, part_id, field, axis, delta = edit
    doc = App.openDocument(str(original))
    try:
        box = next(o for o in doc.Objects if o.Label == part_id)
        if field == "position_mm":
            origin = list(vec(box.Placement.Base))
            origin[axis] += delta
            p = box.Placement
            p.Base = App.Vector(*origin)
            box.Placement = p
        else:
            prop = ("Length", "Width", "Height")[axis]
            setattr(box, prop, getattr(box, prop).Value + delta)
        doc.recompute()
        edited, exported = scratch / (case + ".FCStd"), scratch / (case + ".step")
        doc.saveAs(str(edited))
        Part.Compound([o.Shape for o in doc.Objects]).exportStep(str(exported))
    finally:
        App.closeDocument(doc.Name)
    doc = App.openDocument(str(edited))
    try:
        wanted = expectation(modified)
        after = {"native": native(doc, wanted), "step": step(exported, wanted)}
    finally:
        App.closeDocument(doc.Name)
    for channel, items in after.items():
        changes = set()
        for label, item in items.items():
            old = before[channel][label]
            if (not approx(item["bounds_mm"], old["bounds_mm"])
                    or not math.isclose(item["volume_mm3"], old["volume_mm3"],
                                        abs_tol=ABS_VOL, rel_tol=REL_VOL)):
                changes.add(label)
        if changes != {part_id}:
            raise ValueError("controlled edit changed unexpected stock geometry")
    return {"part_id": part_id, "field": field, "axis": axis, "delta_mm": delta, "after": after}


def verify(artifacts, spec, scratch):
    wanted = expectation(spec)
    if not safe_geometry(wanted):
        raise ValueError("oracle found overlapping or out-of-bounds stock")
    original = artifacts / "assembly.FCStd"
    doc = App.openDocument(str(original))
    try:
        before = {"native": native(doc, wanted), "step": step(artifacts / "assembly.step", wanted)}
    finally:
        App.closeDocument(doc.Name)
    checks = ["stock-native-reopened", "stock-step-reopened", "stock-native-parametric-ids",
              "stock-native-orientation-dimensions-material-grain", "stock-valid-boxes",
              "stock-step-one-to-one-geometric-match"]
    with TemporaryDirectory(prefix="stock-edit-", dir=scratch) as tmp:
        edit = edit_dimension(spec)
        volume_edit = verify_edited(original, Path(tmp), edit, before, "parametric")
        checks += ["stock-unit-reposition-recomputed" if edit[2] == "position_mm"
                   else "stock-single-dimension-recomputed",
                   "stock-edited-native-reopened", "stock-edited-step-reopened", "stock-other-parts-unchanged"]
        shelf = [i for i, part in enumerate(spec["parts"]) if part["part_id"].lower() == "shelf"]
        shelf_edit = None
        if shelf:
            try:
                proposal = scoped_reposition(spec, shelf, (2,))
            except ValueError:
                pass  # Other valid assemblies may name a non-repositionable board "shelf".
            else:
                shelf_edit = verify_edited(original, Path(tmp), proposal, before, "shelf")
                checks += ["stock-shelf-z-reposition-recomputed-and-reopened"]
    return {"tool_version": ".".join(p for p in App.Version()[:3] if p),
            "before": before, "controlled_edit": volume_edit, "shelf_reposition": shelf_edit,
            "checks": checks}


if __name__ == "__main__":
    r = verify(Path(sys.argv[2]), json.loads(Path(sys.argv[3]).read_text()), Path(sys.argv[4]))
    with (Path(sys.argv[4]) / "validation.json").open("x", encoding="utf-8") as f:
        json.dump(r, f, sort_keys=True, allow_nan=False)
