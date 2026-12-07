"""Closed v5/v6 orchestration wire. No native dependencies or caller-supplied worker."""
from fractions import Fraction
import hashlib
from itertools import combinations
import math
import struct
import time

from .contracts import JobError, bounded, json_load, require, sha, shape, write_json
from .joinery_scene import (basename, digest, numeric, successful_process, OUTPUTS as SCENE_FILES)
from .practical_oracle import evaluate, exchange, canonical

CAD_OP="freecad.build-practical-joinery-assembly"
SCENE_OP="blender.render-practical-joinery-assembly"
V5_ROLES={"native-cad":("assembly.FCStd","application/x-freecad","mm"),
          "step":("assembly.step","model/step","mm"),
          "practical-parts":("practical-parts.json","application/json","um"),
          "practical-mesh":("practical-mesh.json","application/json","um"),
          "practical-fit":("practical-fit.json","application/json","um"),
          "bom":("bom.csv","text/csv","mm"),"cutlist":("cutlist.csv","text/csv","mm"),
          "machining":("machining.csv","text/csv","mm"),"drawing":("drawing.svg","image/svg+xml","mm")}
V6_ROLES={r:(name,"application/x-blender" if name.endswith(".blend") else
                    "image/png" if name.endswith(".png") else "application/json",
                    None if name.endswith(".png") else "m") for r,name in SCENE_FILES.items()}
CAP={"concept":65536,"cad-manifest":2<<20,"practical-parts":1<<20,"practical-mesh":4<<20,"practical-fit":1<<20}
INPUTS={5:{"concept":CAP["concept"]},6:CAP}
ROLES={5:V5_ROLES,6:V6_ROLES}
OPS={5:CAD_OP,6:SCENE_OP}
LIMITS={"seconds":(1,90),"memory_mib":(256,6144),"artifact_mib":(1,64)}
CAD_CHECKS=tuple("practical-"+x for x in (
    "concept-geometry","fit-preflight","native-reopened","native-feature-history",
    "native-intermediate-solids","native-solid-equivalence","step-reopened",
    "step-solid-equivalence","native-step-fit","mesh-certified","schedules-drawing-verified",
    "inputs-artifacts-immutable"))
SCENE_CHECKS=tuple("practical-scene-"+x for x in (
    "lineage-verified","exchange-geometry-certified","upstream-native-step-assertions","render-headers",
    "two-native-scenes-reopened","identities-materials-features-and-lineage",
    "translation-units-topology-mesh-volume","exploded-grid-separation","camera-center-and-six-percent-frame",
    "studio-and-fixed-renderer","two-rgb-pngs-independent-rerender","scratch-camera-edit-and-explosion-inverse",
    "inputs-and-artifacts-immutable"))
TRACE=("concept_sha256","cad_manifest_sha256","cad_task_sha256","practical_parts_sha256",
       "practical_mesh_sha256","practical_fit_sha256","native_cad_sha256","step_sha256")
ENVELOPE=("schema_version","task_id","operation","task_sha256","status","code","inputs","artifacts",
          "processes","concept_sha256","tool_version","checks","measurements")
CAD_PIN="26.3.0"
BLENDER_PIN="4.5.17 LTS"

def task(raw,bound_version,task_filename):
    shape(raw,("schema_version","task_id","operation","concept_sha256","inputs","outputs","parameters","limits"))
    require(type(raw["schema_version"]) is int and raw["schema_version"]==bound_version and raw["operation"]==OPS[bound_version])
    require(basename(raw["task_id"]),"INVALID_TASK_ID")
    require(digest(raw["concept_sha256"]))
    require(raw["parameters"]=={"unit":"um"},"INVALID_UNITS")
    expected=INPUTS[bound_version]
    rows=raw["inputs"]
    require(type(rows) is list and len(rows)==len(expected))
    for row in rows:
        shape(row,("role","path","sha256"))
        require(type(row["role"]) is str and row["role"] in expected and basename(row["path"]) and
                row["path"]!=task_filename and digest(row["sha256"]))
    require({r["role"] for r in rows}==set(expected) and len({r["path"] for r in rows})==len(expected))
    outs=raw["outputs"]
    require(type(outs) is list and all(type(o) is str for o in outs) and sorted(outs)==sorted(ROLES[bound_version]),
            "INVALID_OUTPUT_ROLES")
    limits=raw["limits"]
    shape(limits,LIMITS)
    for k,(lo,hi) in LIMITS.items():
        require(type(limits[k]) is int and lo<=limits[k]<=hi,"INVALID_LIMIT")
    return raw

