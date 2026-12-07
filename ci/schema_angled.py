"""Generate/check the closed v7/v8 structural schemas (runtime also checks semantics)."""
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from schema_practical import (array, vec, fixed, C, E, R, NAME, TOKEN, SHA, FRAME, UM,
                              obj, optional, num, integer, either, META)
from design_factory.angled_wire import OPS, ROLES, INPUTS, CAD_CHECKS, SCENE_CHECKS, CAPS
from design_factory.angled_receipt import CHECKS
from design_factory.angled_scene_plan import TRACE, POLICY
from design_factory.angled_oracle import ORIENTATIONS
from design_factory.stock_contract import LABEL

DIR = ROOT / "schemas"
P = integer(0, 4096000, 10)
S = integer(-4096000, 4096000, 10)
D = integer(5000, 4096000, 10)
ratio = obj(numerator=integer(-(10**60), 10**60), denominator=integer(1,10**60))
quantity = either(ratio, obj(lo=ratio, hi=ratio, method=C("outward-rational-24"),
                            source={"type": "string", "pattern": "^/", "maxLength":160}))
Q = R("quantity")
reg = dict(member_width_um=integer(5000,200000,10), thickness_um=integer(5000,100000,10),
           material_id=TOKEN, origin_um=vec(3,P))
frame = either(obj(form=C("regular"), sides=E(3,4,6,8), outer_side_um=integer(20000,4096000,10),
                   first_edge_direction=C("+X"), **reg),
               obj(form=C("explicit_convex"), vertices_um=array(vec(2,S),3,12,True), **reg))
intercepts = obj(at_zero_um=P, at_max_um=P)
board = obj(part_id=TOKEN, material_id=TOKEN, stock_length_um=D, stock_width_um=D,
            stock_thickness_um=D, position_um=vec(3,P), axis_permutation=E(*ORIENTATIONS), grain_axis=E(*"xyz"),
            cut_family=E("miter","bevel"), ends=obj(min=intercepts,max=intercepts))
dove = obj(tail_part_id=TOKEN,pin_part_id=TOKEN,tail_material_id=TOKEN,pin_material_id=TOKEN,
           width_um=D,tail_thickness_um=D,pin_thickness_um=D,
           tail_body_length_um=integer(20000,4096000,10),pin_body_length_um=integer(20000,4096000,10),
           tail_count=integer(1,8),root_width_um=D,end_margin_um=integer(3000,4096000,10),
           slope_numerator=integer(1,4096000),slope_denominator=integer(1,4096000),
           clearance_um=integer(0,500,10),origin_um=vec(3,P))
concept_header = dict(schema_version=C(1),unit=UM,coordinate_frame=FRAME,
                      label={"type":"string","pattern":f"^{LABEL.pattern}$"})
specs = {"polygon_frame":frame,"straight_stock":obj(parts=array(board,1,16,True)),"through_dovetail":dove}
concept = either(*(obj(**concept_header,kind=C(k),specification=v) for k,v in specs.items()))
header = dict(schema_version=C(1),unit=UM,coordinate_frame=FRAME,concept_sha256=SHA)
defn = {"quantity":quantity}
prism = dict(profile=array(vec(2,Q),3,128),axis=integer(0,2),start=Q,depth=Q)
end = obj(id=E("min-end","max-end"),kind=E("miter","bevel"),reference_face=E("w_min","t_min"),
          retained_side=E("positive-x","negative-x"),tool_access=C("not_assessed"),
          at_zero_um=Q,at_max_um=Q,long_point_um=Q,short_point_um=Q,angle_deg=Q)
socket = obj(id=TOKEN,kind=E("tail-slot","pin-slot"),slope=Q,geometric_angle_deg=Q,root_width_um=Q,
             tip_width_um=Q,pitch_um=Q,clearance_um=Q,reference_face=C("t_min"),tool_access=C("not_assessed"))
dimensions = either(obj(),obj(outer_edge_um=Q,inner_edge_um=Q),obj(end_edge_0_um=Q,end_edge_1_um=Q))
part = obj(part_id=TOKEN,material_id=TOKEN,grain_axis=E("x","y","z","l","w","t"),
           origin_um=vec(3,Q),axes=vec(3,vec(3,Q)),raw_size_um=vec(3,Q),
           raw_bounds_um=vec(3,vec(2,Q)),finished_bounds_um=vec(3,vec(2,Q)),
           finished_volume_um3=Q,finished_faces_um=array(array(vec(3,Q),3,128),4,128),
           finished_cells=array(obj(**prism),1,10),cuts=array(obj(id=TOKEN,**prism),0,32),
           features=array(either(end,socket),1,32),dimensions=dimensions)
parts = obj(**header,kind=E(*specs),parts=array(part,1,16,True))
mesh = obj(**header,parts=array(obj(part_id=TOKEN,
    vertices_um=array(vec(3,integer(0,4096000)),4,4096,True),
    triangles=array(vec(3,integer(0,4095)),4,16384,True)),1,16,True))
