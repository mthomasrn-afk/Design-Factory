"""Trusted native producer. Inputs are one validated scalar spec, never macros."""
import sys
sys.path.insert(0,sys.argv[1])
import FreeCAD as App
import Part

# FreeCAD initialization can alter names in __main__; bind worker imports afterward.
import sys
from pathlib import Path
import csv
import json
import os
import traceback

sys.path.insert(0,str(Path(__file__).resolve().parent))
from drawings import supporting_drawings

def main(out,spec):
    w,d,t,l,h,i=(spec[k] for k in ("top_width","top_depth","top_thickness","leg_width","leg_height","inset"))
    geometry=[("Top",(w,d,t),(0,0,h),spec["top_material"])]
    for idx,(x,y) in enumerate(((i,i),(w-i-l,i),(i,d-i-l),(w-i-l,d-i-l)),1):
        geometry.append((f"Leg{idx}",(l,l,h),(x,y,0),spec["leg_material"]))
    doc=App.newDocument("Table")
    mesh=[]
    solids=[]
    for partid,dims,origin,material in geometry:
        box=doc.addObject("Part::Box",partid)
        box.Label=partid
        box.Length,box.Width,box.Height=dims
        box.Placement.Base=App.Vector(*origin)
        box.addProperty("App::PropertyString","MaterialLabel","Design")
        box.MaterialLabel=material
    doc.recompute()
    for partid,dims,origin,material in geometry:
        shape=doc.getObject(partid).Shape
        solids.append(shape)
        verts,faces=shape.tessellate(.08)
        ids={}
        remap=[]
        for p in verts:
            v=tuple(round(q,8) for q in (p.x,p.y,p.z))
            remap.append(ids.setdefault(v,len(ids)))
        mesh.append({"id":partid,"material":material,"vertices":list(ids),
                     "triangles":[[remap[n] for n in tri] for tri in faces]})
    doc.saveAs(str(out/"table.FCStd"))
    Part.Compound(solids).exportStep(str(out/"table.step"))
    with (out/"mesh.json").open("w",encoding="utf8",newline="\n") as f:
        json.dump({"schema_version":1,"unit":"mm","axes":"right-handed z-up","parts":mesh},
                  f,sort_keys=True,separators=(",",":"))
        f.write("\n")
    with (out/"bom.csv").open("w",newline="",encoding="utf8") as f:
        wr=csv.writer(f,lineterminator="\n")
        wr.writerow(["id","quantity","x_mm","y_mm","z_mm","material"])
        wr.writerows((name,1,*dims,mat) for name,dims,_,mat in geometry)
    supporting_drawings(out,spec,geometry)
    App.closeDocument(doc.Name)
    print("FreeCAD producer", ".".join(part for part in App.Version()[:3] if part))

if __name__=="__main__":
    try:
        main(Path(sys.argv[2]),json.loads(Path(sys.argv[3]).read_text()))
    except Exception:
        os.write(2,traceback.format_exc().encode())
        raise
