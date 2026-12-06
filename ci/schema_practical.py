"""Generate or check the additive practical v5/v6 wire schemas."""
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from design_factory import practical_contract as contract
from design_factory.practical_wire import OPS,ROLES,INPUTS,CAD_CHECKS,SCENE_CHECKS,TRACE,CAP
DIR=ROOT/"schemas"
META={"$schema":"https://json-schema.org/draft/2020-12/schema"}
C=lambda v:{"const":v}
E=lambda *v:{"enum":list(v)}
R=lambda s:{"$ref":"#/$defs/"+s}
NAME={"type":"string","pattern":"^[a-z0-9](?:[a-z0-9_.-]{0,62}[a-z0-9_-])?$"}
TOKEN={"type":"string","pattern":"^[a-z][a-z0-9_-]{0,31}$"}
SHA={"type":"string","pattern":"^[0-9a-f]{64}$"}
JINT={"type":"string","pattern":"^-?(0|[1-9][0-9]{0,39})$"}
RATIO={"type":"string","pattern":"^-?(0|[1-9][0-9]{0,49})(/[1-9][0-9]{0,49})?$"}
def num(a,b):return {"type":"number","minimum":a,"maximum":b}
def integer(a,b,step=1):
    return {"type":"integer","minimum":a,"maximum":b,**({"multipleOf":step} if step!=1 else {})}
def obj(**p):
    return {"type":"object","properties":p,"required":list(p),"additionalProperties":False}
def optional(p,required):
    return {"type":"object","properties":p,"required":list(required),"additionalProperties":False}
def array(item,lo,hi,unique=False):
    return {"type":"array","items":item,"minItems":lo,"maxItems":hi,**({"uniqueItems":True} if unique else {})}
def vec(n,kind):
    return array(kind,n,n)
def fixed(*kinds):
    return {"type":"array","prefixItems":list(kinds),"items":False,"minItems":len(kinds)}
def either(*schemas):
    return {"oneOf":list(schemas)}
def mapof(s):
    return {"type":"object","propertyNames":TOKEN,"additionalProperties":s,"minProperties":2,"maxProperties":16}

P=integer(0,4096000,10); DIM=integer(1000,4096000,10); DIA=integer(1000,4096000,20); GAP=integer(0,2000,10)
WORLD=integer(0,8192000); BOUNDS=vec(6,WORLD); OFFSET=integer(-24000000,24000000)
FRAME=C("right-handed z-up"); UM=C("um"); NUL=C(None)
axes=E(*contract.ORIENTATIONS)
pin=obj(pin_id=TOKEN,material_id=TOKEN,diameter_um=DIA,length_um=DIM,axis=E(*"xyz"),
        start_center_um=vec(3,integer(0,8192000,10)))
fv={"face":E(*contract.FACES),"run_axis":E("l","w"),"center_um":vec(2,P),"origin_um":vec(2,P),
    "lower_um":vec(2,P),"size_um":vec(2,DIM),"termination":E("blind","through"),"rows":integer(1,8),
    "columns":integer(1,8),"included_angle_deg":C(90),"tool_id":TOKEN,"recess_tool_id":TOKEN,
    **{k:DIA for k in ("diameter_um","pilot_diameter_um","mouth_diameter_um","max_diameter_um")},
    **{k:DIM for k in ("width_um","depth_um","length_um","recess_depth_um","cut_width_um","max_depth_um")},
    **dict.fromkeys(("cross_start_um","row_pitch_um","column_pitch_um"),P)}
feature_cases=[]
for kind,fields in contract.FEATURE_FIELDS.items():
    d={k:fv[k] for k in fields}
    if kind in ("dado","rabbet","half_lap"):
        d["face"]=E("t_min","t_max")
    if kind=="tenon":
        d["face"]=E("l_min","l_max")
    ident=TOKEN
    if kind=="hole_pattern":
        ident={**TOKEN,"maxLength":24}
    if "termination" in d:
        feature_cases.extend((obj(feature_id=ident,kind=C(kind),**{**d,"termination":C("through")}),
                              obj(feature_id=ident,kind=C(kind),**{**d,"termination":C("blind"),"depth_um":DIM})))
    else:
        feature_cases.append(obj(feature_id=ident,kind=C(kind),**d))
feature=either(*feature_cases)
tool=either(*(obj(tool_id=TOKEN,kind=C(kind),**{k:fv[k] for k in fields}) for kind,fields in contract.DIMENSIONS.items()))
def gap_field(k,kind):
    if k.endswith("_id"):return TOKEN
    if k=="side_clearance_um":return vec(4,GAP)
    if kind=="dowel_fit":return vec(2,GAP)
    return GAP
