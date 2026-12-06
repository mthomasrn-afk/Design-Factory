"""Regenerate published schema snapshots using the exact fixed v1 API."""
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from design_factory.contracts import REGISTRY

def obj(props,required=None):
    return {"type":"object","properties":props,"additionalProperties":False,
            "required":list(props) if required is None else required}
def integer(first,last):
    return {"type":"integer","minimum":first,"maximum":last}
def arr(items,first=0,last=16):
    return {"type":"array","minItems":first,"maxItems":last,"items":items}
SHA={"type":"string","pattern":"^[0-9a-f]{64}$"}
NAME={"type":"string","pattern":"^[a-z0-9](?:[a-z0-9_.-]{0,62}[a-z0-9_-])?$"}
TXT={"type":"string"}
WORD={"type":"string","pattern":"^[A-Za-z0-9][A-Za-z0-9 -]{0,39}$"}
concept=obj(dict(schema_version={"const":1},label=WORD,unit={"const":"mm"},top_material=WORD,
                 leg_material=WORD,top_width=integer(200,1200),top_depth=integer(150,900),
                 top_thickness=integer(10,64),leg_width=integer(15,100),
                 leg_height=integer(100,900),inset=integer(0,100)))
roles={"freecad.build-table":["concept"],"blender.render-table":["concept","mesh","cad-manifest"]}
task=obj(dict(schema_version={"const":1},task_id=NAME,operation={"enum":list(REGISTRY)},concept_sha256=SHA,
              parameters=obj({"unit":{"const":"mm"}}),
              inputs=arr(obj(dict(role=TXT,path=NAME,sha256=SHA)),1,3),
              outputs={**arr(TXT,1,6),"uniqueItems":True},
              limits=obj(dict(seconds=integer(1,90),memory_mib=integer(256,6144),artifact_mib=integer(1,64)))))
task["allOf"]=[{"if":{"properties":{"operation":{"const":op}}},
                "then":{"properties":{"inputs":arr(obj(dict(role={"enum":roles[op]},path=NAME,sha256=SHA)),len(roles[op]),len(roles[op])),
                "outputs":{**arr({"enum":list(mapping)},len(mapping),len(mapping)),"uniqueItems":True}}}}
               for op,mapping in REGISTRY.items()]
artifact=obj(dict(role=TXT,path=TXT,sha256=SHA,size=integer(1,64<<20),media_type=TXT,unit={"type":["string","null"]}))
process=obj(dict(exit={"type":"integer"},timed_out={"type":"boolean"},seconds={"type":"number","minimum":0},
                 peak_rss_kib={"type":"integer","minimum":0},log=TXT,log_at_limit={"type":"boolean"}))
result_props=dict(schema_version={"const":1},task_id={"type":["string","null"]},operation={"type":["string","null"]},
                  status={"enum":["success","invalid_input","unsupported","failed","timeout","blocked"]},
                  code=TXT, inputs=arr(obj(dict(role=TXT,path=NAME,sha256=SHA,size=integer(1,4<<20)))),artifacts=arr(artifact),
                  processes=arr(process),tool_version=TXT,concept_sha256=SHA,checks=arr(TXT,1,32),measurements={"type":"object"})
result=obj(result_props,required=list(result_props)[:8])
result["allOf"]=[{"if":{"properties":{"status":{"const":"success"}}},
                  "then":{"required":["tool_version","concept_sha256","checks","measurements"]}}]
for name,schema in (("concept-v1",concept),("task-v1",task),("result-v1",result)):
    target=Path(__file__).resolve().parents[1]/"schemas"/(name+".schema.json")
    target.write_text(json.dumps({"$schema":"https://json-schema.org/draft/2020-12/schema",**schema},indent=2)+"\n")