def fail(code, status="failed"):
    raise JobError(status,code)

def close_number(x,value,eps):
    return numeric(x,value-eps,value+eps)

def xyz(row):
    return row[:3],row[3:]

def boxv(box):
    return math.prod(box[i+3]-box[i] for i in range(3))

PI=Fraction(314159265358979323846,10**20)
PI_UP=PI+Fraction(1,10**20)

def symbolic(v):
    if not (type(v) in (tuple,list) and len(v)==3):
        raise ValueError("symbolic volume")
    a,b,c=map(int,v)
    return Fraction(a),Fraction(b,c)

def primitive_volume(p):
    if p["kind"]=="box":
        return Fraction(boxv(p["bounds_um"])),Fraction(0)
    r,s,h=(p[k] for k in ("radius_um","end_radius_um","length_um"))
    return Fraction(0),Fraction(h*(r*r+r*s+s*s),3)

def native_assess(receipt,model,cert):
    """Tie bounded native assertions to independently reconstructed model counts and intervals."""
    def demand(ok):
        if not ok:
            raise ValueError("practical CAD verifier receipt mismatch")
    demand(type(receipt) is dict and set(receipt)=={"tool_version","checks","native","step","native_contacts","step_contacts","mesh"})
    if receipt["tool_version"]!=CAD_PIN:
        fail("UNSUPPORTED_NATIVE_VERSION","blocked")
    demand(receipt["checks"]==list(CAD_CHECKS[2:9]) and canonical(receipt["mesh"])==canonical(cert))
    comps=model["components"]
    def body(record,bounds,v,component,cuts,more=()):
        demand(type(record) is dict and set(record)=={"bounds_mm","volume_mm3","missing_mm3","excess_mm3","face_counts",*more})
        b=record["bounds_mm"]
        demand(type(b) is list and len(b)==6 and all(numeric(x,-.001,8192.001) for x in b) and
               all(b[i]<b[i+3] for i in range(3)))
        demand(all(close_number(x,w/1000,.001) for x,w in zip(b,bounds)))
        a,bv=v
        vlo,vhi=sorted(map(lambda x:float((a+bv*x)/10**9),(PI,PI_UP)))
        tol=min(.1,max(.001,1e-10*vhi))
        demand(vlo>0 and numeric(record["volume_mm3"],vlo-tol,vhi+tol) and
               numeric(record["missing_mm3"],0,tol) and numeric(record["excess_mm3"],0,tol))
        faces=record["face_counts"]
        demand(type(faces) is dict and set(faces)=={"plane","cylinder","cone"} and
               all(type(x) is int and 0<=x<=256 for x in faces.values()))
        # Every admitted round primitive leaves one full analytic lateral face.
        # Adjacent recess/pilot stations have distinct radii or surface types;
        # separate feature groups cannot intersect. No generic BRep assumption.
        from .practical_mesh import round_surfaces, planar_reference
        stage=dict(component,cuts=cuts)
        rounds=list(round_surfaces(stage))
        demand(all(faces[k]==sum(t==k for t,_ in rounds) for k in ("cylinder","cone")))
        # A plane descriptor may represent multiple disconnected OCC faces.
        # Positive circular rings are separate disks/annuli; negative rings
        # are holes. This is exact without rectangular cuts, and a necessary
        # lower bound otherwise (native proof checks the complete inventory).
        areas,_,rings=planar_reference(stage,rounds)
        minimum=sum(a>0 for a in areas.values())+sum(
            n for rs in rings.values() for n in rs.values() if n>0)
        demand(faces["plane"]>=minimum and
               (any(cut["kind"]=="box" for cut in cuts) or faces["plane"]==minimum))
    for native in ("native","step"):
        records=receipt[native]
        demand(type(records) is dict and set(records)==set(comps))
        for k,c in comps.items():
            body(records[k],c["finished_bounds_um"],symbolic(c["volume"]),c,c["cuts"],("stages",) if native=="native" else ())
            if native=="native":
                stages=records[k]["stages"]
                demand(type(stages) is list and len(stages)==len(c["cuts"])+1)
                a,b=symbolic(c["stock_volume"])
                body(stages[0],c["stock_bounds_um"],(a,b),c,[])
                for i,cut in enumerate(c["cuts"]):
                    av,bv=primitive_volume(cut)
                    a,b=a-av,b-bv
                    # Each admitted feature retains stock extrema; every prefix
                    # of these subtractive stages must retain them too.
                    body(stages[i+1],c["stock_bounds_um"],(a,b),c,c["cuts"][:i+1])
                demand((a,b)==symbolic(c["volume"]))
                demand({key:value for key,value in records[k].items() if key!="stages"}==stages[-1])
            else:
                # Both reopens compare against the same independently derived
                # native face inventory (not necessarily the same floats).
                demand(records[k]["face_counts"]==receipt["native"][k]["face_counts"])
        contacts=receipt[native+"_contacts"]
        demand(type(contacts) is dict and set(contacts)=={"pairs","joints"} and
               canonical(contacts["joints"])==canonical(model["joints"]))
        pairs=contacts["pairs"]
        pairs_expected=list(combinations(sorted(comps),2))
        demand(type(pairs) is list and len(pairs)==len(pairs_expected))
        for pair,w in zip(pairs,pairs_expected):
            demand(type(pair) is dict and set(pair)=={"component_ids","intersection_mm3"} and
                   pair["component_ids"]==list(w) and numeric(pair["intersection_mm3"],0,.001))

