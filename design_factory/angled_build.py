"""FreeCAD native producer for straight woodworking with editable profiles."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path[:0] = [sys.argv[1], str(Path(__file__).resolve().parents[1])]

import FreeCAD as App
import Part
import Sketcher  # noqa: F401 -- register the native sketch document type
from pathlib import Path
import sys

from hashlib import sha256

from design_factory.angled_oracle import derive
from design_factory.contracts import bounded, json_load
from design_factory.joinery_build import property_value, single_solid, visible

VERSION = "26.3.0"


def _vec(values, divisor=1):
    return App.Vector(*(float(x) / divisor for x in values))


def _basis(i):
    return _vec([int(k == i) for k in range(3)])


def part_placement(part):
    return App.Placement(_vec(part["origin"], 1000),
                         App.Rotation(*map(_vec, part["axes"]), "ZXY"))


def sketch_geometry(profile, cut):
    axis = cut["axis"]
    u, v = (_basis(k) for k in range(3) if k != axis)
    profile.Placement = App.Placement(_basis(axis) * (float(cut["start"]) / 1000),
                                      App.Rotation(u, v, u.cross(v), "ZXY"))
    points = [_vec((*xy, 0), 1000) for xy in cut["profile"]]
    profile.addGeometry([Part.LineSegment(a, b)
                         for a, b in zip(points, points[1:] + points[:1])], False)
    for i in range(len(points)):
        profile.addConstraint(Sketcher.Constraint("Coincident", i, 2, (i + 1) % len(points), 1))


def primitive_ids(part, index):
    return [(f"{index:03d}_{j:03d}", cut) for j, cut in enumerate(part["cuts"], 1)]


def add_part(doc, part, i):
    pid = part["id"]
    group = doc.addObject("App::Part", f"Board{i:03d}")
    group.Label = f"{pid} container"
    group.Placement = part_placement(part)
    for name, value in (("PartId", pid), ("MaterialId", part["material"]),
                        ("GrainAxis", part["grain"])):
        property_value(group, name, value)
    stock = doc.addObject("Part::Box", f"Stock{i:03d}")
    group.addObject(stock)
    stock.Label = f"{pid} stock"
    stock.Length, stock.Width, stock.Height = (float(q) / 1000 for q in part["size"])
    prior = stock
    children = [stock]
    for suffix, cut in primitive_ids(part, i):
        fid = cut["id"]
        profile = doc.addObject("Sketcher::SketchObject", "Profile" + suffix)
        group.addObject(profile)
        profile.Label = f"{pid} profile {fid}"
        property_value(profile, "FeatureId", fid)
        sketch_geometry(profile, cut)
        cutter = doc.addObject("Part::Extrusion", "Cutter" + suffix)
        group.addObject(cutter)
        cutter.Label = f"{pid} cutter {fid}"
        property_value(cutter, "FeatureId", fid)
        cutter.Base = profile
        cutter.DirMode = "Custom"
        cutter.Dir = _basis(cut["axis"])
        cutter.LengthFwd = float(cut["depth"]) / 1000
        cutter.Solid = True
        cutter.Symmetric = False
        feature = doc.addObject("Part::Cut", "Cut" + suffix)
        group.addObject(feature)
        feature.Label = f"{pid} cut {fid}"
        property_value(feature, "FeatureId", fid)
        feature.Base, feature.Tool, feature.Refine = prior, cutter, True
        prior = feature
        children.extend((profile, cutter, feature))
    prior.Label = pid
    return group, children, prior


def native(out, concept, plan):
    doc = App.newDocument("AngledWoodworkingAssembly")
    doc.Label = concept["label"]
    try:
        parts = sorted(plan["parts"], key=lambda p: p["id"])
        rows = [(p, *add_part(doc, p, i)) for i, p in enumerate(parts, 1)]
        doc.recompute()
        solids = {}
        for part, group, children, final in rows:
            visible(group, True)
            visible(group.Origin, False)
            for child in group.Origin.OriginFeatures:
                visible(child, False)
            for ob in children:
                if ob.TypeId == "Sketcher::SketchObject":
                    if len(ob.Shape.Wires) != 1 or not ob.Shape.Wires[0].isClosed():
                        raise ValueError(f"native editable profile is not closed: {ob.Name}")
                else:
                    single_solid(ob.Shape, ob.Name)
                visible(ob, ob == final)
            solid = single_solid(final.Shape, final.Name).copy()
            solid.Placement = group.Placement.multiply(solid.Placement)
            solids[part["id"]] = solid
        doc.saveAs(str(out / "assembly.FCStd"))
        Part.Compound(list(solids.values())).exportStep(str(out / "assembly.step"))
        return solids
    finally:
        App.closeDocument(doc.Name)


def mesh_from_committed_native(out, plan, approved):
    from design_factory.angled_tessellate import emit
    doc = App.openDocument(str(out / "assembly.FCStd"))
    try:
        solids = {}
        for i, member in enumerate(sorted(plan["parts"], key=lambda p: p["id"]), 1):
            n = len(member["cuts"])
            ob = doc.getObject(f"Cut{i:03d}_{n:03d}" if n else f"Stock{i:03d}")
            group = doc.getObject(f"Board{i:03d}")
            native_shape = single_solid(ob.Shape, ob.Name).copy()
            native_shape.Placement = group.Placement.multiply(native_shape.Placement)
            solids[member["id"]] = native_shape
        return emit(solids, plan, approved)
    finally:
        App.closeDocument(doc.Name)


def main(out, concept):
    version = ".".join(filter(None, App.Version()[:3]))
    if version != VERSION:
        print(f"UNSUPPORTED_NATIVE_VERSION: {version}", flush=True)
        raise SystemExit(64)
    if not out.is_dir() or any(out.iterdir()):
        raise ValueError("angled FreeCAD output directory must be empty")
    source = json_load(concept, 65536)
    approved = sha256(bounded(concept, 65536)).hexdigest()
    plan = derive(source)
    native(out, source, plan)
    with (out / "angled-mesh.json").open("xb") as f:
        f.write(mesh_from_committed_native(out, plan, approved))


if __name__ == "__main__":
    main(Path(sys.argv[2]), Path(sys.argv[3]))
