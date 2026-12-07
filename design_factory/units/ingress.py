"""Typed measurement boundary; the four inherited CAD validators remain authoritative."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path

from ..contracts import JobError, NAME, require, shape, validate_concept
from .. import joinery_contract as j3
from .. import joinery_oracle, oracle, practical_contract as j5, practical_oracle, stock_contract, stock_oracle
from .numbers import nearest, parse, ratio

OPS = {1: "freecad.build-table", 2: stock_contract.OP, 3: j3.OP,
       5: "freecad.build-practical-joinery-assembly"}
V2_OP = "freecad.build-angled-woodworking-assembly"
V3_OP = "freecad.build-profile-woodworking-assembly"
SCHEMAS = {1: "concept-v1", 2: "stock-assembly-concept-v1",
           3: "joinery-assembly-concept-v1", 5: "practical-joinery-concept-v1"}
SCHEMA_ROOT = Path(__file__).resolve().parents[2] / "schemas"
REQUEST_KEYS = ("schema_version", "request_id", "target_operation", "target_task_schema_version",
                "rounding", "concept")
MAX_CONCEPT = 64 << 10
MAX_RECORDS = 4096

# Each rule: quantity, canonical unit, canonical grid, inclusive physical bounds
# expressed in canonical units, and vector width (0 for scalar).
def length(lo, hi=j3.MAX, grid=10, unit="um", vector=0):
    return ("length", unit, grid, lo, hi, vector)


V1 = {k: length(a, b, 1, "mm") for k, a, b in (
    ("top_width", 200, 1200), ("top_depth", 150, 900), ("top_thickness", 10, 64),
    ("leg_width", 15, 100), ("leg_height", 100, 900), ("inset", 0, 100))}
V2_BOARD = {**dict.fromkeys(stock_contract.DIMS, length(1, 4096, 1, "mm")),
            "position_mm": length(0, 4096, 1, "mm", 3)}
WOOD_BOARD = {**dict.fromkeys(j3.DIMS, length(j3.WEB)), "position_um": length(0, vector=3)}
V3_FEATURE = {"cross_start_um": length(0), "width_um": length(j3.WEB), "depth_um": length(j3.WEB)}
V3_TOOL = dict.fromkeys(("cut_width_um", "max_depth_um"), length(j3.WEB))
BASE_GAPS = dict.fromkeys(j3.JOINT[4:], length(0, 2000))
ANGLE = ("angle", "deg", 1, 90, 90, 0)
DIAMETER = length(j3.WEB, grid=20)
V5_FEATURE = {**V3_FEATURE,
              **dict.fromkeys(("length_um", "recess_depth_um"), length(j3.WEB)),
              **dict.fromkeys(("center_um", "origin_um", "lower_um"), length(0, vector=2)),
              "size_um": length(j3.WEB, vector=2),
              **dict.fromkeys(("row_pitch_um", "column_pitch_um"), length(0)),
              **dict.fromkeys(("diameter_um", "pilot_diameter_um", "mouth_diameter_um"), DIAMETER),
              "included_angle_deg": ANGLE}
V5_TOOL = {**V3_TOOL, "diameter_um": DIAMETER, "max_diameter_um": DIAMETER,
           "included_angle_deg": ANGLE}
V5_JOINT = {**BASE_GAPS, "gap_um": length(0, 2000), "tip_clearance_um": length(0, 2000),
            "side_clearance_um": length(0, 2000, vector=4),
            "radial_clearance_um": length(0, 2000, vector=2)}
V5_PIN = {"diameter_um": DIAMETER, "length_um": length(j3.WEB),
          "start_center_um": length(0, 2*j3.MAX, vector=3)}
RECESS_KINDS = {"hole_pattern", "counterbore", "countersink"}


def reject(code, path=None, *, detail=None, status="invalid_input"):
    e = JobError(status, code)
    if path is not None:
        e.field_path = pointer(path)
        e.path = e.field_path
    if detail is not None:
        e.legacy_code = detail
        e.detail_code = detail
        e.underlying_code = detail
    raise e


def pointer(path):
    return "".join("/"+str(k).replace("~", "~0").replace("/", "~1") for k in path)


def validate_target(req):
    if (type(req) is not dict or type(req.get("schema_version")) is not int or req["schema_version"] not in (1, 2, 3)
            or type(req.get("request_id")) is not str or not NAME.fullmatch(req["request_id"])
            or req["request_id"].endswith(".")):
        reject("INVALID_MEASUREMENT_REQUEST")
    v = req.get("target_task_schema_version")
    op = req.get("target_operation")
    if type(v) is not int or type(op) is not str:
        reject("INVALID_MEASUREMENT_REQUEST")
    if (OPS.get(v) if req["schema_version"]==1 else {(2,7):V2_OP,(3,9):V3_OP}.get((req["schema_version"],v))) != op:
        reject("UNSUPPORTED_MEASUREMENT_TARGET", status="unsupported")
    return v


def policy(rule):
    shape(rule, ("mode", "max_error_um"), "INVALID_MEASUREMENT_REQUEST")
    mode, budget = rule["mode"], rule["max_error_um"]
    require(type(budget) is int and ((mode == "exact" and budget == 0) or
            (mode == "nearest-grid" and 1 <= budget <= 500)), "INVALID_MEASUREMENT_REQUEST")
    return rule


def branch_fields(value, inventory, loc):
    k = value.get("kind") if type(value) is dict else None
    if type(k) is not str or k not in inventory:
        reject("INVALID_MEASUREMENT_REQUEST", loc+("kind",))
    return k, inventory[k]


def feature_rules(value, loc=()):
    k, declared = branch_fields(value, j5.FEATURE_FIELDS, loc)
    if k in RECESS_KINDS:
        term = value.get("termination")
        if term not in ("blind", "through"):
            reject("INVALID_MEASUREMENT_REQUEST", loc+("termination",))
        if term == "blind":
            declared = (*declared, "depth_um")
    if set(value) != {"feature_id", "kind", *declared}:
        reject("INVALID_MEASUREMENT_REQUEST", loc)
    result = {m: V5_FEATURE[m] for m in declared if m in V5_FEATURE}
    if k == "hole_pattern":
        for a in ("row", "column"):
            n = value.get("rows" if a == "row" else "columns")
            if type(n) is not int or not 1 <= n <= 8:
                reject("INVALID_MEASUREMENT_REQUEST", loc+(("rows" if a=="row" else "columns"),))
            result[a+"_pitch_um"] = length(0,0) if n==1 else length(j3.WEB)
    return result


def feature_fields(row):
    """Public path-group classification for verified practical edit parameters."""
    return {k: r[0] for k,r in feature_rules(row).items()}


def slots(value, rules, loc):
    if type(value) is not dict:
        reject("INVALID_MEASUREMENT_REQUEST", loc)
    for key, rule in rules.items():
        path = (*loc, key)
        if key not in value:
            reject("INVALID_MEASUREMENT_REQUEST", path)
        item = value[key]
        if rule[5]:
            if type(item) is not list or len(item) != rule[5]:
                reject("INVALID_MEASUREMENT_REQUEST", path)
            yield from ((path+(i,), rule, x) for i,x in enumerate(item))
        else:
            yield path,rule,item


def practical_edit_dimensions(row):
    return ((path, rule[0], value) for path,rule,value in slots(row, feature_rules(row), ()))


def plain(value, code, loc, depth=0):
    """Guard public Python API, as well as the bounded JSON front door."""
    if depth>32:
        reject(code,loc)
    t=type(value)
    if t is dict:
        if any(type(k) is not str for k in value):
            reject(code,loc)
        for k,x in value.items():
            # Unknown or unbounded keys do not get echoed into error pointers.
            plain(x,code,loc,depth+1)
    elif t is list:
        for x in value:
            plain(x,code,loc,depth+1)
    elif t is float:
        reject("INVALID_MEASUREMENT",loc)
    elif t not in (str,int,bool,type(None)) or t is int and value.bit_length()>128:
        reject("INVALID_MEASUREMENT",loc)


def roster(row, key, loc, cap):
    arr=row.get(key) if type(row) is dict else None
    if type(arr) is not list or len(arr)>cap:
        reject("INVALID_MEASUREMENT_REQUEST",loc+(key,))
    for i,item in enumerate(arr):
        path=loc+(key,i)
        if type(item) is not dict:
            reject("INVALID_MEASUREMENT_REQUEST",path)
        yield path,item


def dimensional_slots(v, concept):
    if type(concept) is not dict or concept.get("unit")!=("mm" if v in (1,2) else "um"):
        reject("INVALID_MEASUREMENT_REQUEST",("unit",))
    if v==9:
        from .profile_ingress import dimensional_slots as profile_slots
        yield from profile_slots(concept)
        return
    if v==7:
        from .angled_ingress import dimensional_slots as angled_slots
        yield from angled_slots(concept)
        return
    if v==1:
        yield from slots(concept,V1,())
        return
    for loc,p in roster(concept,"parts",(),16):
        yield from slots(p,V2_BOARD if v==2 else WOOD_BOARD,loc)
        if v!=2:
            for floc,f in roster(p,"features",loc,8):
                if v==5:
                    rules=feature_rules(f,floc)
                else:
                    if f.get("kind") not in ("dado","rabbet") or set(f)!=set(j3.FEATURE):
                        reject("INVALID_MEASUREMENT_REQUEST",floc)
                    rules=V3_FEATURE
                yield from slots(f,rules,floc)
    if v==2:
        return
    for loc,t in roster(concept,"tools",(),12 if v==5 else 8):
        if v==5:
            _,fields=branch_fields(t,j5.DIMENSIONS,loc)
            if set(t)!={"kind","tool_id",*fields}:
                reject("INVALID_MEASUREMENT_REQUEST",loc)
            rules={k:V5_TOOL[k] for k in fields}
        else:
            if t.get("kind") not in ("straight_router_bit","dado_stack") or set(t)!=set(j3.TOOL):
                reject("INVALID_MEASUREMENT_REQUEST",loc)
            rules=V3_TOOL
        yield from slots(t,rules,loc)
    for loc,t in roster(concept,"joints",(),32):
        if v==5:
            k,fields=branch_fields(t,j5.JOINT_FIELDS,loc)
            if set(t)!={"kind","joint_id",*fields}:
                reject("INVALID_MEASUREMENT_REQUEST",loc)
            rules={k:V5_JOINT[k] for k in fields if k in V5_JOINT}
            if k=="dowel_fit":
                rules["tip_clearance_um"]=length(0,2000,vector=2)
        else:
            if set(t)!=set(j3.JOINT):
                reject("INVALID_MEASUREMENT_REQUEST",loc)
            rules=BASE_GAPS
        yield from slots(t,rules,loc)
    if v==5:
        for loc,p in roster(concept,"pins",(),8):
            if set(p)!=set(j5.PINS):
                reject("INVALID_MEASUREMENT_REQUEST",loc)
            yield from slots(p,V5_PIN,loc)


def _physical(raw,quantity,unit,path):
    factor = 1000 if unit=="mm" else 1
    if type(raw) is int:
        return Fraction(raw*factor),str(raw),unit
    if type(raw) is not str:
        reject("INVALID_MEASUREMENT",path)
    try:
        value=parse(raw,quantity)
    except JobError as e:
        reject(e.code,path,status=e.status)
    # Parsing has already certified syntax. Label the original supplied unit,
    # not a guessed unit based on a numeric magnitude.
    suffix=("in" if raw.endswith('"') else "ft" if raw.endswith("'") else raw.rsplit(" ",1)[-1])
    if suffix=="in" and (" ft " in raw or "' " in raw):
        suffix="ft-in"
    return value,raw,suffix


def _put(out,path,value):
    target=out
    for key in path[:-1]:
        target=target[key]
    target[path[-1]]=value


def _get(out,path):
    for key in path:
        out=out[key]
    return out


def canonical(data):
    return (json.dumps(data,sort_keys=True,indent=2,ensure_ascii=True,allow_nan=False)+"\n").encode("utf-8")


def geometry(v,data,raw):
    try:
        if v==9:
            from ..profile_contract import evaluate
            return evaluate(data)
        if v==7:
            from ..angled_oracle import derive
            return derive(data)
        if v==1:
            return oracle.expect(validate_concept(data))
        if v==2:
            return stock_oracle.expected(stock_contract.validate(data))
        if v==3:
            plan=joinery_oracle.evaluate(j3.validate(data))
            joinery_oracle.preflight(plan,sha256(raw).hexdigest())
            return plan
        return practical_oracle.evaluate(data)
    except JobError as e:
        reject("NORMALIZED_CONCEPT_INVALID",detail=e.code)
    except (TypeError,ValueError,KeyError,IndexError,OverflowError):
        reject("NORMALIZED_CONCEPT_INVALID",detail="INVALID_CONCEPT")


def _stage(req):
    shape(req,REQUEST_KEYS,"INVALID_MEASUREMENT_REQUEST")
    v=validate_target(req)
    rounding=policy(req["rounding"])
    raw=req["concept"]
    plain(raw,"INVALID_MEASUREMENT_REQUEST",())
    if v in (7,9) and len(canonical(raw))>MAX_CONCEPT:
        reject("MEASUREMENT_LIMIT")
    return v,rounding,raw


def _receipt(path,quantity,source,source_unit,q,grid,integer,unit,e):
    return dict(path=pointer(path),quantity=quantity,source_value=source,source_unit=source_unit,
                exact=ratio(q),grid=grid,normalized=integer,normalized_unit=unit,
                error=ratio(e),absolute_error=ratio(abs(e)),rounded=bool(e))


def normalize(req):
    v,rounding,raw=_stage(req)
    out=deepcopy(raw)
    records=[]
    max_error=Fraction()
    for path,(qty,unit,grid,lo,hi,_),val in dimensional_slots(v,raw):
        if len(records)>=MAX_RECORDS:
            reject("MEASUREMENT_LIMIT")
        q,source,source_unit=_physical(val,qty,unit,path)
        factor=1000 if unit=="mm" else 1
        if not lo*factor<=q<=hi*factor:
            reject("MEASUREMENT_RANGE",path)
        scoped=q/factor
        if (scoped/grid).denominator==1:
            converted=int(scoped)
        elif rounding["mode"]=="exact" or qty!="length":
            reject("NONREPRESENTABLE_DIMENSION",path)
        else:
            converted=nearest(scoped,grid)
        e=converted*factor-q
        if abs(e)>rounding["max_error_um"]:
            reject("ROUNDING_LIMIT",path)
        if not lo<=converted<=hi:
            reject("MEASUREMENT_RANGE",path)
        _put(out,path,converted)
        records.append(_receipt(path,qty,source,source_unit,q,grid,converted,unit,e))
        if qty=="length":
            max_error=max(max_error,abs(e))
    packed=canonical(out)
    if len(packed)>MAX_CONCEPT:
        reject("MEASUREMENT_LIMIT")
    # Validate bytes as read back, not just a producer's mutable Python object.
    geometry(v,json.loads(packed),packed)
    records.sort(key=lambda a:a["path"])
    receipt=dict(rounding=deepcopy(rounding),records=records,max_error_um=ratio(max_error),
                 count=len(records),rounded_count=sum(r["rounded"] for r in records))
    return packed,receipt


def verify_normalization(req, packed, measurements):
    """Readback verifier with independent integer half-tie calculation."""
    def proof(ok):
        if not ok:
            reject("NORMALIZATION_RECEIPT_MISMATCH",status="failed")
    v,rounding,raw=_stage(req)
    proof(type(packed) is bytes and len(packed)<=MAX_CONCEPT)
    try:
        observed=json.loads(packed)
        proof(canonical(observed)==packed)
        reconstructed=deepcopy(observed)
        expected={}
        target={}
        max_abs=Fraction()
        rounded_count=0
        for path,(qty,unit,grid,lo,hi,_),source_value in dimensional_slots(v,raw):
            q,source,source_unit=_physical(source_value,qty,unit,path)
            scale=1000 if unit=="mm" else 1
            num,den=q.numerator,q.denominator*scale*grid
            magnitude,remainder=divmod(abs(num),den)
            if remainder and (rounding["mode"]=="exact" or qty!="length"):
                proof(False)
            wanted=(-1 if num<0 else 1)*(magnitude+(2*remainder>=den))*grid
            actual=_get(observed,path)
            error=actual*scale-q if type(actual) is int else Fraction()
            proof(type(actual) is int and wanted==actual and lo<=actual<=hi and
                  lo*scale<=q<=hi*scale and abs(error)<=rounding["max_error_um"])
            _put(reconstructed,path,source_value)
            expected[pointer(path)]=_receipt(path,qty,source,source_unit,q,grid,wanted,unit,error)
            max_abs=max(max_abs,abs(error)) if qty=="length" else max_abs
            rounded_count+=bool(error)
        proof(canonical(raw)==canonical(reconstructed))
        expected_values=[expected[k] for k in sorted(expected)]
        proof(canonical(measurements)==canonical(dict(
            rounding=rounding,records=expected_values,max_error_um=ratio(max_abs),
            count=len(expected),rounded_count=rounded_count)))
    except (KeyError,TypeError,ValueError,IndexError):
        proof(False)
    return True


DIGIT=r"(?:0|[1-9][0-9]{0,8})"
DECIMAL=DIGIT+r"(?:\.[0-9]{1,9})?"
FRAC=DIGIT+"/"+DIGIT
IMPERIAL=rf"(?:{DECIMAL}|{FRAC}|{DIGIT}[ -]{FRAC})"
LENGTH_TEXT=rf'^[+-]?(?:{DECIMAL} (?:um|mm|cm|m)|{IMPERIAL}(?: in| ft|"|\x27)|{DIGIT}(?: ft|\x27) {IMPERIAL}(?: in|"))$(?![\s\S])'
ANGLE_TEXT=rf"^[+-]?{DIGIT} deg$(?![\s\S])"


def concept_projection(version):
    """Expand only inherited local refs, then project explicit dimension sites."""
    src=json.loads((SCHEMA_ROOT/(SCHEMAS[version]+".schema.json")).read_text(encoding="utf-8"))
    defs=src.get("$defs",{})
    def expand(x):
        if type(x) is dict and "$ref" in x:
            ref=x["$ref"]
            if len(x)!=1 or not ref.startswith("#/$defs/"):
                raise ValueError("unsupported inherited ref")
            return expand(defs[ref[len("#/$defs/"):]])
        if type(x) is dict:
            return {k:expand(v) for k,v in x.items() if k not in ("$schema","$defs")}
        if type(x) is list:
            return [expand(y) for y in x]
        return x
    root=expand(src)
    def selected(n,keys):
        if "oneOf" in n or "anyOf" in n:
            for branch in n.get("oneOf",n.get("anyOf",[])):
                selected(branch,keys)
            return
        props=n["properties"]
        for k in keys&set(props):
            old=props[k]
            node=old.get("items") if old.get("type")=="array" else old
            if node is None or (node.get("type")!="integer" and type(node.get("const")) is not int):
                raise ValueError("inherited dimensional schema drift: "+k)
            replacement={"oneOf":[node,{"type":"string","maxLength":64,
                              "pattern":ANGLE_TEXT if k=="included_angle_deg" else LENGTH_TEXT}]}
            if old.get("type")=="array":
                old["items"]=replacement
            else:
                props[k]=replacement
    if version==1:
        selected(root,V1.keys())
        return root
    p=root["properties"]
    board=p["parts"]["items"]
    selected(board,(V2_BOARD if version==2 else WOOD_BOARD).keys())
    if version>=3:
        selected(board["properties"]["features"]["items"],(V5_FEATURE if version==5 else V3_FEATURE).keys())
        selected(p["tools"]["items"],(V5_TOOL if version==5 else V3_TOOL).keys())
        selected(p["joints"]["items"],(V5_JOINT if version==5 else BASE_GAPS).keys())
    if version==5:
        selected(p["pins"]["items"],V5_PIN.keys())
    return root
