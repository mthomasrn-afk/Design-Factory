"""Generate/verify standalone closed B-03-U Draft 2020-12 wire schemas."""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from design_factory.units.ingress import OPS,concept_projection
from design_factory.units.source import CAPS

DIR=ROOT/"schemas"
META={"$schema":"https://json-schema.org/draft/2020-12/schema"}
NAME={"type":"string","pattern":"^[a-z0-9](?:[a-z0-9_.-]{0,62}[a-z0-9_-])?$"}
SHA={"type":"string","pattern":"^[a-f0-9]{64}$"}
POINTER={"type":"string","minLength":1,"maxLength":640,"pattern":r"^/(?:[^~]|~[01])*$"}
I=lambda a,b:{"type":"integer","minimum":a,"maximum":b}
S=lambda a,b:{"type":"string","minLength":a,"maxLength":b}
C=lambda x:{"const":x}
E=lambda *v:{"enum":list(v)}
N=C(None)
B={"type":"boolean"}
def obj(**properties):
    return dict(type="object",properties=properties,required=list(properties),additionalProperties=False)
def optional(base,extra):
    return {**base,"properties":{**base["properties"],**extra}}
def one(*a):
    return {"oneOf":list(a)}
def arr(items,lo,hi,unique=False):
    return {"type":"array","items":items,"minItems":lo,"maxItems":hi,**({"uniqueItems":True} if unique else {})}
def inventory(roles,rows,full=True):
    n=len(roles)
    return dict(arr(one(*rows) if len(rows)>1 else rows[0],n if full else 0,n,True),
                allOf=[{"contains":{"properties":{"role":C(r)},"required":["role"]},
                        "minContains":1,"maxContains":1} for r in roles]) if full else arr(one(*rows),0,n,True)

POLICY=one(obj(mode=C("exact"),max_error_um=C(0)),obj(mode=C("nearest-grid"),max_error_um=I(1,500)))
PROFILE=obj(mode=E("metric","inch-fraction","inch-decimal","dual-fraction","dual-decimal"),
            fraction_denominator=E(16,32,64),inch_decimal_places=I(2,6),metric_decimal_places=I(0,6),
            metric_unit=E("mm","cm","m"))
RATIO=obj(numerator={"type":"string","pattern":r"^-?(0|[1-9][0-9]{0,79})$"},
          denominator={"type":"string","pattern":r"^[1-9][0-9]{0,79}$"})
REC=obj(path=POINTER,quantity=E("length","angle"),source_value=S(1,64),
        source_unit=E("um","mm","cm","m","in","ft","ft-in","deg"),
        exact=RATIO,grid=E(1,10,20),normalized=I(-100000000,100000000),normalized_unit=E("mm","um","deg"),
        error=RATIO,absolute_error=RATIO,rounded=B)
NOR=obj(rounding=POLICY,records=arr(REC,1,4096,True),max_error_um=RATIO,count=I(1,4096),rounded_count=I(0,4096))
PRES=obj(count=I(1,4096),max_display_error=obj(length=RATIO,angle=RATIO,area=RATIO,volume=RATIO))
SCOPES={"normalize":"canonical-concept-preflight-only","present":"derived-shop-documents-only"}

def common(version):
    return dict(schema_version=C(1),request_id=NAME,target_operation=C(OPS[version]),
                target_task_schema_version=C(version))
def inputs(v,sizes=False):
    caps=CAPS[v]
    return inventory(caps,[obj(role=C(r),path=NAME,sha256=SHA,**({"size":I(1,n)} if sizes else {})) for r,n in caps.items()])

def artifact(role,suffix,maxsize=8<<20):
    return obj(role=C(role),path=C(role+suffix),sha256=SHA,size=I(1,maxsize),
               media_type=C({".json":"application/json",".svg":"image/svg+xml",".csv":"text/csv"}[suffix]))

def artifacts(v):
    allfiles={"bom-shop":".csv","drawing-shop":".svg","drawing-dimensions":".csv",
              "drawing-legend":".svg","display-ledger":".json"}
    if v!=1:
        allfiles["cutlist-shop"]=".csv"
    if v in (3,5):
        allfiles.update({"machining-shop":".csv","fit-shop":".csv"})
    return inventory(allfiles,[artifact(name,suffix) for name,suffix in allfiles.items()])

def receipt(command):
    stable=dict(command=C(command),scope=C(SCOPES[command]),processes=C([]))
    good=dict(**stable,request_sha256=SHA,request_size=I(1,256<<10),status=C("success"),code=C("OK"))
    would=[]
    for v in OPS:
        keys={**common(v),**good}
        if command=="normalize":
            con=artifact("concept",".json",65536)
            would.append(obj(**keys,artifacts=arr(con,1,1),concept=con,measurements=NOR))
        else:
            would.append(obj(**keys,artifacts=artifacts(v),inputs=inputs(v,True),
                             concept_sha256=SHA,cad_manifest_sha256=SHA,profile=PROFILE,measurements=PRES))
    bad=obj(**stable,schema_version=C(1),request_id=one(NAME,N),request_sha256=one(SHA,N),
            request_size=one(I(1,256<<10),N),target_operation=E(*OPS.values(),None),
            target_task_schema_version=E(*OPS.keys(),None),
            status=E("invalid_input","unsupported","failed","timeout","blocked"),code=S(1,96),artifacts=C([]))
    return one(*would,optional(bad,{"field_path":POINTER,"underlying_code":S(1,96)}))

def generate():
    return {
      "measurement-normalize-request-v1":one(*(obj(**common(v),rounding=POLICY,concept=concept_projection(v)) for v in OPS)),
      "measurement-present-request-v1":one(*(obj(**common(v),profile=PROFILE,inputs=inputs(v)) for v in OPS)),
      "measurement-normalization-receipt-v1":receipt("normalize"),
      "measurement-presentation-receipt-v1":receipt("present"),
    }
if __name__=="__main__":
    for k,v in generate().items():
        p=DIR/(k+".schema.json")
        b=json.dumps({**META,**v},sort_keys=True,separators=(",",":"),allow_nan=False)+"\n"
        if sys.argv[1:]==["--write"]:
            p.write_text(b,encoding="utf-8")
        elif sys.argv[1:] or p.read_text(encoding="utf-8")!=b:
            raise SystemExit("schema drift: "+k)
