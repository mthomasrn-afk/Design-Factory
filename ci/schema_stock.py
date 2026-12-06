"""Render B-01 additive JSON schemas; runtime checks remain authoritative."""
import copy,json
from pathlib import Path
root=Path(__file__).resolve().parents[1]
schemas=root/'schemas'
def write(n,body):
    (schemas/n).write_text(json.dumps({"$schema":"https://json-schema.org/draft/2020-12/schema",**body},indent=2)+"\n")
def integer(lo,hi):return dict(type="integer",minimum=lo,maximum=hi)
def obj(p,optional=()):return dict(type="object",properties=p,required=[k for k in p if k not in optional],additionalProperties=False)
idtype=dict(type="string",pattern="^[a-z][a-z0-9_-]{0,31}$")
label=dict(type="string",pattern="^[a-zA-Z0-9][a-zA-Z0-9 ._-]{0,47}$")
part=obj(dict(part_id=idtype,material_id=idtype,stock_length_mm=integer(1,4096),
    stock_width_mm=integer(1,4096),stock_thickness_mm=integer(1,4096),
    grain_axis=dict(enum=["x","y","z"]),position_mm=dict(type="array",minItems=3,maxItems=3,items=integer(0,4096)),
    axis_permutation=dict(enum=[list(s) for s in ("xyz","yzx","zxy")])))
part['allOf']=[{"if":{"properties":{"axis_permutation":{"const":list(rot)}}},
                "then":{"properties":{"grain_axis":{"const":rot[0]}}}} for rot in ("xyz","yzx","zxy")]
matrix=obj(dict(schema_version=dict(const=1),unit=dict(const="mm"),label=label,
     coordinate_frame=dict(const="right-handed z-up"),parts=dict(type="array",minItems=3,maxItems=16,items=part),
     assembly_label=label),("assembly_label",))
matrix['description']="Part IDs must be unique and interiors nonoverlapping, checked by the CLI."
write("stock-assembly-concept-v1.schema.json",matrix)
task=json.loads((schemas/'task-v1.schema.json').read_text())
t=task["properties"]
t["schema_version"]={"const":2}
t["operation"]={"const":"freecad.build-stock-assembly"}
t["inputs"]["maxItems"]=1
t["inputs"]["items"]["properties"]["role"]={"const":"concept"}
roles=["native-cad","step","parts-mesh","parts","bom","cutlist","drawing","preview"]
t["outputs"].update({"minItems":8,"maxItems":8,"items":{"enum":roles}})
write("task-v2.schema.json",task)
result=json.loads((schemas/'result-v1.schema.json').read_text())
r=result["properties"]
r["schema_version"]={"const":2}
r["operation"]={"const":"freecad.build-stock-assembly"}
r["artifacts"]["maxItems"]=8
r["artifacts"]["items"]["properties"]["path"]={"enum":["assembly.FCStd","assembly.step","parts-mesh.json","parts.json","bom.csv","cutlist.csv","drawing.svg","preview.svg"]}
write("result-v2.schema.json",result)
