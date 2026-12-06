"""Regenerate only B-03 schemas (draft 2020-12); runtime is authoritative."""
from pathlib import Path
import copy
import json
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from design_factory.joinery_contract import CHECKS, DIMS, ROLES, LIMITS, OP, VERSION, FRAME, CAPS

def obj(**fields):
    return {"type":"object","properties":fields,"required":list(fields),"additionalProperties":False}

def arr(item,lo,hi,**kw):
    return dict(type="array",items=item,minItems=lo,maxItems=hi,**kw)

def enum(*values): return {"enum":list(values)}
def const(v): return {"const":v}
def integer(a,b): return dict(type="integer",minimum=a,maximum=b)
def um(a,b): return dict(integer(a,b),multipleOf=10)
def number(a,b): return dict(type="number",minimum=a,maximum=b)
def string(pattern): return dict(type="string",pattern=pattern)
sha=string("^[0-9a-f]{64}$")
idtype=string("^[a-z][a-z0-9_-]{0,31}$")
volume=string("^(0|[1-9][0-9]*)$")
taskid=string("^[a-z0-9](?:[a-z0-9_.-]{0,62}[a-z0-9_-])?$")
span=um(1000,4096000)
position=arr(um(0,4096000),3,3)
globalpos=arr(um(0,8192000),3,3)
bounds=arr(um(0,8192000),6,6)
feature=obj(feature_id=idtype,kind=enum("dado","rabbet"),face=enum("t_min","t_max"),run_axis=enum("l","w"),
            cross_start_um=um(0,4096000),width_um=span,depth_um=span,tool_id=idtype)
part=obj(part_id=idtype,material_id=idtype,**{k:span for k in DIMS},grain_axis=enum("x","y","z"),
         position_um=position,axis_permutation=enum(*[list(s) for s in ("xyz","yzx","zxy")]),
         features=arr(feature,0,8))
tool=obj(tool_id=idtype,kind=enum("straight_router_bit","dado_stack"),cut_width_um=span,max_depth_um=span)
joint=obj(joint_id=idtype,host_id=idtype,feature_id=idtype,guest_id=idtype,
          **{k:um(0,2000) for k in ("side_clearance_low_um","side_clearance_high_um","bottom_clearance_um")})
wall=obj(present={"type":"boolean"},gap_um=um(0,2000),contact_area_um2=integer(0,8192000**2))
walls=obj(low=wall,high=wall,bottom=wall)
pairid=arr(idtype,2,2,uniqueItems=True)
header=dict(schema_version=const(1),unit=const("um"),coordinate_frame=const(FRAME))
concept=obj(**header,label=string("^[a-zA-Z0-9][a-zA-Z0-9 ._-]{0,47}$"),
            parts=arr(part,2,16),tools=arr(tool,1,8),joints=arr(joint,1,32))
envelope=obj(schema_version=const(3),task_id=taskid,operation=const(OP),concept_sha256=sha,
             parameters=obj(unit=const("um")),inputs=arr(obj(role=const("concept"),path=taskid,sha256=sha),1,1),
             outputs=arr(enum(*ROLES),9,9,uniqueItems=True),
             limits=obj(**{k:integer(*lohi) for k,lohi in LIMITS.items()}))
moved=obj(**part["properties"],stock_bounds_um=bounds,finished_bounds_um=bounds,
          stock_volume_um3=volume,removed_volume_um3=volume,finished_volume_um3=volume)
moved["properties"]["features"]=arr(obj(**feature["properties"],local_cut_bounds_um=bounds,removed_volume_um3=volume),0,8)
def exchange(**properties):
    return obj(**header,concept_sha256=sha,**properties)
metadata=exchange(parts=arr(moved,2,16),tools=arr(tool,1,8))
mesh=exchange(parts=arr(obj(part_id=idtype,vertices_um=arr(globalpos,8,CAPS["vertices"],uniqueItems=True),
                            triangles=arr(arr(integer(0,CAPS["vertices"]-1),3,3,uniqueItems=True),12,CAPS["triangles"],uniqueItems=True)),2,16))
pair=obj(part_ids=pairid,raw_overlap_volume_um3=volume,finished_intersection_volume_um3=const("0"),
         finished_face_contact_area_um2=integer(0,6*8192000**2))
fit=exchange(joints=arr(obj(**joint["properties"],engagement_bounds_local_um=bounds,penetration_um=span,
                            engaged_run_um=span,run_overhang_low_um=um(0,8192000),run_overhang_high_um=um(0,8192000),
                            raw_overlap_volume_um3=volume,finished_intersection_volume_um3=const("0"),
                            walls=walls),1,32),pairs=arr(pair,1,120))
result1=json.loads((ROOT/"schemas/result-v1.schema.json").read_text())
process=result1["properties"]["processes"]["items"]
artifact_rows=[obj(role=const(r),path=const(n),media_type=const(mt),unit=const(u),
                   sha256=sha,size=integer(1,64<<20)) for r,(n,mt,u) in ROLES.items()]
base=dict(schema_version=const(3),task_id=taskid,operation=const(OP),task_sha256=sha,
          inputs=arr(obj(role=const("concept"),path=taskid,sha256=sha,size=integer(1,65536)),0,1),
          processes=arr(process,0,2))
measurement=obj(bounds_mm=arr(number(-.001,8192.001),6,6),volume_mm3=number(0,4096**3+.1),
                missing_mm3=number(0,.1),excess_mm3=number(0,.1),coverage_um2=volume)
def keyed(spec):
    return dict(type="object",minProperties=2,maxProperties=16,propertyNames=idtype,additionalProperties=spec)
observed=obj(pairs=arr(obj(part_ids=pairid,intersection_mm3=number(0,.001),
                           face_contact_area_um2=integer(0,6*8192000**2)),1,120),
             joints=arr(obj(joint_id=idtype,penetration_um=span,engaged_run_um=span,walls=walls),1,32))
metrics=obj(tool_version=const(VERSION),checks=const(list(CHECKS[3:10])),
            native=keyed(obj(**measurement["properties"],stages=arr(measurement,1,9))),
            step=keyed(measurement),native_contacts=observed,step_contacts=observed,
            complexity=obj(**{k:integer(1,CAPS[k]) for k in ("cells","cuboids","triangles","vertices")}))
success=obj(**base,status=const("success"),code=const("OK"),
            artifacts=arr({"oneOf":artifact_rows},9,9,allOf=[dict(contains=obj(**row["properties"]),minContains=1,maxContains=1)
                                                          for row in artifact_rows]),
            tool_version=const(VERSION),concept_sha256=sha,checks=const(list(CHECKS)),measurements=metrics)
for k,n in (("inputs",1),("processes",2)):
    success["properties"][k]=dict(base[k],minItems=n)
fail=obj(**dict(base,task_id={"anyOf":[taskid,{"type":"null"}]}),
         status=enum("invalid_input","failed","timeout","blocked","unsupported"),
         code={"type":"string"},artifacts=const([]))

def main():
    for n,data in {"task-v3":envelope,"result-v3":{"oneOf":[success,fail]},
                   "joinery-assembly-concept-v1":concept,"joinery-parts-v1":metadata,
                   "joinery-mesh-v1":mesh,"joint-fit-v1":fit}.items():
        (ROOT/"schemas"/(n+".schema.json")).write_text(json.dumps(
            {"$schema":"https://json-schema.org/draft/2020-12/schema",**data},indent=2)+"\n",encoding="utf-8")
if __name__=="__main__": main()