def validate_certificate(mesh,model,approved):
    from .practical_mesh import certify
    return certify(mesh,model,approved)

def trace_and_model(staged,ids,approved,manifest):
    f=ids["cad-manifest"][0]
    require(manifest==f,"UNAPPROVED_CAD_MANIFEST")
    def link(ok):
        require(ok,"PRACTICAL_LINEAGE_MISMATCH")
    try:
        cad=json_load(staged["cad-manifest"],CAP["cad-manifest"])
        shape(cad,ENVELOPE,"PRACTICAL_LINEAGE_MISMATCH")
        link(type(cad["schema_version"]) is int and cad["schema_version"]==5 and cad["operation"]==CAD_OP
             and basename(cad["task_id"]) and digest(cad["task_sha256"]) and cad["status"]=="success" and
             cad["code"]=="OK" and cad["concept_sha256"]==approved and cad["tool_version"]==CAD_PIN and
             cad["checks"]==list(CAD_CHECKS))
        procs=cad["processes"]
        link(type(procs) is list and len(procs)==2 and all(successful_process(p) for p in procs))
        inputs=cad["inputs"]
        link(type(inputs) is list and len(inputs)==1)
        c=inputs[0]
        shape(c,("role","path","sha256","size"),"PRACTICAL_LINEAGE_MISMATCH")
        link(c["role"]=="concept" and basename(c["path"]) and type(c["size"]) is int and
             (c["sha256"],c["size"])==ids["concept"])
        assets=cad["artifacts"]
        link(type(assets) is list and len(assets)==len(V5_ROLES))
        ix={}
        for item in assets:
            shape(item,("role","path","sha256","size","media_type","unit"),"PRACTICAL_LINEAGE_MISMATCH")
            r=item["role"]
            link(type(r) is str and r in V5_ROLES and r not in ix and
                 (item["path"],item["media_type"],item["unit"])==V5_ROLES[r] and digest(item["sha256"]) and
                 type(item["size"]) is int and 0<item["size"]<=CAP.get(r,64<<20))
            ix[r]=item
        link(sum(x["size"] for x in assets)<=64<<20)
        link(all(ids[r]==(ix[r]["sha256"],ix[r]["size"]) for r in ("practical-parts","practical-fit","practical-mesh")))
    except (JobError,TypeError,KeyError,ValueError):
        fail("PRACTICAL_LINEAGE_MISMATCH","invalid_input")
    try:
        model=evaluate(json_load(staged["concept"],65536))
        for r,b in exchange(model,approved).items():
            require(bounded(staged[r],CAP[r])==b,"PRACTICAL_GEOMETRY_MISMATCH")
        mesh=json_load(staged["practical-mesh"],CAP["practical-mesh"])
        cert=validate_certificate(mesh,model,approved)
    except (JobError,ValueError,TypeError,KeyError,ArithmeticError):
        fail("PRACTICAL_GEOMETRY_MISMATCH","invalid_input")
    try:
        mt=cad["measurements"]
        shape(mt,("tool_version","checks","native","step","native_contacts","step_contacts","mesh",
                  "complexity","preflight_seconds"),"PRACTICAL_LINEAGE_MISMATCH")
        link(canonical(mt["complexity"])==canonical(model["counts"]) and numeric(mt["preflight_seconds"],0,90))
        native_assess({k:v for k,v in mt.items() if k not in ("complexity","preflight_seconds")},model,cert)
    except (JobError,TypeError,KeyError,ValueError,ArithmeticError):
        fail("PRACTICAL_LINEAGE_MISMATCH","invalid_input")
    return dict(zip(TRACE,(approved,f,cad["task_sha256"],*(ix[r]["sha256"] for r in
        ("practical-parts","practical-mesh","practical-fit","native-cad","step"))))),model,mesh,cert