base_pair = dict(first=TOKEN,second=TOKEN,nominal_intersection_um3=Q)
pair = obj(**base_pair,kind=E("miter-seam","independent"))
seam = obj(part=TOKEN,neighbor=TOKEN,outer=vec(2,Q),inner=vec(2,Q),
           area_um2=Q,exterior_deg=Q,interior_deg=Q)
dove_pair = obj(**base_pair,kind=C("through-dovetail"),clearance_um=Q,normal_gap_um=Q,flank_contact_um2=Q,
                shoulder_contact_um2=Q,end_contact_um2=Q,engagement_um=Q)
fits = {
    "straight_stock":obj(pairs=array(pair,0,120)),
    "polygon_frame":obj(pairs=array(pair,3,66),seams=array(seam,3,12),outer_vertices_um=array(vec(2,Q),3,12),
          inner_vertices_um=array(vec(2,Q),3,12),inner_lengths_um=array(Q,3,12),ring_area_um2=Q,ring_volume_um3=Q,
          closure=E("regular-symbolic-direction-closure","explicit-strict-supporting-halfplanes"),
          partition=C("offset-halfplanes-with-shared-seams")),
    "through_dovetail":obj(pairs=vec(1,dove_pair),tail_bands_um=array(vec(4,Q),1,8),
          pin_slots_um=array(vec(4,Q),1,8),pin_webs_um=array(vec(4,Q),2,9),slope=Q,pitch_um=Q,
          root_width_um=Q,tip_width_um=Q,normal_gap_um=Q,clearance_um=Q)}
fit = either(*(obj(**header,kind=C(k),fit=v) for k,v in fits.items()))
role_input = lambda name: obj(role=C(name),path=NAME,sha256=SHA)
def task_schema(v):
    roles = INPUTS[v]
    outputs = ROLES[v]
    limits = obj(seconds=integer(1,90),memory_mib=integer(256,6144),artifact_mib=integer(1,64))
    return obj(schema_version=C(v),operation=C(OPS[v]),task_id=NAME,concept_sha256=SHA,
               parameters=obj(unit=UM),inputs=array(either(*(role_input(r) for r in roles)),len(roles),len(roles),True),
               outputs=array(E(*outputs),len(outputs),len(outputs),True),limits=limits)

receipt_fields = dict(bounds_mm=vec(6,num(-.001,4096.001)),volume_interval_mm3=vec(2,num(0,1e12)),
    volume_mm3=num(0,1e12), missing_mm3=num(0,.1),excess_mm3=num(0,.1),
    faces=integer(4,256),face_edges=integer(12,1536),face_vertices=integer(12,1536))
stages = array(either(obj(stage=C("stock"),**receipt_fields),
                      obj(stage=TOKEN,tool=obj(**receipt_fields),**receipt_fields)),1,33)
native_row = either(obj(**receipt_fields,stage=C("stock"),stages=stages),
                    obj(**receipt_fields,stage=TOKEN,tool=obj(**receipt_fields),stages=stages))
idmap = lambda val: {"type":"object","propertyNames":TOKEN,"additionalProperties":val,
                     "minProperties":1,"maxProperties":16}
contacts = array(obj(part_ids=vec(2,TOKEN),intersection_mm3=num(0,.001)),0,120)
fit_obs = array(either(
    obj(kind=C("miter-seam"),part_ids=vec(2,TOKEN),face_areas_mm2=vec(2,num(0,1e8))),
    obj(kind=C("through-dovetail-flank"),part_ids=vec(2,TOKEN),tail=integer(1,8),side=E(0,1),
        clearance_y_mm=vec(4,num(-.001,.501)),clearance_normal_mm=vec(4,num(-.001,.501)),
        face_areas_mm2=vec(2,num(0,1e8)))),0,16)
obs = dict(native_fit=fit_obs,step_fit=fit_obs,tool_version=C("26.3.0"),checks=C(list(CHECKS)),native=idmap(native_row),
           step=idmap(obj(**receipt_fields)),native_contacts=contacts,step_contacts=contacts,
           mesh=obj(vertices=integer(4,4096),triangles=integer(4,16384)),preflight_seconds=num(0,90))
base_result = lambda v: dict(schema_version=C(v),task_id=NAME,operation=C(OPS[v]),task_sha256=SHA,
                             status=C("success"),code=C("OK"))
def old_definition(file, pointer):
    prior=json.loads((DIR / file).read_text())
    for label in pointer:
        prior=prior[label]
    return prior

scene_file=deepcopy(json.loads((DIR / "practical-joinery-scene-v1.schema.json").read_text()))
for k in ("$schema","$defs"):
    scene_file.pop(k,None)
# Production state, camera, lights and render are the existing bounded workflow.
for k in ("operation","trace","policy","parts"):
    scene_file["properties"].pop(k,None)