joint=either(*(obj(joint_id=TOKEN,kind=C(k),**{f:gap_field(f,k) for f in fs}) for k,fs in contract.JOINT_FIELDS.items()))
board=obj(part_id=TOKEN,material_id=TOKEN,stock_length_um=DIM,stock_width_um=DIM,stock_thickness_um=DIM,
          grain_axis=E(*"xyz"),position_um=vec(3,P),axis_permutation=axes,features=array(R("feature"),0,8,True))
concept=obj(schema_version=C(1),unit=UM,coordinate_frame=FRAME,label={"type":"string","pattern":contract.LABEL.pattern},
            parts=array(R("board"),2,16,True),tools=array(tool,1,12,True),joints=array(joint,0,32,True),
            pins=array(R("pin"),0,8,True))
hdr=dict(schema_version=C(1),unit=UM,coordinate_frame=FRAME,concept_sha256=SHA)
volume=fixed(JINT,JINT,{"type":"string","pattern":"^[1-9][0-9]{0,19}$"})
prim_base={"id":{"type":"string","pattern":"^[a-z][a-z0-9_-]{0,39}$"},"bounds_um":BOUNDS}
round_attrs=dict(axis=E("x","y","z","-x","-y","-z"),center_um=vec(3,WORLD),length_um=integer(10,4096000,10),
                 radius_um=integer(500,2048000,10),end_radius_um=integer(500,2048000,10))
primitive=either(obj(**prim_base,kind=C("box")),obj(**prim_base,kind=E("cylinder","cone"),**round_attrs))
# The emitted source row is the expanded feature, not an untyped property bag.
source_fields={"feature_id":TOKEN,"kind":E(*contract.FEATURE_FIELDS),**fv}
source_feature=optional(source_fields,["feature_id","kind","face","tool_id"])
cut_extra=dict(feature_id=TOKEN,pattern_id=either(TOKEN,NUL),source=source_feature,tool_id=TOKEN)
cut_primitive=either(obj(**prim_base,kind=C("box"),**cut_extra),
                      obj(**prim_base,kind=E("cylinder","cone"),**round_attrs,**cut_extra))
component_shared=dict(component_id=TOKEN,solid=R("primitive"),cuts=array(R("cut"),0,16),
                      stock_bounds_um=BOUNDS,finished_bounds_um=BOUNDS,
                      stock_volume=volume,volume=volume,joint_ids=array(TOKEN,0,32,True))
components=either(obj(**component_shared,kind=C("board"),row=R("board")),
                  obj(**component_shared,kind=C("pin"),row=R("pin")))
surf_plane=obj(axis=E(*"xyz"),coord_um=WORLD,normal=E(-1,1))
surf_round=obj(axis=E(*"xyz"),center_um=vec(3,WORLD),length_um=integer(10,4096000,10),radius_um=integer(500,2048000),
               end_radius_um=integer(500,2048000),normal=E(-1,1))
patch= either(*(obj(patch_id={"type":"string","maxLength":80},type=C(p),surface=s,
                    triangle_start=integer(0,16383),triangle_count=integer(1,16384))
                for p,s in (("plane",surf_plane),("cylinder",surf_round),("cone",surf_round))))
mesh_part=obj(part_id=TOKEN,vertices_um=array(vec(3,WORLD),4,8192,True),
              triangles=array(vec(3,integer(0,8191)),4,16384,True),patches=array(patch,1,256,True))
parts=obj(**hdr,components=array(components,2,16,True),tools=array(tool,1,12,True))
mesh=obj(**hdr,parts=array(mesh_part,2,16,True))
contact=obj(id={"type":"string","maxLength":48},type=E("plane","disk","cylinder"),gap_um=GAP,area_um2=volume)
fit_shared=dict(engagement_um=array(WORLD,1,4),contact=array(contact,1,8),
                engagement_bounds_um=array(BOUNDS,1,2),finished_intersection_volume_um3=C("0"))
wall=obj(contact_area_um2=integer(0,8192000**2),gap_um=GAP,present={"type":"boolean"})
fit_row=either(*(obj(joint_id=TOKEN,kind=C(k),**{f:gap_field(f,k) for f in fs},**fit_shared,
                      **({"walls":obj(bottom=wall,low=wall,high=wall)} if k in ("dado_fit","rabbet_fit") else {}))
                 for k,fs in contract.JOINT_FIELDS.items()))
pair=obj(component_ids=vec(2,TOKEN),raw_overlap_bounds_um=either(BOUNDS,NUL),
         finished_intersection_volume_um3=C("0"),joint_ids=array(TOKEN,0,32))
fit=obj(**hdr,joints=array(R("fit_row"),0,32,True),pairs=array(pair,1,120,True),
        claim=C("nominal-no-positive-volume-intersection"))
