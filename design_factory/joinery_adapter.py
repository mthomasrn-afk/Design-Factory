"""Bind independent B-03 exchange and native proofs to the CLI transaction."""
import math
from .contracts import JobError, json_load, sha
from .joinery_contract import CHECKS, ROLES, VERSION
from .joinery_oracle import verify_exchange

def assess(metrics, expected):
    if not isinstance(metrics,dict) or set(metrics)!={"tool_version","checks","native","step","native_contacts","step_contacts"}:
        raise ValueError("unexpected verifier record")
    if metrics["tool_version"]!=VERSION:
        raise JobError("blocked","UNSUPPORTED_NATIVE_VERSION")
    if metrics["checks"]!=list(CHECKS[3:10]):
        raise ValueError("unexpected verifier checks")
    def numeric(v,lo,hi):
        return type(v) in (int,float) and math.isfinite(v) and lo<=v<=hi
    def measurement(m,p,extra=()):
        if type(m) is not dict or set(m)!=set(("bounds_mm","volume_mm3","missing_mm3","excess_mm3","coverage_um2",*extra)):
            raise ValueError("unexpected geometry metrics")
        bounds=m["bounds_mm"]
        want=p["volume"]/10**9
        tol=min(.1,max(.001,1e-10*want))
        area=str(sum((z-x)*(w-y) for _,_,_,x,y,z,w in p["patches"]))
        if (type(bounds) is not list or len(bounds)!=6 or
                not all(numeric(v,x/1000-.001,x/1000+.001) for v,x in zip(bounds,p["bounds"]))
                or not numeric(m["volume_mm3"],want-tol,want+tol)
                or not numeric(m["missing_mm3"],0,tol) or not numeric(m["excess_mm3"],0,tol)
                or m["coverage_um2"]!=area):
            raise ValueError("native measurements do not bind oracle solid")
    for key in ("native","step"):
        grouped=metrics[key]
        if type(grouped) is not dict or set(grouped)!=set(expected["parts"]):
            raise ValueError("unexpected part metric IDs")
        for pid,want in expected["parts"].items():
            m=grouped[pid]
            measurement(m,want,("stages",) if key=="native" else ())
            if key=="native":
                if type(m["stages"]) is not list or len(m["stages"])!=len(want["stages"]):
                    raise ValueError("unexpected stage metrics")
                for stage,reference in zip(m["stages"],want["stages"]):
                    measurement(stage,reference)
        contacts=metrics[key+"_contacts"]
        if type(contacts) is not dict or set(contacts)!={"pairs","joints"}:
            raise ValueError("unexpected contact metrics")
        pairs=contacts["pairs"]
        if type(pairs) is not list or len(pairs)!=len(expected["pairs"]):
            raise ValueError("possible missing native pair")
        for row,want in zip(pairs,expected["pairs"]):
            if (type(row) is not dict or set(row)!={"part_ids","intersection_mm3","face_contact_area_um2"}
                    or row["part_ids"]!=want["part_ids"] or not numeric(row["intersection_mm3"],0,.001)
                    or type(row["face_contact_area_um2"]) is not int
                    or row["face_contact_area_um2"]!=want["finished_face_contact_area_um2"]):
                raise ValueError("unexpected pair metrics")
        keys=("joint_id","walls","penetration_um","engaged_run_um")
        from .joinery_oracle import canonical
        if canonical(contacts["joints"])!=canonical([{k:r[k] for k in keys} for r in expected["joints"]]):
            raise ValueError("unexpected native joint fit")

def adapt(a,work,staged,generated,oracle,expected,limits,records,*,here,configure,execute,identity):
    python=configure(a.freecad_python)
    lib=configure(a.freecad_lib,True)
    if not (lib/"FreeCAD.so").is_file():
        raise JobError("blocked","MISSING_FREECAD_LIBRARY")
    original=sha(staged["concept"],65536)
    try:
        execute([python,"-B",here/"joinery_build.py",lib,generated,staged["concept"]],work,limits,records)
    except JobError as error:
        if (error.code=="WORKER_FAILED" and records[-1]["exit"]==64
                and any(line.startswith("UNSUPPORTED_NATIVE_VERSION: ") for line in records[-1]["log"].splitlines())):
            raise JobError("blocked","UNSUPPORTED_NATIVE_VERSION") from None
        raise
    if sha(staged["concept"],65536)!=original:
        raise JobError("failed","WORKER_MUTATED_INPUT")
    assets={role:generated/row[0] for role,row in ROLES.items()}
    if {p.name for p in generated.iterdir()}!={p.name for p in assets.values()}:
        raise JobError("failed","UNEXPECTED_ARTIFACT")
    before=identity(assets,limits["artifact_mib"]<<20)
    try:
        verify_exchange(generated,expected,oracle)
    except (JobError,OSError,ValueError,TypeError,ArithmeticError,SyntaxError,KeyError):
        raise JobError("failed","EXCHANGE_VALIDATION") from None
    verify=work/"verify"
    verify.mkdir()
    execute([python,"-B",here/"joinery_verify.py",lib,generated,staged["concept"],verify],work,limits,records)
    try:
        metrics=json_load(verify/"validation.json",1<<20)
        assess(metrics,oracle)
    except JobError as e:
        if e.status=="blocked": raise
        raise JobError("failed","NATIVE_VALIDATION") from None
    except (OSError,ValueError,TypeError,KeyError,ArithmeticError):
        raise JobError("failed","NATIVE_VALIDATION") from None
    if identity(assets,limits["artifact_mib"]<<20)!=before:
        raise JobError("failed","VALIDATOR_MUTATED_ARTIFACT")
    if sha(staged["concept"],65536)!=original:
        raise JobError("failed","WORKER_MUTATED_INPUT")
    return assets,VERSION,list(CHECKS),dict(metrics,complexity=oracle["counts"])
