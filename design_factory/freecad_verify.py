"""Separate native reader and geometry acceptance, not producer success inference."""
import sys
sys.path.insert(0,sys.argv[1])
import FreeCAD as App
import Part

# FreeCAD initialization can alter names in __main__; bind worker imports afterward.
import sys
import json
import math
from pathlib import Path

from oracle import expect, approx, ABS_VOL, REL_VOL

def measured(shape):
    if not shape.isValid() or len(shape.Solids)!=1:
        raise ValueError("invalid single solid")
    b=shape.BoundBox
    return [b.XMin,b.YMin,b.ZMin,b.XMax,b.YMax,b.ZMax],shape.Volume

def check(item,expected):
    bb,vol=item
    target=math.prod(expected[i+3]-expected[i] for i in range(3))
    return approx(bb,expected) and math.isclose(vol,target,rel_tol=REL_VOL,abs_tol=ABS_VOL)

def native(doc,spec,edit):
    wanted=expect(spec,edit)
    doc.recompute()
    if len(doc.Objects)!=len(wanted):
        raise ValueError("unexpected native object count")
    observed={}
    for name,(dims,mat) in wanted.items():
        item=doc.getObject(name)
        if item is None or item.TypeId!="Part::Box" or item.MaterialLabel!=mat or item.Label!=name:
            raise ValueError("invalid parametric object metadata")
        xyz=measured(item.Shape)
        if not check(xyz,dims):
            raise ValueError("native geometry mismatch")
        observed[name]=xyz
    return observed

def step(path,spec,edit):
    compound=Part.Shape()
    compound.read(str(path))
    shapes=[measured(x) for x in compound.Solids]
    wanted=expect(spec,edit)
    if len(shapes)!=len(wanted):
        raise ValueError("unexpected STEP count")
    observed={}
    for name,(dims,_) in wanted.items():
        matches=[idx for idx,row in enumerate(shapes) if check(row,dims)]
        if len(matches)!=1:
            raise ValueError("STEP geometry mismatch")
        observed[name]=shapes.pop(matches[0])
    return observed

def verify(out,spec,scratch):
    original=out/"table.FCStd"
    doc=App.openDocument(str(original))
    before={"native":native(doc,spec,0),"step":step(out/"table.step",spec,0)}
    doc.Top.Length=spec["top_width"]+7
    doc.recompute()
    edited=scratch/"edit.FCStd"
    editstep=scratch/"edit.step"
    doc.saveAs(str(edited))
    Part.Compound([o.Shape for o in doc.Objects]).exportStep(str(editstep))
    App.closeDocument(doc.Name)
    doc=App.openDocument(str(edited))
    after={"native":native(doc,spec,7),"step":step(editstep,spec,7)}
    App.closeDocument(doc.Name)
    return {"tool_version":".".join(part for part in App.Version()[:3] if part),"before":before,"after":after,
            "checks":["native-reopened","step-reopened","five-valid-solids","dimensions-volume-placement",
                      "top-plus-7mm-recomputed","edited-native-reopened","edited-step-reopened"]}

if __name__=="__main__":
    r=verify(Path(sys.argv[2]),json.loads(Path(sys.argv[3]).read_text()),Path(sys.argv[4]))
    with (Path(sys.argv[4])/"validation.json").open("x",encoding="utf-8") as f:
        json.dump(r,f,sort_keys=True,allow_nan=False)