counts=obj(boards=integer(2,16),pins=integer(0,8),components=integer(2,16),features=integer(1,64),
           primitives=integer(1,64),joints=integer(0,32),cells=integer(0,16384))
cert_part=obj(vertices=integer(4,8192),triangles=integer(4,16384),patches=integer(1,256),
              max_deviation_um=num(0,50),mesh_volume_um3=vec(2,JINT),cad_volume_um3=vec(2,RATIO),
              allowed_volume_difference_um3=RATIO)
cert=obj(deflection_um=integer(1,50),chord_limit_um=C(50),quantization_um=C(1),vertices=integer(4,32768),
         triangles=integer(4,65536),components=mapof(cert_part))
obs=num(-32768,32768); eps=num(0,.005)
shape_fields=dict(bounds_mm=vec(6,obs),volume_mm3=num(0,1e12),missing_mm3=num(0,.1),excess_mm3=num(0,.1),
                  face_counts=obj(**dict.fromkeys(("plane","cylinder","cone"),integer(0,256))))
shape_metrics=obj(**shape_fields)
contact_metric=obj(pairs=array(obj(component_ids=vec(2,TOKEN),intersection_mm3=num(0,.001)),1,120),
                   joints=array(R("fit_row"),0,32))
cad_metrics=obj(tool_version=C("26.3.0"),checks=C(list(CAD_CHECKS[2:9])),
                native=mapof(obj(**shape_fields,stages=array(shape_metrics,1,17))),step=mapof(shape_metrics),
                native_contacts=contact_metric,step_contacts=contact_metric,mesh=cert,complexity=counts,
                preflight_seconds=num(0,90))
render=obj(width=C(480),height=C(360),engine=C("CYCLES"),device=C("CPU"),samples=C(12),
           seed=C(7),threads=C(2),format=C("PNG"),color_mode=C("RGB"))
trace=obj(**dict.fromkeys(TRACE,SHA))
layout=obj(kind=C("separated-grid-v1"),columns=integer(2,4),rows=integer(1,4),gap_um=integer(1000,204800),
           pitch_um=vec(2,OFFSET),order=array(TOKEN,2,16,True),claim=C("presentation-only"))
catalog=obj(part_id=TOKEN,kind=E("board","pin"),material_id=TOKEN,original_position_um=vec(3,OFFSET),
            axis_permutation=either(axes,NUL),grain_axis=either(E(*"xyz"),NUL),stock_bounds_um=BOUNDS,
            finished_bounds_um=BOUNDS,mesh_bounds_um=BOUNDS,pivot_um=vec(3,OFFSET),stock_volume=volume,
            volume=volume,cuts=array(R("cut"),0,16),joint_ids=array(TOKEN,0,32,True),pin=either(R("pin"),NUL),
            cad_volume_interval_um3=vec(2,RATIO),mesh_volume_um3=RATIO,mesh_deviation_um=num(0,50),
            mesh_allowed_volume_difference_um3=RATIO)
state_parts=obj(part_id=TOKEN,position_um=vec(3,OFFSET),displacement_um=vec(3,OFFSET),
                inverse_displacement_um=vec(3,OFFSET),finished_bounds_um=vec(6,OFFSET),mesh_bounds_um=vec(6,OFFSET))
state=obj(camera=obj(location_m=vec(3,obs),rotation_quaternion=vec(4,num(-1,1)),ortho_scale_m=num(0,100)),
          lights=vec(2,obj(name=E("StudioFill","StudioKey"),location_m=vec(3,obs),energy_w=num(0,1e6),size_m=num(0,100))),
          parts=array(state_parts,2,16,True))
scene=obj(schema_version=C(1),operation=C(OPS[6]),unit=C("m"),source_unit=UM,coordinate_frame=FRAME,
          trace=trace,render=render,layout=layout,
          policy=obj(cad_authority=C("FreeCAD"),proxy=C("faceted-not-dimensional"),max_chord_um=C(50),max_transfer_um=C(5)),
          parts=array(catalog,2,16,True),states=obj(assembled=state,exploded=state))
scene_part=obj(bounds_mm=vec(6,obs),vertex_count=integer(4,8192),triangle_count=integer(4,16384),
               volume_mm3=num(0,1e12),volume_error_bound_mm3=num(0,1e12),source_volume_um3=RATIO,worst_error_mm=eps)
image=obj(sampled_luma_range_and_bins=fixed(num(0,1),num(0,1),integer(5,256)),
          rgb_max_abs=num(0,4/255+1e-7+5e-10),rgb_mean_abs=num(0,.0002000005),rgb_diff_over_one_code=integer(0,518))
