"""Generate/replay standalone closed stage-3 measurement Draft 2020-12 schemas."""
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from schema_units import (B, C, E, I, META, N, NAME, POINTER, POLICY, PROFILE,
                          S, SCOPES, SHA, arr, artifact, inventory, obj, one, optional)
from design_factory.units.angled_ingress import DOVETAIL, ENDS, FRAME, LIMIT, OP, STOCK, VERTEX
from design_factory.units.angled_presentation import CAPS, DOC_FILES
from design_factory.units.ingress import LENGTH_TEXT

TYPE_STRING={"type":"string","maxLength":64,"pattern":LENGTH_TEXT}
PART={"type":"string","pattern":"^[a-z][a-z0-9_-]{0,31}$"}
LABEL={"type":"string","pattern":"^[a-zA-Z0-9][a-zA-Z0-9 ._-]{0,47}$"}
RATIO=obj(numerator={"type":"string","pattern":r"^-?(0|[1-9][0-9]{0,383})$"},
          denominator={"type":"string","pattern":r"^[1-9][0-9]{0,383}$"})
TOKEN={"type":"string","pattern":r"^[a-zA-Z0-9/_.:+ -]{1,192}$"}
INTERVAL=obj(lo=RATIO,hi=RATIO,method=TOKEN,source=TOKEN)
HEAD=dict(schema_version=C(2),request_id=NAME,target_operation=C(OP),target_task_schema_version=C(7))
UNITS=E("um","um2","um3","deg")
QTY=E("length","area","volume","angle")
SOURCES=E("um","mm","cm","m","in","ft","ft-in")
MAXERR=obj(**dict.fromkeys(QTY["enum"],RATIO))


def measured(rule):
    _,_,_,lo,hi,n=rule
    # This is external input before approved grid policy, not a canonical concept.
    item=one(I(lo,hi),TYPE_STRING)
    return arr(item,n,n) if n else item


def dimension_fields(rules):
    return {name:measured(rule) for name,rule in rules.items()}


def concept():
    root=dict(schema_version=C(1),unit=C("um"),coordinate_frame=C("right-handed z-up"),label=LABEL)
    frame_common=dict(**dimension_fields(FRAME),material_id=PART)
    regular=obj(**frame_common,form=C("regular"),sides=E(3,4,6,8),
                outer_side_um=measured(("length","um",10,20000,LIMIT,0)),first_edge_direction=C("+X"))
    explicit=obj(**frame_common,form=C("explicit_convex"),vertices_um=arr(measured(VERTEX),3,12))
    trimmed=obj(**dimension_fields(ENDS))
    board=obj(part_id=PART,material_id=PART,**dimension_fields(STOCK),grain_axis=E("x","y","z"),
              axis_permutation=E(["x","y","z"],["y","z","x"],["z","x","y"],["y","-x","z"]),
              cut_family=E("miter","bevel"),ends=obj(min=trimmed,max=trimmed))
    d=obj(**dict.fromkeys(("tail_part_id","pin_part_id","tail_material_id","pin_material_id"),PART),
          **dimension_fields(DOVETAIL),tail_count=I(1,8),slope_numerator=I(1,LIMIT),slope_denominator=I(1,LIMIT))
    return one(obj(**root,kind=C("polygon_frame"),specification=one(regular,explicit)),
               obj(**root,kind=C("straight_stock"),specification=obj(parts=arr(board,1,16))),
               obj(**root,kind=C("through_dovetail"),specification=d))


def inputs(sizes=False):
    return inventory(CAPS,[obj(role=C(r),path=NAME,sha256=SHA,**({"size":I(1,cap)} if sizes else {}))
                           for r,cap in CAPS.items()])


def receipt(cmd,keys):
    stable=dict(command=C(cmd),scope=C(SCOPES[cmd]),processes=C([]))
    good=obj(**HEAD,**stable,request_sha256=SHA,request_size=I(1,256<<10),status=C("success"),code=C("OK"),**keys)
    bad=obj(**stable,schema_version=C(2),request_id=one(NAME,N),request_sha256=one(SHA,N),
            request_size=one(I(1,256<<10),N),target_operation=E(OP,None),target_task_schema_version=E(7,None),
            status=E("invalid_input","unsupported","failed","timeout","blocked"),code=S(1,96),artifacts=C([]))
    return one(good,optional(bad,{"field_path":POINTER,"underlying_code":S(1,96)}))


def generate():
    rec=obj(path=POINTER,quantity=C("length"),source_value=S(1,64),source_unit=SOURCES,exact=RATIO,grid=C(10),
            normalized=I(-LIMIT,LIMIT),normalized_unit=C("um"),error=RATIO,absolute_error=RATIO,rounded=B)
    measurements=obj(rounding=POLICY,records=arr(rec,1,4096,True),count=I(1,4096),rounded_count=I(0,4096),max_error_um=RATIO)
    normalized=artifact("concept",".json",65536)
    files=sorted(DOC_FILES)
    parts=[(Path(f).stem,Path(f).suffix) for f in files]
    docs=inventory([n for n,_ in parts],[artifact(n,s) for n,s in parts])
    view=obj(suffix=S(1,32),unit=E("deg","mm","cm","m","in","in2","mm2","cm2","m2","in3","mm3","cm3","m3"),
             text=S(1,2000),displayed=RATIO,error=RATIO,absolute_error=RATIO,max_absolute_error=RATIO,
             approximate=B,warnings=arr(E("nonzero-before-rounding","tight-display"),0,2,True))
    record=obj(path=POINTER,quantity=QTY,source_unit=UNITS,source_pointer=POINTER,
               canonical=one(RATIO,INTERVAL),displays=arr(view,1,2))
    return {
        "measurement-normalize-request-v2":obj(**HEAD,rounding=POLICY,concept=concept()),
        "measurement-normalization-receipt-v2":receipt("normalize",dict(artifacts=arr(normalized,1,1),
            concept=normalized,measurements=measurements)),
        "measurement-present-request-v2":obj(**HEAD,profile=PROFILE,inputs=inputs()),
        "measurement-presentation-receipt-v2":receipt("present",dict(artifacts=docs,profile=PROFILE,inputs=inputs(True),
            concept_sha256=SHA,cad_manifest_sha256=SHA,measurements=obj(count=I(1,4096),max_display_error=MAXERR))),
        "measurement-display-ledger-v2":obj(schema_version=C(2),profile=PROFILE,records=arr(record,1,4096,True),
            count=I(1,4096),max_display_error=MAXERR),
    }


if __name__=="__main__":
    for name,data in generate().items():
        target=ROOT/"schemas"/(name+".schema.json")
        bytes_=(json.dumps({**META,**data},sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()
        if sys.argv[1:]==["--write"]:
            target.write_bytes(bytes_)
        elif sys.argv[1:] or target.read_bytes()!=bytes_:
            raise SystemExit("schema drift: "+name)