scene_file["properties"].update(operation=C(OPS[8]), trace=obj(**dict.fromkeys(TRACE,SHA)),
    policy=C(POLICY), parts=array(obj(part_id=TOKEN,material_id=TOKEN,grain_axis=E(*"xyzl"),
    origin_um=vec(3,Q),axes=vec(3,vec(3,Q)),stock_size_um=vec(3,Q),
    stock_bounds_um=vec(6,integer(-24000000,24000000)),mesh_bounds_um=vec(6,integer(0,4096000)),
    pivot_um=vec(3,integer(0,4096000)),cad_volume_um3=Q,
    mesh_volume_um3={"type":"string","pattern":"^[0-9]+/[1-9][0-9]*$"},
    feature_ids=array(TOKEN,0,32,True)),1,16,True))
for k in ("trace","policy","parts","operation"):
    if k not in scene_file["required"]:
        scene_file["required"].append(k)
scene_file["properties"]["layout"]["properties"]["columns"]["minimum"]=1
scene_file["properties"]["layout"]["properties"]["order"]["minItems"]=1
for state in ("assembled","exploded"):
    props=scene_file["properties"]["states"]["properties"][state]["properties"]
    props["parts"]["minItems"]=1
    for excluded in ("position_um","finished_bounds_um"):
        props["parts"]["items"]["required"].remove(excluded)
        props["parts"]["items"]["properties"].pop(excluded)
# Scene catalog quantity encodings lack source pointers; context is fixed by its schema.
scene_qty = either(ratio,obj(lo=ratio,hi=ratio,method=C("outward-rational-24")))
process_schema = obj(exit=C(0),timed_out=C(False),seconds=num(0,91),peak_rss_kib=integer(1,6144*1024),
                     log={"type":"string","maxLength":32768},log_at_limit={"type":"boolean"})
def result_schema(v, metrics):
    outputs=[]
    for role,(path,media,unit) in ROLES[v].items():
        outputs.append(obj(role=C(role),path=C(path),sha256=SHA,size=integer(1,CAPS.get(role,64<<20)),
                           media_type=C(media),unit=C(unit)))
    inputs=[obj(role=C(role),path=NAME,sha256=SHA,size=integer(1,cap)) for role,cap in INPUTS[v].items()]
    return obj(**base_result(v),concept_sha256=SHA,tool_version=C("26.3.0" if v==7 else "4.5.17 LTS"),
               checks=C(list(CAD_CHECKS if v==7 else SCENE_CHECKS)),inputs=array(either(*inputs),len(inputs),len(inputs),True),
               artifacts=array(either(*outputs),len(outputs),len(outputs),True),processes=vec(2,process_schema),
               measurements=metrics)
schemas = {
    "angled-woodworking-concept-v1":concept, "angled-parts-v1":dict(parts,**{"$defs":defn}),
    "angled-mesh-v1":mesh,"angled-fit-v1":dict(fit,**{"$defs":defn}),
    "angled-scene-v1":dict(scene_file,**{"$defs":{"quantity":scene_qty}}),
    "task-v7":task_schema(7),"task-v8":task_schema(8),"result-v7":result_schema(7,obj(**obs))}
# V8 result receipt summarizes the actual editable scene verification.
from design_factory.angled_scene_plan import CHECKS as BL_CHECKS
received = old_definition("result-v6.schema.json", ("oneOf",0,"properties","measurements"))
# Specific v8 shared receipt schema is supplied below in the source generator.
received = obj(version=C("4.5.17 LTS"),checks=C(list(BL_CHECKS[4:12])),worst_error_mm=num(0,.005),
               states=received["properties"]["states"],preflight_seconds=num(0,90))
for state in ("assembled","exploded"):
    sv=received["properties"]["states"]["properties"][state]
    for label in ("parts",):
        if label in sv.get("properties",{}):
            prop=sv["properties"][label]
            if "minItems" in prop:
                prop["minItems"]=1
            if "minProperties" in prop:
                prop["minProperties"]=1
exploded=received["properties"]["states"]["properties"]["exploded"]["properties"]
for k in ("inverted_bounds_mm","inverted_part_id"):
    fields=exploded["scratch_edit"]["properties"]
    fields[k]=either(fields[k],C(None))
exploded["separation"]=either(exploded["separation"],obj(pairs_checked=C(0),
    exact_min_gap_um=C(None),native_min_gap_mm=C(None)))
schemas["result-v8"]=result_schema(8,received)
for v in (7,8):
    schema=schemas[f"result-v{v}"]
    failure=deepcopy(old_definition("result-v6.schema.json", ("oneOf",1)))
    failure["properties"]["schema_version"]=C(v)
    failure["properties"]["operation"]=C(OPS[v])
    failure["properties"]["inputs"]=array(either(*(obj(role=C(r),path=NAME,sha256=SHA,size=integer(1,n))
        for r,n in INPUTS[v].items())),0,len(INPUTS[v]))
    schemas[f"result-v{v}"]=either(schema,failure)

if __name__ == "__main__":
    make = sys.argv[1:] == ["--write"]
    for key,val in schemas.items():
        path = DIR / (key + ".schema.json")
        expected = json.dumps({**META, **val}, indent=2, sort_keys=True) + "\n"
        if make:
            path.write_text(expected)
        elif path.read_text() != expected:
            raise SystemExit("schema drift " + key)
    print(f"{len(schemas)} B-03-A structural schemas bound")
