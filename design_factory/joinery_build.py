"""Trusted native producer for the bounded B-03 joinery route."""
import sys

sys.path.insert(0, sys.argv[1])
import FreeCAD as App
import Part

# Bind names after FreeCAD initializes the embedded runtime.
import hashlib
import json
import os
from pathlib import Path
import sys
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from design_factory.joinery_contract import DIMS, VERSION
from design_factory.joinery_emit import board_cut, emit

XYZ = {"x":(1,0,0), "y":(0,1,0), "z":(0,0,1)}


def placement(row):
    rotation = App.Rotation(*(App.Vector(*XYZ[a]) for a in row["axis_permutation"]), "ZXY")
    return App.Placement(App.Vector(*(v/1000 for v in row["position_um"])), rotation)


def property_value(obj, name, val):
    kind = "App::PropertyInteger" if type(val) is int else "App::PropertyString"
    obj.addProperty(kind, name, "Joinery")
    setattr(obj, name, val)


def box(doc, group, name, label, lower, upper):
    ob = doc.addObject("Part::Box", name)
    group.addObject(ob)
    ob.Label = label
    ob.Length, ob.Width, ob.Height = ((b-a)/1000 for a,b in zip(lower, upper))
    ob.Placement = App.Placement(App.Vector(*(v/1000 for v in lower)), App.Rotation())
    return ob


def visible(obj, state):
    # In headless FreeCAD DocumentObject.Visibility is serialized model state.
    if "Visibility" in obj.PropertiesList:
        obj.Visibility = state
    elif obj.ViewObject is not None:
        obj.ViewObject.Visibility = state
    else:
        raise ValueError("FreeCAD host cannot persist object visibility")


def single_solid(shape, name):
    if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
        raise ValueError(f"expected a valid single solid for {name}")
    if shape.ShapeType == "Solid":
        return shape
    # OCC can retain a one-leaf top-level compound after a built-in boolean.
    children = shape.childShapes()
    if shape.ShapeType != "Compound" or len(children) != 1 or children[0].ShapeType != "Solid":
        raise ValueError(f"unexpected non-solid geometry for {name}")
    return children[0]


def native(out, spec):
    doc = App.newDocument("JoineryAssembly")
    doc.Label = spec["label"]
    objects, solids = [], []
    try:
        for i, row in enumerate(sorted(spec["parts"],key=lambda p:p["part_id"]),1):
            pid = row["part_id"]
            group = doc.addObject("App::Part", f"Board{i:03}")
            group.Label = f"{pid} container"
            group.Placement = placement(row)
            dims = tuple(row[k] for k in DIMS)
            for key,val in (("PartId",pid),("MaterialId",row["material_id"]),
                            ("GrainAxis",row["grain_axis"]),("AxisPermutation","".join(row["axis_permutation"])),
                            ("StockDimensionsUm",",".join(map(str,dims)))):
                property_value(group,key,val)
            stock = box(doc,group,f"Stock{i:03}",f"{pid} stock",(0,0,0),dims)
            prior, tools, stages = stock, [], []
            for j, feat in enumerate(sorted(row["features"],key=lambda f:f["feature_id"]),1):
                fid = feat["feature_id"]
                cutter = box(doc,group,f"Cutter{i:03}_{j:03}",f"{pid} cutter {fid}",*board_cut(row,feat))
                for key,col in (("FeatureId","feature_id"),("FeatureKind","kind"),("Face","face"),
                                ("RunAxis","run_axis"),("ToolId","tool_id"),("CrossStartUm","cross_start_um"),
                                ("WidthUm","width_um"),("DepthUm","depth_um")):
                    property_value(cutter,key,feat[col])
                cut = doc.addObject("Part::Cut", f"Cut{i:03}_{j:03}")
                group.addObject(cut)
                cut.Label = f"{pid} cut {fid}"
                cut.Base, cut.Tool, cut.Refine = prior, cutter, True
                prior = cut
                tools.append(cutter)
                stages.append(cut)
            prior.Label = pid
            objects.append((group,stock,tools,stages,prior))
        doc.recompute()
        for group, stock, tools, stages, last in objects:
            visible(group,True)
            visible(group.Origin,False)
            for child in group.Origin.OriginFeatures:
                visible(child,False)
            for ob in (stock,*tools,*stages):
                shape = single_solid(ob.Shape,ob.Name)
                visible(ob,ob == last)
                if ob == last:
                    final = shape.copy()
            final.Placement = group.Placement.multiply(final.Placement)
            solids.append(final)
        doc.saveAs(str(out/"assembly.FCStd"))
        Part.Compound(solids).exportStep(str(out/"assembly.step"))
    finally:
        App.closeDocument(doc.Name)


def main(out, approved):
    version = ".".join(filter(None, App.Version()[:3]))
    if version != VERSION:
        print(f"UNSUPPORTED_NATIVE_VERSION: {version}", flush=True)
        raise SystemExit(64)
    content = approved.read_bytes()
    spec = json.loads(content)
    native(out,spec)
    emit(out,spec,hashlib.sha256(content).hexdigest())
    print(f"FreeCAD joinery producer {version}")


if __name__ == "__main__":
    try:
        main(Path(sys.argv[2]), Path(sys.argv[3]))
    except Exception:
        os.write(2, traceback.format_exc().encode("utf-8"))
        raise