def check_inputs(source_check,staged,ids,extras=(),*,caps=CAP):
    try:
        source_check()
        if any(sha(p,caps[k])!=ids[k] for k,p in staged.items()) or any(sha(p,cap)!=id0 for p,cap,id0 in extras):
            raise ValueError("changed")
    except (JobError,ValueError,OSError):
        fail("WORKER_MUTATED_INPUT")

def artifacts(gen,version,budget,identity):
    paths={r:gen/row[0] for r,row in ROLES[version].items()}
    if set(x.name for x in gen.iterdir())!={p.name for p in paths.values()}:
        fail("UNEXPECTED_ARTIFACT")
    return paths,identity(paths,budget)

def check_render_headers(paths):
    for r in ("assembled-render","exploded-render"):
        with paths[r].open("rb") as f:
            h=f.read(29)
        if (len(h)!=29 or h[:16]!=b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
                or struct.unpack(">IIBBBBB",h[16:])!=(480,360,8,2,0,0,0)):
            fail("PRACTICAL_SCENE_VALIDATION")

def adapt(a,work,staged,generated,limits,records,*,version,here,configure,execute,identity,source_check,source_ids):
    """Run the appropriate pinned producer and independent verifier in a sealed transaction."""
    def unchanged(extra=()):
        check_inputs(source_check,staged,source_ids,extra)
    start=time.perf_counter()
    budget=limits["artifact_mib"]<<20
    unchanged()
    approved=a.approved_concept
    scratch=work/"verify"
    scratch.mkdir()
    metrics_path=scratch/"validation.json"
    if version==5:
        concept=staged["concept"]
        model=evaluate(json_load(concept,65536))
        want=exchange(model,approved)
        interpreter=configure(a.freecad_python)
        lib=configure(a.freecad_lib,True)
        if not (lib/"FreeCAD.so").is_file():
            fail("MISSING_FREECAD_LIBRARY","blocked")
        producer=[interpreter,"-B",here/"practical_build.py",lib,generated,concept]
        verifier=[interpreter,"-B",here/"practical_verify.py",lib,generated,concept,metrics_path]
        extras=()
    else:
        from .practical_scene_plan import transport
        trace,model,mesh,cert=trace_and_model(staged,source_ids,approved,a.approved_cad_manifest)
        plan=transport(model,mesh,trace,cert)
        native=configure(a.blender)
        trace_file=work/"practical-trace.json"
        transport_file=work/"practical-transport.json"
        write_json(trace_file,trace)
        write_json(transport_file,plan)
        extras=tuple((p,n,sha(p,n)) for p,n in ((trace_file,65536),(transport_file,16<<20)))
        args=[native,"--background","--factory-startup","--disable-autoexec","--threads","2",
              "--python-exit-code","7","--python"]
        producer=[*args,here/"blender_practical_build.py","--",generated,transport_file]
        verifier=[*args,here/"blender_practical_verify.py","--",generated,staged["concept"],staged["practical-mesh"],
                  trace_file,scratch,metrics_path]
    unchanged(extras)
    preflight=round(time.perf_counter()-start,6)
    def invoke(argv):
        try:
            execute(argv,work,limits,records,scratch_mib=256 if version==6 else 0)
        except JobError as e:
            if version==5 and e.code=="WORKER_FAILED" and records[-1]["exit"]==64 and any(
                line.startswith("UNSUPPORTED_NATIVE_VERSION: ") for line in records[-1]["log"].splitlines()):
                fail("UNSUPPORTED_NATIVE_VERSION","blocked")
            raise
    try:
        invoke(producer)
    finally:
        unchanged(extras)
    paths,before=artifacts(generated,version,budget,identity)
    if version==5:
        try:
            for r,b in want.items():
                if bounded(paths[r],CAP[r])!=b:
                    raise ValueError("canonical CAD exchange")
            mesh=json_load(paths["practical-mesh"],CAP["practical-mesh"])
            cert=validate_certificate(mesh,model,approved)
            from .practical_emit import schedules
            for r,b in schedules(model).items():
                if r not in ("bom","cutlist","machining","drawing") or bounded(paths[r],1<<20)!=b:
                    raise ValueError("schedules")
        except (JobError,ValueError,TypeError,KeyError,ArithmeticError):
            fail("PRACTICAL_GEOMETRY_MISMATCH")
    else:
        check_render_headers(paths)
    unchanged(extras)
    try:
        invoke(verifier)
    finally:
        unchanged(extras)
        try:
            intact=artifacts(generated,version,budget,identity)[1]==before
        except (JobError,OSError):
            intact=False
        if not intact:
            fail("VALIDATOR_MUTATED_ARTIFACT")
    try:
        metrics=json_load(metrics_path,1<<20)
        if len(records)!=2 or not all(successful_process(p) for p in records):
            raise ValueError("process receipt")
        if version==5:
            native_assess(metrics,model,cert)
            return paths,CAD_PIN,list(CAD_CHECKS),dict(metrics,complexity=model["counts"],preflight_seconds=preflight)
        from .practical_scene_receipt import assess
        assess(metrics,plan)
        return paths,BLENDER_PIN,list(SCENE_CHECKS),dict(metrics,trace=trace,complexity=model["counts"],
                                                       preflight_seconds=preflight)
    except JobError as e:
        if e.status=="blocked":
            raise
        fail("PRACTICAL_NATIVE_VALIDATION" if version==5 else "PRACTICAL_SCENE_VALIDATION")
    except (OSError,ValueError,TypeError,KeyError,ArithmeticError):
        fail("PRACTICAL_NATIVE_VALIDATION" if version==5 else "PRACTICAL_SCENE_VALIDATION")
