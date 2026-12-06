"""Trusted additive FreeCAD worker for bounded woodworking joinery v5."""
import sys

sys.path.insert(0, sys.argv[1])
import FreeCAD as App
import Part

# Embedded FreeCAD may initialize its own Python context.
from pathlib import Path
from hashlib import sha256
import json
import os
import sys
import traceback

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from design_factory.contracts import bounded, json_load
from design_factory.joinery_build import property_value, single_solid, visible
from design_factory.joinery_contract import DIMS, VERSION
from design_factory.practical_emit import emit, local_point, local_vector
from design_factory.practical_oracle import evaluate, exchange
from design_factory.practical_tessellate import emit as emit_mesh

AXES = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}


def direction(axis):
    sign = -1 if axis.startswith("-") else 1
    return tuple(sign * d for d in AXES[axis[-1]])


def mm_vector(values):
    return App.Vector(*(v / 1000 for v in values))


def board_placement(row):
    axes = (App.Vector(*direction(name)) for name in row["axis_permutation"])
    return App.Placement(mm_vector(row["position_um"]), App.Rotation(*axes, "ZXY"))


def make_native_primitive(doc, group, name, label, primitive, row):
    kind = primitive["kind"]
    ob = doc.addObject({"box": "Part::Box", "cylinder": "Part::Cylinder", "cone": "Part::Cone"}[kind], name)
    group.addObject(ob)
    ob.Label = label
    if kind == "box":
        lo = local_point(row, primitive["bounds_um"][:3])
        hi = local_point(row, primitive["bounds_um"][3:])
        ob.Length, ob.Width, ob.Height = (abs(a - b) / 1000 for a, b in zip(lo, hi))
        position = [min(a, b) for a, b in zip(lo, hi)]
        rotation = App.Rotation()
    else:
        position = local_point(row, primitive["center_um"])
        target = local_vector(row, direction(primitive["axis"]))
        rotation = App.Rotation(App.Vector(0, 0, 1), App.Vector(*target))
        ob.Height = primitive["length_um"] / 1000
        if kind == "cylinder":
            ob.Radius = primitive["radius_um"] / 1000
        else:
            ob.Radius1 = primitive["radius_um"] / 1000
            ob.Radius2 = primitive["end_radius_um"] / 1000
        ob.Angle = 360
    ob.Placement = App.Placement(mm_vector(position), rotation)
    return ob


def annotate_cutter(obj, p):
    source = p["source"]
    props = {
        "PrimitiveId": p["id"], "FeatureId": p["feature_id"], "FeatureKind": source["kind"],
        "Face": source["face"], "ToolId": p["tool_id"], "PatternId": p["pattern_id"] or "",
        "EditGeometry": json.dumps(source, sort_keys=True, separators=(",", ":"), allow_nan=False),
    }
    for name, value in props.items():
        property_value(obj, name, value)


def native(out, raw, plan):
    doc = App.newDocument("PracticalJoineryAssembly")
    doc.Label = raw["label"]
    objects = []
    solids = {}
    try:
        for i, (pid, component) in enumerate(sorted(plan["components"].items()), 1):
            row, kind = component["row"], component["kind"]
            board = kind == "board"
            group = doc.addObject("App::Part", f"{'Board' if board else 'PinGroup'}{i:03d}")
            group.Label = f"{pid} container"
            props = {"PartId": pid, "MaterialId": row["material_id"], "ComponentKind": kind}
            if board:
                group.Placement = board_placement(row)
                props.update(GrainAxis=row["grain_axis"], AxisPermutation=",".join(row["axis_permutation"]),
                             StockDimensionsUm=",".join(str(row[key]) for key in DIMS))
            else:
                props["PinAxis"] = row["axis"]
            for key, value in props.items():
                property_value(group, key, value)
            basis = row if board else None
            stock = make_native_primitive(doc, group, f"{'Stock' if board else 'Pin'}{i:03d}",
                                          f"{pid} stock", component["solid"], basis)
            prior, cuts, cutters = stock, [], []
            for j, primitive in enumerate(component["cuts"], 1):
                mid = primitive["id"]
                cutter = make_native_primitive(doc, group, f"Cutter{i:03d}_{j:03d}",
                                               f"{pid} cutter {mid}", primitive, basis)
                annotate_cutter(cutter, primitive)
                feature = doc.addObject("Part::Cut", f"Cut{i:03d}_{j:03d}")
                group.addObject(feature)
                feature.Label = f"{pid} cut {mid}"
                feature.Base, feature.Tool, feature.Refine = prior, cutter, True
                prior = feature
                cutters.append(cutter)
                cuts.append(feature)
            prior.Label = pid
            objects.append((pid, group, stock, cutters, cuts, prior))
        doc.recompute()
        for pid, group, stock, cutters, cuts, final in objects:
            visible(group, True)
            visible(group.Origin, False)
            for child in group.Origin.OriginFeatures:
                visible(child, False)
            for ob in (stock, *cutters, *cuts):
                shape = single_solid(ob.Shape, ob.Name)
                visible(ob, ob == final)
                if ob == final:
                    solid = shape.copy()
                    solid.Placement = group.Placement.multiply(solid.Placement)
                    solids[pid] = solid
        doc.saveAs(str(out / "assembly.FCStd"))
        Part.Compound(list(solids.values())).exportStep(str(out / "assembly.step"))
        return solids
    finally:
        App.closeDocument(doc.Name)


def main(out, concept):
    version = ".".join(filter(None, App.Version()[:3]))
    if version != VERSION:
        print(f"UNSUPPORTED_NATIVE_VERSION: {version}", flush=True)
        raise SystemExit(64)
    if not out.is_dir() or any(out.iterdir()):
        raise ValueError("practical FreeCAD output directory must be empty")
    concept_bytes = bounded(concept, 65536)
    spec = json_load(concept, 65536)
    approved = sha256(concept_bytes).hexdigest()
    plan = evaluate(spec)
    solids = native(out, spec, plan)
    for role, data in exchange(plan, approved).items():
        with (out / (role + ".json")).open("xb") as stream:
            stream.write(data)
    with (out / "practical-mesh.json").open("xb") as stream:
        stream.write(emit_mesh(solids, plan, approved))
    emit(out, spec, plan)
    print(f"FreeCAD practical joinery producer {version}")


if __name__ == "__main__":
    try:
        main(Path(sys.argv[2]), Path(sys.argv[3]))
    except Exception:
        os.write(2, traceback.format_exc().encode("utf-8"))
        raise
