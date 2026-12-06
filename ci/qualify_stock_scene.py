"""Reproduce the bounded B-02 native chain and preserve scoped CLI evidence."""
from __future__ import annotations
import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time
import zlib

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ci.qualify_stock import Lane as CadLane, dump, hash_bytes, sha
from tests.test_stock_scene import FROZEN_CASES, FROZEN_EXTREMA, oracle

OP="blender.render-stock-assembly"
ASSETS={"assembled-scene":"assembled.blend","assembled-render":"assembled.png",
        "exploded-scene":"exploded.blend","exploded-render":"exploded.png","scene-settings":"scene.json"}
INPUTS={"concept":"concept.json","cad-manifest":"cad-manifest.json","parts-mesh":"parts-mesh.json","parts":"parts.json"}
NATIVE="4.5.17 LTS"
def encode(value):
    return (json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()
def read(path):
    return json.loads(path.read_bytes())
def case_file(case):
    return ROOT/"examples"/(f"stock-scene-{case}.json" if case in ("remote","tight") else f"stock-{case}.json")

class Replay:
    def __init__(self,args,out):
        self.output=out.resolve()
        self.output.mkdir()
        self.intake=self.output/"intake"
        self.observed=self.output/"observed"
        self.intake.mkdir()
        self.observed.mkdir()
        self.blender=str(Path(args.blender).resolve()) if args.blender else None

    def cli(self,tag,rows,*,change_task=None,approve_concept=None,approve_cad=None,
            no_cad_approval=False,expected=None,mutate_input=None,worker=None,missing=False):
        job=self.intake/tag
        job.mkdir()
        for role,name in INPUTS.items():
            (job/name).write_bytes(rows[role])
        request={"schema_version":2,"task_id":tag,"operation":OP,
                 "parameters":{"unit":"mm"},"limits":{"seconds":80,"memory_mib":4096,"artifact_mib":48},
                 "concept_sha256":hash_bytes(rows["concept"]),"outputs":list(ASSETS),
                 "inputs":[{"role":r,"path":p,"sha256":hash_bytes(rows[r])} for r,p in INPUTS.items()]}
        if change_task:
            change_task(request)
        if mutate_input:
            mutate_input(job)
        dump(job/"task.json",request)
        args=[sys.executable,"-B","-m","design_factory","run","--task","task.json",
              "--input-root",str(job),"--output-root",str(self.observed),
              "--approved-concept",approve_concept or hash_bytes(rows["concept"])]
        if not no_cad_approval:
            args.extend(["--approved-cad-manifest",approve_cad or hash_bytes(rows["cad-manifest"])])
        if not missing:
            args.extend(["--blender",str(worker or self.blender)])
        try:
            r=subprocess.run(args,cwd=ROOT,capture_output=True,timeout=185)
        finally:
            if mutate_input:
                for role,path in INPUTS.items():
                    f=job/path
                    if f.is_symlink():
                        f.unlink()
                        f.write_bytes(rows[role])
        (self.observed/f"{tag}-stdout.json").write_bytes(r.stdout)
        (self.observed/f"{tag}-stderr.txt").write_bytes(r.stderr)
        result=json.loads(r.stdout)
        target=self.observed/tag
        if expected:
            rc,status,codes,pre=expected
            assert (r.returncode,result["status"])==(rc,status),(tag,result)
            assert result["code"] in codes,(tag,result)
            assert bool(result["processes"]) != pre and result["artifacts"]==[] and not target.exists(),(tag,result)
            return result
        assert (r.returncode,result["status"],result["code"])==(0,"success","OK"),(tag,result)
        assert result["schema_version"]==2 and result["operation"]==OP and result["task_id"]==tag
        assert result["tool_version"]==NATIVE and len(result["processes"])==2
        assert all(v["exit"]==0 and not v["timed_out"] for v in result["processes"])
        assert result["concept_sha256"]==hash_bytes(rows["concept"])
        assert {x["role"]:(x["path"],x["sha256"],x["size"]) for x in result["inputs"]}=={
            role:(path,hash_bytes(rows[role]),len(rows[role])) for role,path in INPUTS.items()}
        assert read(target/"result.json")==result and {p.name for p in target.iterdir()}==set(ASSETS.values())|{"result.json"}
        actual={x["role"]:x["path"] for x in result["artifacts"]}
        assert actual==ASSETS and len(result["artifacts"])==len(ASSETS)
        for x in result["artifacts"]:
            f=target/x["path"]
            assert f.is_file() and not f.is_symlink() and f.stat().st_size==x["size"] and sha(f)==x["sha256"]
        assert all((job/p).read_bytes()==rows[r] for r,p in INPUTS.items())
        return result

    def native_fault(self,tag,rows,mode,expected):
        # Only the test operator sets this wrapper; never exposed to a task.
        # Trusted local code mutates disposable outputs, not accepted product bytes.
        body=f"""#!{sys.executable}
from pathlib import Path
import json, os, subprocess, sys, time
argv=sys.argv[1:]
real={self.blender!r}
mode={mode!r}
if mode=='timeout':
    time.sleep(15)
    sys.exit(0)
script=Path(argv[argv.index('--python')+1]).stem
is_verify='verify' in script
if mode=='version' and is_verify:
    r=subprocess.run([real,*argv],check=False)
    if r.returncode:
        sys.exit(r.returncode)
    for arg in argv[argv.index('--')+1:]:
        target=Path(arg)/'validation.json'
        if target.is_file():
            data=json.loads(target.read_bytes())
            data['tool_version']='0.0.0'
            data['version']='0.0.0'
            target.write_text(json.dumps(data))
            break
    sys.exit(0)
if mode=='mutate' and is_verify:
    r=subprocess.run([real,*argv],check=False)
    if r.returncode:
        sys.exit(r.returncode)
    for arg in argv[argv.index('--')+1:]:
        scene=Path(arg)/'scene.json'
        if scene.is_file():
            scene.write_bytes(scene.read_bytes()+b' ')
            break
    sys.exit(0)
if (mode.startswith('adverse:') or mode in ('mutate','version')) and not is_verify:
    # Reuse a successfully sealed synthetic output rather than rerendering it for every fault.
    from shutil import copyfile
    original=Path({str(self.observed/"scene-cabinet")!r})
    target=next(Path(arg) for arg in argv[argv.index('--')+1:] if Path(arg).name=='artifacts')
    for f in original.iterdir():
        if f.name!='result.json':
            copyfile(f,target/f.name)
    fault=mode.partition(':')[2]
    if fault=='extra':
        (target/'extra.txt').write_bytes(b'not allowlisted')
    elif fault=='wrong-render':
        copyfile(target/'exploded.png',target/'assembled.png')
    elif fault=='wrong-blend':
        copyfile(target/'exploded.blend',target/'assembled.blend')
    elif fault=='bad-native':
        (target/'assembled.blend').write_bytes(b'invalid BLEND')
    elif fault=='aggregate-limit':
        with (target/'assembled.blend').open('r+b') as changed:
            changed.truncate(1<<20)
    elif fault in ('hidden-part','changed-geometry','wrong-camera'):
        # Open only a disposable generated fixture; deliberately change one
        # property. A failed mutation is not evidence of verifier rejection.
        model=target/'assembled.blend'
        operations={{
            'hidden-part': "scene.objects['part__shelf'].hide_render=True",
            'changed-geometry': "scene.objects['part__shelf'].data.vertices[0].co.x+=0.01",
            'wrong-camera': "scene.camera.data.ortho_scale*=0.5",
        }}
        expr=('import bpy; from pathlib import Path; '
              'p='+repr(str(model))+'; '
              'assert bpy.ops.wm.open_mainfile(filepath=p,load_ui=False,use_scripts=False)=={{"FINISHED"}}; '
              'scene=bpy.context.scene; '+operations[fault]+'; '
              'bpy.context.preferences.filepaths.save_version=0; '
              'assert bpy.ops.wm.save_as_mainfile(filepath=p,relative_remap=False)=={{"FINISHED"}}')
        subprocess.run([real,'--background','--factory-startup','--disable-autoexec',
                        '--threads','2','--python-exit-code','7','--python-expr',expr],check=True)
        print('B02_FAULT_MUTATION_COMPLETE:'+fault,flush=True)
    sys.exit(0)
os.execv(real,[real,*argv])
"""
        worker=self.output/f"worker-{tag}.py"
        worker.write_text(body,encoding="utf-8",newline="\n")
        worker.chmod(0o700)
        test_limits={"timeout":"seconds","adverse:aggregate-limit":"artifact_mib"}
        try:
            result=self.cli(tag,rows,worker=worker,expected=expected,
                            change_task=(lambda r:r["limits"].__setitem__(test_limits[mode],1)) if mode in test_limits else None)
            fault=mode.partition(":")[2]
            reasons={"hidden-part":"hidden, animated, instanced or distorted critical part",
                     "changed-geometry":"m-to-mm native stock vertex mismatch",
                     "wrong-camera":"scene.json camera mismatch"}
            if fault in reasons:
                producer, verifier=result["processes"]
                assert producer["exit"]==0 and not producer["timed_out"] and (
                    "B02_FAULT_MUTATION_COMPLETE:"+fault in producer["log"]),(tag,result)
                assert verifier["exit"]!=0 and not verifier["timed_out"] and (
                    reasons[fault] in verifier["log"]),(tag,result)
            return result
        finally:
            worker.unlink()

def cad_inputs(lane,case,repeat=False):
    basis=case_file(case).read_bytes()
    if repeat:
        same=json.loads(basis)
        same["parts"].reverse()
        encoded=encode(same)
        assert encoded!=basis
        basis=encoded
    name=f"upstream-{case}"+("-repeat" if repeat else "")
    r=lane.task(name,basis)
    assert r["tool_version"]=="26.3.0"
    folder=lane.outputs/name
    return {"concept":basis,"cad-manifest":(folder/"result.json").read_bytes(),
            "parts-mesh":(folder/"parts-mesh.json").read_bytes(),"parts":(folder/"parts.json").read_bytes()}

def original_roles(row):
    return {x["role"]:x for x in json.loads(row["cad-manifest"])["artifacts"]}

def png_inventory(path):
    raw=path.read_bytes()
    assert raw[:8]==b"\x89PNG\r\n\x1a\n"
    cursor=8
    payload=[]
    seen=[]
    while cursor<len(raw):
        assert cursor+12<=len(raw)
        n,tag=struct.unpack(">I4s",raw[cursor:cursor+8])
        end=cursor+12+n
        assert end<=len(raw)
        data=raw[cursor+8:cursor+8+n]
        crc,=struct.unpack(">I",raw[end-4:end])
        assert zlib.crc32(tag+data)&0xffffffff==crc
        if tag==b"IHDR":
            assert not seen and struct.unpack(">2I5B",data)==(480,360,8,2,0,0,0)
        if tag==b"IDAT":
            payload.append(data)
        if tag==b"IEND":
            assert n==0 and end==len(raw)
        seen.append(tag)
        cursor=end
    assert seen[0]==b"IHDR" and seen[-1]==b"IEND" and len(seen)<100
    extent=360*(1+480*3)
    dec=zlib.decompressobj()
    content=dec.decompress(b"".join(payload),extent+1)
    assert len(content)==extent and dec.eof and not dec.unused_data and not dec.unconsumed_tail
    assert all(content[i]<=4 for i in range(0,extent,1+480*3))
    return {"pixel_stream_sha256":hash_bytes(content),"png_file_sha256":hash_bytes(raw)}

def matrix_scene(replay,tag,case,rows,result):
    dst=replay.observed/tag
    settings=read(dst/"scene.json")
    upstream=original_roles(rows)
    trace={f"{role.replace('-','_')}_sha256":hash_bytes(raw) for role,raw in rows.items()}
    trace.update(native_cad_sha256=upstream["native-cad"]["sha256"],step_sha256=upstream["step"]["sha256"])
    assert settings["trace"]==trace,(tag,settings.get("trace"))
    expected=oracle(case)
    original={p["part_id"]:p for p in json.loads(rows["concept"])["parts"]}
    states=settings["states"]
    assert set(states)=={"assembled","exploded"}
    visual={}
    for state in ("assembled","exploded"):
        scenario=states[state]
        assert set(scenario)>={"camera","lights","parts"} and scenario["camera"] and scenario["lights"]
        parts=scenario["parts"]
        assert [r["part_id"] for r in parts]==sorted(expected)
        for r in parts:
            pid=r["part_id"]
            want=expected[pid]
            source=original[pid]
            displacement=(0,0,0) if state=="assembled" else want["displacement_mm"]
            expected_pos=[a+b for a,b in zip(source["position_mm"],displacement,strict=True)]
            assert r=={"part_id":pid,"material_id":want["material_id"],"grain_axis":want["grain_axis"],
                       "axis_permutation":want["axis_permutation"],"stock_dimensions_mm":list(want["stock_dimensions_mm"]),
                       "original_position_mm":source["position_mm"],"position_mm":expected_pos,
                       "displacement_mm":list(displacement),"inverse_displacement_mm":[-x for x in displacement]}, (tag,state,pid,r)
        native=dst/f"{state}.blend"
        with native.open("rb") as f:
            magic=f.read(8)
        assert magic.startswith(b"BLENDER") or magic[:4]==b"\x28\xb5\x2f\xfd" or magic[:2]==b"\x1f\x8b",(tag,state,magic)
        visual[state]=png_inventory(dst/f"{state}.png")
    assert len(set(r["png_file_sha256"] for r in visual.values()))==2
    return {"scene":settings,"image_digests":visual,"measurements":result["measurements"]}

def negative_matrix(replay,rows):
    issues={}
    def reject(name,*,data=None,rc=2,status="invalid_input",codes=("STOCK_LINEAGE_MISMATCH",),**kw):
        issues[name]=replay.cli("deny-"+name,data or rows,expected=(rc,status,codes,True),**kw)["code"]
    def alter_request(slot,value):
        return lambda req:req.__setitem__(slot,value)
    def meta_slot(role,slot,value):
        return lambda req:next(x for x in req["inputs"] if x["role"]==role).__setitem__(slot,value)
    def changed(role,fn,*,bind=False):
        case=dict(rows)
        candidate=json.loads(rows[role])
        fn(candidate)
        case[role]=encode(candidate)
        if bind and role in ("parts","parts-mesh"):
            manifest=json.loads(rows["cad-manifest"])
            marker=next(x for x in manifest["artifacts"] if x["role"]==role)
            marker.update(sha256=hash_bytes(case[role]),size=len(case[role]))
            case["cad-manifest"]=encode(manifest)
        return case
    reject("cad-approval",approve_cad="0"*64,codes=("UNAPPROVED_CAD_MANIFEST",))
    reject("cad-unapproved",no_cad_approval=True,codes=("UNAPPROVED_CAD_MANIFEST",))
    reject("concept-approval",approve_concept="0"*64,codes=("UNAPPROVED_CONCEPT",))
    reject("failed-manifest",data=changed("cad-manifest",lambda j:j.__setitem__("status","failed")))
    reject("old-manifest",data=changed("cad-manifest",lambda j:j.__setitem__("schema_version",1)))
    reject("wrong-manifest-op",data=changed("cad-manifest",lambda j:j.__setitem__("operation","freecad.build-table")))
    for label,field,val in (
        ("manifest-role","role","not-a-role"),("manifest-name","path","extra.json"),
        ("manifest-hash","sha256","9"*64),("manifest-size","size",123),("manifest-unit","unit","in"),
        ("manifest-media","media_type","text/plain")):
        reject(label,data=changed("cad-manifest",lambda j,k=field,v=val:
               next(x for x in j["artifacts"] if x["role"]=="parts").__setitem__(k,v)))
    reject("manifest-duplicate-role",data=changed("cad-manifest",lambda j:j["artifacts"].__setitem__(0,deepcopy(j["artifacts"][1]))))
    reject("path",change_task=meta_slot("parts","path","../parts.json"),codes=("INVALID_SCHEMA","INVALID_TASK_PATH"))
    reject("input-hash",change_task=meta_slot("parts","sha256","9"*64),codes=("INPUT_HASH_MISMATCH",))
    reject("task-v1",change_task=alter_request("schema_version",1),rc=3,status="unsupported",codes=("UNKNOWN_OPERATION",))
    reject("unknown-operation",change_task=alter_request("operation","blender.render-arbitrary"),rc=3,status="unsupported",codes=("UNKNOWN_OPERATION",))
    reject("duplicate-input-role",change_task=meta_slot("parts","role","parts-mesh"),codes=("INVALID_SCHEMA",))
    reject("output-role",change_task=alter_request("outputs",list(ASSETS)+["not-a-role"]),codes=("INVALID_OUTPUT_ROLES",))
    reject("limit",change_task=alter_request("limits",{"seconds":91,"memory_mib":4096,"artifact_mib":48}),codes=("INVALID_LIMIT",))
    reject("missing-blender",missing=True,rc=6,status="blocked",codes=("MISSING_TOOL",))
    def symlink(job):
        p=job/"parts.json"
        p.unlink()
        p.symlink_to("parts-mesh.json")
    reject("symlink",mutate_input=symlink,codes=("PATH_NOT_CANONICAL","UNSAFE_INPUT","PATH_ESCAPE"))
    def swap(j):
        p=j["parts"]
        p[0]["part_id"],p[1]["part_id"]=p[1]["part_id"],p[0]["part_id"]
    for label,role,fn in (
        ("rehashed-bounds","parts-mesh",lambda d:d["parts"][0]["vertices"][0].__setitem__(0,222)),
        ("rehashed-material","parts",lambda d:d["parts"][0].__setitem__("material_id","not-the-approved-one")),
        ("rehashed-grain","parts",lambda d:d["parts"][0].__setitem__("grain_axis","z")),
        ("rehashed-orientation","parts",lambda d:d["parts"][0].__setitem__("axis_permutation",["z","x","y"])),
        ("rehashed-swapped-ids","parts",swap)):
        reject(label,data=changed(role,fn,bind=True),codes=("STOCK_GEOMETRY_MISMATCH",))
    for label,raw,codes in (
        ("json-bad",b"{ broken",( "INVALID_JSON","STOCK_LINEAGE_MISMATCH")),
        ("json-duplicate",b'{"x":1,"x":2}',("DUPLICATE_FIELD","STOCK_LINEAGE_MISMATCH")),
        ("json-nonfinite",b'{"x":NaN}',("INVALID_NUMBER","STOCK_LINEAGE_MISMATCH")),
        ("json-oversize",b" "*((4<<20)+1),("ARTIFACT_SIZE","STOCK_LINEAGE_MISMATCH"))):
        reject(label,data={**rows,"cad-manifest":raw},codes=codes)
    return issues

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path)
    for opt in ("freecad-python","freecad-lib","blender"):
        ap.add_argument("--"+opt,required=True)
    args=ap.parse_args()
    start=time.monotonic()
    replay=Replay(args,args.output)
    cad_args=deepcopy(args)
    cad_args.output=replay.output/"fresh-stock-cad"
    cad=CadLane(cad_args)
    rows={case:cad_inputs(cad,case) for case in ("cabinet","alternate","boundary","tight")}
    rows["repeat"]=cad_inputs(cad,"cabinet",repeat=True)
    native,checks={},{}
    for case in ("cabinet","alternate","boundary","repeat","tight"):
        tag="scene-"+case
        result=replay.cli(tag,rows[case])
        native[tag]=result
        checks[tag]=matrix_scene(replay,tag,"cabinet" if case=="repeat" else case,rows[case],result)
    first,repeated=(checks["scene-"+n]["scene"] for n in ("cabinet","repeat"))
    assert first["trace"]!=repeated["trace"] and first["states"]==repeated["states"]
    negative=negative_matrix(replay,rows["cabinet"])
    adverse={}
    for tag,mode,expected in (
        ("timeout","timeout",(5,"timeout",("WORKER_TIMEOUT",),False)),
        ("extra","adverse:extra",(4,"failed",("UNEXPECTED_ARTIFACT",),False)),
        ("aggregate-limit","adverse:aggregate-limit",(4,"failed",("ARTIFACT_TOTAL_LIMIT",),False)),
        ("wrong-render","adverse:wrong-render",(4,"failed",("WORKER_FAILED","SCENE_VALIDATION"),False)),
        ("wrong-state","adverse:wrong-blend",(4,"failed",("WORKER_FAILED","SCENE_VALIDATION"),False)),
        ("hidden-part","adverse:hidden-part",(4,"failed",("WORKER_FAILED",),False)),
        ("changed-geometry","adverse:changed-geometry",(4,"failed",("WORKER_FAILED",),False)),
        ("wrong-camera","adverse:wrong-camera",(4,"failed",("WORKER_FAILED",),False)),
        ("corrupt-native","adverse:bad-native",(4,"failed",("WORKER_FAILED","SCENE_VALIDATION"),False)),
        ("mutate","mutate",(4,"failed",("VALIDATOR_MUTATED_ARTIFACT",),False)),
        ("version","version",(6,"blocked",("UNSUPPORTED_NATIVE_VERSION",),False)),
    ):
        adverse[tag]=replay.native_fault("fault-"+tag,rows["cabinet"],mode,expected)["code"]
    dump(replay.output/"summary.json",{
        "status":"PASS_BOUNDED_REAL_STOCK_VISUALIZATION",
        "fresh_cad_jobs":len(rows),"native_blender_jobs":len(native),"verified_scene_states":2*len(native),
        "native_processes":sum(len(r["processes"]) for r in native.values()),
        "pre_worker_denials":negative,"native_fault_denials":adverse,
        "semantically_identical_repeat_with_reordered_upstream_concept":True,
        "process_measurements":{tag:{"stages":[{"seconds":p["seconds"],"peak_rss_kib":p["peak_rss_kib"]} for p in row["processes"]],
                                    "artifact_bytes":sum(x["size"] for x in row["artifacts"]),
                                    "image_digests":checks[tag]["image_digests"]} for tag,row in native.items()},
        "independent_fixture_oracle":{case:{"parts":oracle(case),"assembled_extrema_mm":FROZEN_EXTREMA[case]} for case in FROZEN_CASES},
        "wall_seconds":round(time.monotonic()-start,3),
        "not_claimed":["remote reserve-name arithmetic fixture is not a hosted native pass",
                       "bit-identical native binaries across environments","physical assembly order, clearance, or fabrication approval"]
    })
if __name__=="__main__":
    main()
