"""Normalize explicit measurements and present accepted CAD without rebuilding it."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from ..contracts import JobError, bounded, local_artifact, read_root, require, sha, shape, unique
from ..joinery_scene import basename, digest
from .ingress import OPS, V2_OP, V3_OP, normalize, verify_normalization
from .numbers import profile as profile_check
from .source import CAPS, ROLES, verify
from .ledger import Ledger
from .shop_drawing import drawings
from .shop_tables import tables
from .verification import verify_ledger, verify_final_drawing

REQ_LIMIT=256<<10
TOTAL_LIMIT=16<<20
FILE_LIMIT=8<<20
MARKERS={"normalize":"normalization.json","present":"presentation.json"}
SCOPES={"normalize":"canonical-concept-preflight-only","present":"derived-shop-documents-only"}
PROFILES=("metric","inch-fraction","inch-decimal","dual-fraction","dual-decimal")
BASE_FILES={"bom-shop.csv","drawing-shop.svg","drawing-dimensions.csv","drawing-legend.svg","display-ledger.json"}
STATUS={"success":0,"invalid_input":2,"unsupported":3,"failed":4,"timeout":5,"blocked":6}

def encode(doc):
    return (json.dumps(doc,sort_keys=True,indent=2,ensure_ascii=True,allow_nan=False)+"\n").encode()

def failed(code,status="invalid_input"):
    raise JobError(status,code)

def expected_files(version):
    return BASE_FILES|({"cutlist-shop.csv"} if version!=1 else set())|({"fit-shop.csv","machining-shop.csv"} if version in (3,5) else set())

def parsed(raw):
    def integer(s):
        require(len(s)<=20,"INVALID_MEASUREMENT_REQUEST")
        return int(s)
    def nofloat(s):
        failed("INVALID_MEASUREMENT_REQUEST")
    try:
        req=json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_int=integer,
                       parse_float=nofloat,parse_constant=nofloat)
    except (UnicodeError,json.JSONDecodeError,RecursionError,ValueError):
        failed("INVALID_MEASUREMENT_REQUEST")
    work=[(req,1)]
    while work:
        value,depth=work.pop()
        require(depth<=32,"INVALID_MEASUREMENT_REQUEST")
        if type(value) is dict:
            work.extend((x,depth+1) for x in value.values())
        elif type(value) is list:
            work.extend((x,depth+1) for x in value)
    return req

def request_envelope(req,command):
    shape(req,("schema_version","request_id","target_operation","target_task_schema_version",
               *(("rounding","concept") if command=="normalize" else ("profile","inputs"))),
          "INVALID_MEASUREMENT_REQUEST")
    require(type(req["schema_version"]) is int and req["schema_version"] in (1,2,3) and basename(req["request_id"]),
            "INVALID_MEASUREMENT_REQUEST")
    ver=req["target_task_schema_version"]
    op=req["target_operation"]
    if type(ver) is not int or type(op) is not str or (OPS.get(ver) if req["schema_version"]==1 else {(2,7):V2_OP,(3,9):V3_OP}.get((req["schema_version"],ver)))!=op:
        failed("UNSUPPORTED_MEASUREMENT_TARGET","unsupported")
    return ver

def checked_input(source,cap,approval,code):
    content=bounded(source,cap)
    require(bool(content),"ARTIFACT_SIZE")
    d=hashlib.sha256(content).hexdigest()
    require(d==approval,code)
    return content,(d,len(content))

def validated_rows(req,limits,request_name):
    found=req["inputs"]
    require(type(found) is list and len(found)==len(limits),"INVALID_MEASUREMENT_REQUEST")
    for row in found:
        shape(row,("role","path","sha256"),"INVALID_MEASUREMENT_REQUEST")
        require(type(row["role"]) is str and row["role"] in limits
                and basename(row["path"]) and digest(row["sha256"]) and row["path"]!=request_name,
                "INVALID_MEASUREMENT_REQUEST")
    require({r["role"] for r in found}==set(limits) and len({r["path"] for r in found})==len(found),
            "INVALID_MEASUREMENT_REQUEST")
    return found

def artifact(path,limit):
    d,n=sha(path,limit)
    media={".json":"application/json",".csv":"text/csv",".svg":"image/svg+xml"}[path.suffix]
    return dict(role=path.stem,path=path.name,sha256=d,size=n,media_type=media)

def mutable_check(paths):
    try:
        intact=all(sha(p,cap)==identity for p,cap,identity in paths)
    except (OSError,JobError):
        intact=False
    if not intact:
        failed("SOURCE_MUTATED","failed")

def present(args,req,ver,work,root,identities):
    settings=profile_check(req["profile"])
    if ver==9:
        from .profile_presentation import CAPS as limits, ROLES as roles
    elif ver==7:
        from .angled_presentation import CAPS as limits, ROLES as roles
    else:
        limits,roles=CAPS[ver],ROLES[ver]
    configured={"concept":"concept.json","cad-manifest":"result.json",**roles}
    staged={}
    ids={}
    saved=[]
    sum_bytes=identities[0][2][1]
    for row in validated_rows(req,limits,args.request):
        role=row["role"]
        cap=limits[role]
        if role=="concept":
            require(row["sha256"]==args.approved_concept,"UNAPPROVED_CONCEPT")
        if role=="cad-manifest":
            require(row["sha256"]==args.approved_cad_manifest,"UNAPPROVED_CAD_MANIFEST")
        original=local_artifact(root,row["path"])
        data,values=checked_input(original,cap,row["sha256"],"INPUT_HASH_MISMATCH")
        sum_bytes+=values[1]
        require(sum_bytes<=TOTAL_LIMIT,"ARTIFACT_TOTAL_LIMIT")
        stage=work/configured[role]
        with stage.open("xb") as f:
            f.write(data)
        staged[role]=stage
        ids[role]=values
        identities.extend(((original,cap,values),(stage,cap,values)))
        saved.append({**row,"size":values[1]})
    mutable_check(identities)
    if ver in (7,9):
        if ver==9:
            from .profile_presentation import present as present_v2
        else:
            from .angled_presentation import present as present_v2
        docs, summary=present_v2(staged,ids,settings,args.approved_concept,args.approved_cad_manifest)
        return docs,dict(inputs=saved,profile=settings,concept_sha256=ids["concept"][0],
                         cad_manifest_sha256=ids["cad-manifest"][0],measurements=summary)
    model=verify(ver,staged,ids,args.approved_concept,args.approved_cad_manifest)
    ledger=Ledger(settings)
    csv_docs=tables(ver,staged,model,ledger)
    svg_docs=drawings(ver,staged,model,ledger)
    if set(csv_docs)&set(svg_docs):
        failed("PRESENTATION_VALIDATION","failed")
    data=ledger.data()
    docs={**csv_docs,**svg_docs,"display-ledger.json":encode(data)}
    if set(docs)!=expected_files(ver):
        failed("PRESENTATION_VALIDATION","failed")
    verify_ledger(data,docs,staged)
    verify_final_drawing(ver,staged,model,data,docs)
    return docs,dict(inputs=saved,profile=settings,concept_sha256=ids["concept"][0],
                     cad_manifest_sha256=ids["cad-manifest"][0],measurements=ledger.summary())

def txn(args,result):
    inp=read_root(args.input_root)
    out=read_root(args.output_root)
    require(inp!=out and inp not in out.parents and out not in inp.parents,"OVERLAPPING_ROOTS")
    p=local_artifact(inp,args.request)
    require(digest(args.approved_request),"UNAPPROVED_REQUEST")
    raw,binding=checked_input(p,REQ_LIMIT,args.approved_request,"UNAPPROVED_REQUEST")
    result.update(request_sha256=binding[0],request_size=binding[1])
    req=parsed(raw)
    if type(req) is dict and type(req.get("schema_version")) is int and req["schema_version"] in (2,3):
        result["schema_version"]=req["schema_version"]
    ver=request_envelope(req,args.cmd)
    rid=req["request_id"]
    result.update(request_id=rid,target_operation={7:V2_OP,9:V3_OP}.get(ver,OPS.get(ver)),target_task_schema_version=ver)
    final=local_artifact(out,rid)
    if final.exists() or final.is_symlink():
        failed("OUTPUT_EXISTS","blocked")
    with tempfile.TemporaryDirectory(prefix=".measurement-",dir=out) as name:
        temp=Path(name)
        work=temp/"inputs"
        work.mkdir()
        staged_req=temp/"approved-request.json"
        staged_req.write_bytes(raw)
        ids=[(p,REQ_LIMIT,binding),(staged_req,REQ_LIMIT,binding)]
        mutable_check(ids)
        if args.cmd=="normalize":
            canon,measures=normalize(req)
            if type(canon) is not bytes or not 0<len(canon)<=65536:
                failed("ARTIFACT_SIZE")
            staged_canon=temp/"canonical.json"
            staged_canon.write_bytes(canon)
            canon_id=(hashlib.sha256(canon).hexdigest(),len(canon))
            ids.append((staged_canon,65536,canon_id))
            verified=verify_normalization(req,staged_canon.read_bytes(),measures)
            if verified is False:
                failed("NORMALIZATION_VALIDATION","failed")
            docs={"concept.json":canon}
            other={"measurements":measures}
        else:
            docs,other=present(args,req,ver,work,inp,ids)
        mutable_check(ids)
        if len(docs)>12 or sum(len(x) for x in docs.values())>TOTAL_LIMIT or any(
                type(x) is not bytes or not 0<len(x)<=FILE_LIMIT for x in docs.values()):
            failed("ARTIFACT_TOTAL_LIMIT")
        reservations=[]
        for filename,data in sorted(docs.items()):
            file=temp/filename
            with file.open("xb") as f:
                f.write(data)
            r=artifact(file,FILE_LIMIT)
            ids.append((file,FILE_LIMIT,(r["sha256"],r["size"])))
            reservations.append(r)
        receipt={**result,**other,"status":"success","code":"OK","artifacts":reservations}
        if args.cmd=="normalize":
            receipt["concept"]=reservations[0]
        marker=temp/MARKERS[args.cmd]
        marker.write_bytes(encode(receipt))
        marker_id=sha(marker,TOTAL_LIMIT)
        ids.append((marker,TOTAL_LIMIT,marker_id))
        mutable_check(ids)
        if sum(a["size"] for a in reservations)+marker_id[1]>TOTAL_LIMIT:
            failed("ARTIFACT_TOTAL_LIMIT")
        try:
            final.mkdir(mode=0o700)
        except FileExistsError:
            failed("OUTPUT_EXISTS","blocked")
        try:
            for r in reservations:
                (temp/r["path"]).replace(final/r["path"])
            # Recheck the original and staged inputs and the published pre-marker bytes.
            mutable_check([v for v in ids if v[0] not in {temp/r["path"] for r in reservations}]+[
                (final/r["path"],FILE_LIMIT,(r["sha256"],r["size"])) for r in reservations])
            marker.replace(final/MARKERS[args.cmd])
        except BaseException:
            shutil.rmtree(final)
            raise
    result.update(receipt)

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    sub=cli.add_subparsers(dest="cmd",required=True)
    sub.add_parser("capabilities")
    sub.add_parser("capabilities-v2")
    sub.add_parser("capabilities-v3")
    for c in MARKERS:
        p=sub.add_parser(c)
        for flag in ("request","input-root","output-root","approved-request"):
            p.add_argument("--"+flag,required=True)
        if c=="present":
            p.add_argument("--approved-concept",required=True)
            p.add_argument("--approved-cad-manifest",required=True)
    a=cli.parse_args()
    if a.cmd=="capabilities-v3":
        print(json.dumps({"schema_version":3,"targets":[{"operation":V3_OP,"task_schema_version":9}],"profiles":list(PROFILES)},sort_keys=True))
        return 0
    if a.cmd=="capabilities-v2":
        print(json.dumps({"schema_version":2,"targets":[{"operation":V2_OP,"task_schema_version":7}],
                          "profiles":list(PROFILES)},sort_keys=True))
        return 0
    if a.cmd=="capabilities":
        print(json.dumps({"schema_version":1,"targets":[{"operation":op,"task_schema_version":v}
              for v,op in sorted(OPS.items())],"profiles":list(PROFILES)},sort_keys=True))
        return 0
    result=dict(schema_version=1,command=a.cmd,request_id=None,request_sha256=None,request_size=None,
                target_operation=None,target_task_schema_version=None,status="failed",code="UNPROVEN",
                scope=SCOPES[a.cmd],artifacts=[],processes=[])
    try:
        txn(a,result)
    except JobError as e:
        result.update(status=e.status,code=e.code)
        for key,oldkey in (("field_path","field_path"),("underlying_code","underlying_code")):
            found=getattr(e,oldkey,None)
            if type(found) is str and len(found)<=640 and (key=="field_path" and found.startswith("/") or
                key=="underlying_code" and all(c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_" for c in found)):
                result[key]=found
    except (FileNotFoundError,NotADirectoryError):
        result.update(status="invalid_input",code="MISSING_INPUT")
    except (OSError,ValueError,ArithmeticError,KeyError,TypeError,RecursionError):
        result.update(status="failed",code="MEASUREMENT_VALIDATION")
    except KeyboardInterrupt:
        result.update(status="failed",code="INTERRUPTED")
    print(json.dumps(result,sort_keys=True,allow_nan=False))
    return STATUS[result["status"]]

if __name__=="__main__":
    raise SystemExit(main())
