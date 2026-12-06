"""Generate/check the standalone v4 and joinery scene Draft 2020-12 schemas."""
from copy import deepcopy
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from design_factory.joinery_scene import CHECKS, INPUT_LIMITS, OP, OUTPUTS, TRACE, NATIVE_VERSION

DIR=ROOT/"schemas"
META={"$schema":"https://json-schema.org/draft/2020-12/schema"}
CONST=lambda v: {"const":v}
NUL=CONST(None)
ID={"type":"string","pattern":r"^[a-z][a-z0-9_-]{0,31}$"}
SHA={"type":"string","pattern":r"^[0-9a-f]{64}$"}
VOL={"type":"string","pattern":r"^(0|[1-9][0-9]{0,19})$"}
NAME={"type":"string","pattern":r"^[a-z0-9](?:[a-z0-9_.-]{0,62}[a-z0-9_-])?$"}
def number(a,b,integer=False):
    return {"type":"integer" if integer else "number","minimum":a,"maximum":b}
def obj(**keys):
    return {"type":"object","properties":keys,"required":list(keys),"additionalProperties":False}
def arr(item,lo,hi,unique=False):
    return {"type":"array","items":item,"minItems":lo,"maxItems":hi,**({"uniqueItems":True} if unique else {})}
def vector(item,n):
    return arr(item,n,n)
def one(*a):
    return {"oneOf":list(a)}
def roster(item):
    return {"type":"object","propertyNames":ID,"additionalProperties":item,"minProperties":2,"maxProperties":16}
def exactly_one(form,role):
    return {"contains":{"type":"object","properties":{"role":CONST(role)},"required":["role"]},
            "minContains":1,"maxContains":1}

def inputs(with_sizes, success):
    items=one(*(obj(role=CONST(r),path=NAME,sha256=SHA,
                    **({"size":number(1,lim,True)} if with_sizes else {})) for r,lim in INPUT_LIMITS.items()))
    return dict(arr(items,5 if success else 0,5,True),
                **({"allOf":[exactly_one(items,r) for r in INPUT_LIMITS]} if success else {}))