def metric_state(exploded):
    return obj(parts=mapof(scene_part),screen_bounds=vec(4,num(.06,.94)),frame_guard_m=num(0,.01),image=image,
               scratch_edit=obj(camera_shift_m=C([.05,0,0]),inverted_part_id=TOKEN if exploded else NUL,
                  inverted_bounds_mm=vec(6,obs) if exploded else NUL,worst_error_mm=eps),
               separation=obj(exact_min_gap_um=integer(1000,24000000),native_min_gap_mm=num(.99,24000),
                              pairs_checked=integer(1,120)) if exploded else NUL)
scene_metrics=obj(version=C("4.5.17 LTS"),checks=C(list(SCENE_CHECKS[4:12])),worst_error_mm=eps,
                  states=obj(assembled=metric_state(False),exploded=metric_state(True)),
                  trace=trace,complexity=counts,preflight_seconds=num(0,90))

def inventory(rows,roles,minimum):
    return dict(array(rows,minimum,len(roles),True),**({"allOf":[
        {"contains":{"properties":{"role":C(r)},"required":["role"]},"minContains":1,"maxContains":1}
        for r in roles]} if minimum==len(roles) else {}))

def inputs(v,is_result,full):
    roles=INPUTS[v]
    rows=either(*(obj(role=C(r),path=NAME,sha256=SHA,
                      **({"size":integer(1,n)} if is_result else {})) for r,n in roles.items()))
    return inventory(rows,roles,len(roles) if full else 0)

def task(v):
    return obj(schema_version=C(v),task_id=NAME,operation=C(OPS[v]),concept_sha256=SHA,
               parameters=obj(unit=UM),inputs=inputs(v,False,True),
               outputs=array(E(*ROLES[v]),len(ROLES[v]),len(ROLES[v]),True),
               limits=obj(seconds=integer(1,90),memory_mib=integer(256,6144),artifact_mib=integer(1,64)))

def result(v):
    def proc(success):
        return obj(exit=C(0) if success else integer(-128,255),timed_out=C(False) if success else {"type":"boolean"},
                   seconds=num(0,180),peak_rss_kib=integer(1 if success else 0,6144*1024),
                   log={"type":"string","maxLength":32768},log_at_limit={"type":"boolean"})
    art=either(*(obj(role=C(r),path=C(p),media_type=C(m),unit=C(u),sha256=SHA,size=integer(1,CAP.get(r,64<<20)))
                 for r,(p,m,u) in ROLES[v].items()))
    common=dict(schema_version=C(v),operation=C(OPS[v]),task_sha256=SHA)
    good=obj(**common,task_id=NAME,inputs=inputs(v,True,True),processes=vec(2,proc(True)),status=C("success"),
             code=C("OK"),artifacts=inventory(art,ROLES[v],len(ROLES[v])),concept_sha256=SHA,
             tool_version=C("26.3.0" if v==5 else "4.5.17 LTS"),checks=C(list(CAD_CHECKS if v==5 else SCENE_CHECKS)),
             measurements=cad_metrics if v==5 else scene_metrics)
    bad=obj(**common,task_id=either(NAME,NUL),inputs=inputs(v,True,False),processes=array(proc(False),0,2),
            status=E("failed","invalid_input","blocked","timeout","unsupported"),
            code={"type":"string","maxLength":96},artifacts=C([]))
    return either(good,bad)

def produce():
    defs={"feature":feature,"board":board,"pin":pin,"primitive":primitive,"cut":cut_primitive,"fit_row":fit_row}
    schemas={"task-v5":task(5),"result-v5":result(5),"task-v6":task(6),"result-v6":result(6),
             "practical-joinery-concept-v1":concept,"practical-joinery-parts-v1":parts,
             "practical-joinery-mesh-v1":mesh,"practical-joint-fit-v1":fit,"practical-joinery-scene-v1":scene}
    for name,s in schemas.items():
        raw=json.dumps(s)
        needed={k for k in defs if "#/$defs/"+k+'"' in raw}
        while True:
            more=needed|{k for k in defs if any("#/$defs/"+k+'"' in json.dumps(defs[n]) for n in needed)}
            if needed==more:break
            needed=more
        yield name,{**META,**s,**({"$defs":{k:defs[k] for k in sorted(needed)}} if needed else {})}

if __name__=="__main__":
    for name,doc in produce():
        p=DIR/(name+".schema.json")
        # Compact deterministic rows simplify tracking the exact release projection.
        text=json.dumps(doc,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n"
        if sys.argv[1:]==["--write"]:
            p.write_text(text,encoding="utf-8")
        elif sys.argv[1:] or p.read_text(encoding="utf-8")!=text:
            raise SystemExit("schema drift: "+name)