def generate():
    task=json.loads((DIR/"task-v3.schema.json").read_text())
    task["properties"].update(schema_version=CONST(4),operation=CONST(OP),inputs=inputs(False,True),
                             outputs=arr({"enum":list(OUTPUTS)},5,5,True))

    inherited=json.loads((DIR/"joinery-parts-v1.schema.json").read_text())["properties"]["parts"]["items"]["properties"]
    obs=number(-32768,32768)
    um={"type":"integer","minimum":-24000000,"maximum":24000000,"multipleOf":5}
    err=number(0,.005)
    trace=obj(**dict.fromkeys(TRACE,SHA))
    translation=obj(part_id=ID,position_um=vector(um,3),displacement_um=vector(um,3),
                    inverse_displacement_um=vector(um,3),finished_bounds_um=vector(um,6))
    settings=obj(camera=obj(location_m=vector(obs,3),rotation_quaternion=vector(number(-1,1),4),
                            ortho_scale_m=number(0,100)),
                 lights=vector(obj(name={"enum":["StudioFill","StudioKey"]},location_m=vector(obs,3),
                                   energy_w=number(0,1e6),size_m=number(0,100)),2),
                 parts=arr(translation,2,16,True))
    scene=obj(schema_version=CONST(1),operation=CONST(OP),unit=CONST("m"),source_unit=CONST("um"),
              coordinate_frame=CONST("right-handed z-up"),trace=trace,
              render=obj(**{k:CONST(v) for k,v in {
                  "width":480,"height":360,"engine":"CYCLES","device":"CPU","samples":12,
                  "seed":7,"threads":2,"format":"PNG","color_mode":"RGB"}.items()}),
              layout=obj(kind=CONST("separated-grid-v1"),columns=number(2,4,True),rows=number(1,4,True),
                         gap_um=number(1000,204800,True),pitch_um=vector(um,2),order=arr(ID,2,16,True),
                         claim=CONST("presentation-only")),
              parts=arr(obj(part_id=ID,material_id=ID,grain_axis=inherited["grain_axis"],
                            axis_permutation=inherited["axis_permutation"],stock_dimensions_um=vector(um,3),
                            original_position_um=inherited["position_um"],stock_bounds_um=inherited["stock_bounds_um"],
                            finished_bounds_um=inherited["finished_bounds_um"],
                            stock_volume_um3=VOL,finished_volume_um3=VOL,removed_volume_um3=VOL,
                            features=inherited["features"],joint_ids=arr(ID,0,32,True),pivot_um=vector(um,3)),2,16,True),
              states=obj(assembled=settings,exploded=settings))

    verify_part=obj(bounds_mm=vector(obs,6),vertex_count=number(4,32768,True),
                    triangle_count=number(4,65536,True),
                    volume_mm3=number(0,1e12),volume_error_bound_mm3=number(0,1e12),
                    source_volume_um3=VOL,worst_error_mm=err)
    screen=vector(number(.06,.94),4)
    image=obj(sampled_luma_range_and_bins={"type":"array","prefixItems":[number(0,1),number(0,1),
                                                                         number(5,256,True)],
                                         "items":False,"minItems":3},
              rgb_max_abs=number(0,4/255+1e-7+5e-10),rgb_mean_abs=number(0,.0002000005),
              rgb_diff_over_one_code=number(0,518,True))
    scratch=obj(camera_shift_m=CONST([.05,0,0]),inverted_part_id=ID,inverted_bounds_mm=vector(obs,6),
                worst_error_mm=err)
    separation=obj(exact_min_gap_um=number(1000,24000000,True),native_min_gap_mm=number(.99,24000),
                   pairs_checked=number(1,120,True))
    exploded=obj(parts=roster(verify_part),screen_bounds=screen,frame_guard_m=number(0,.01),
                 image=image,scratch_edit=scratch,separation=separation)
    assembled=deepcopy(exploded)
    assembled["properties"]["separation"]=NUL
    assembled["properties"]["scratch_edit"]["properties"].update(inverted_part_id=NUL,inverted_bounds_mm=NUL)
    measurements=obj(version=CONST(NATIVE_VERSION),checks=CONST(list(CHECKS[4:12])),
                     worst_error_mm=err,states=obj(assembled=assembled,exploded=exploded),
                     trace=trace,complexity=obj(cells=number(1,16384,True),cuboids=number(1,1024,True),
                                                vertices=number(1,32768,True),triangles=number(1,65536,True)),
                     preflight_seconds={"type":"number","minimum":0})
    role_types={"assembled-scene":("application/x-blender","m"),"exploded-scene":("application/x-blender","m"),
                "assembled-render":("image/png",None),"exploded-render":("image/png",None),
                "scene-settings":("application/json","m")}
    artifacts=one(*(obj(role=CONST(r),path=CONST(path),sha256=SHA,size=number(1,64<<20,True),
                        media_type=CONST(role_types[r][0]),unit=CONST(role_types[r][1]))
                    for r,path in OUTPUTS.items()))
    process=obj(exit=CONST(0),timed_out=CONST(False),seconds=number(0,91),
                peak_rss_kib=number(1,6144*1024,True),log={"type":"string","maxLength":32768},
                log_at_limit={"type":"boolean"})
    result=json.loads((DIR/"result-v3.schema.json").read_text())
    success=obj(schema_version=CONST(4),task_id=NAME,operation=CONST(OP),task_sha256=SHA,status=CONST("success"),
                code=CONST("OK"),inputs=inputs(True,True),artifacts=dict(arr(artifacts,5,5,True),
                  allOf=[exactly_one(artifacts,r) for r in OUTPUTS]),processes=vector(process,2),
                concept_sha256=SHA,tool_version=CONST(NATIVE_VERSION),checks=CONST(list(CHECKS)),
                measurements=measurements)
    failed=result["oneOf"][1]
    failed["properties"].update(schema_version=CONST(4),operation=CONST(OP),inputs=inputs(True,False))
    result["oneOf"]=[success,failed]
    return {"task-v4":task,"result-v4":result,"joinery-scene-v1":{**META,**scene}}

if __name__=="__main__":
    for name,doc in generate().items():
        path=DIR/(name+".schema.json")
        raw=json.dumps(doc,indent=2,allow_nan=False)+"\n"
        if sys.argv[1:]==["--write"]:
            path.write_text(raw,encoding="utf-8")
        elif sys.argv[1:] or path.read_text(encoding="utf-8")!=raw:
            raise SystemExit("schema drift: "+name)
