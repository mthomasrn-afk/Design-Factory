"""Private hosted or independent standalone B-01 FreeCAD replay on frozen fixtures."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import subprocess
import shutil
import tempfile
import sys
import time
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.test_stock_case_math import EXTREMA, FROZEN, MATERIAL
from design_factory.stock_oracle import verify_exchange

OP = "freecad.build-stock-assembly"
BASENAMES = frozenset(("assembly.FCStd", "assembly.step", "parts-mesh.json", "parts.json",
                       "bom.csv", "cutlist.csv", "drawing.svg", "preview.svg"))
FORMAT = {"schema_version": 1, "unit": "mm", "coordinate_frame": "right-handed z-up"}
STABLE_ASSETS = BASENAMES - {"assembly.FCStd", "assembly.step"}
EPS = 1e-5

def content(path):
    return json.loads(path.read_bytes())

def hash_bytes(data):
    return hashlib.sha256(data).hexdigest()

def sha(path):
    return hash_bytes(path.read_bytes())

def dump(path, data):
    path.write_text(json.dumps(data, sort_keys=True, indent=2, allow_nan=False)+"\n",
                    encoding="utf-8", newline="\n")

def same_number(a,b):
    return type(a) in (int,float) and math.isfinite(a) and math.isclose(a,b,rel_tol=1e-10,abs_tol=EPS)

def same_vector(a,b):
    return len(a)==len(b) and all(same_number(x,y) for x,y in zip(a,b,strict=True))

class Lane:
    def __init__(self, args):
        self.root = args.output.resolve()
        self.root.mkdir()
        self.intake = self.root/"intake"
        self.outputs = self.root/"observed"
        self.intake.mkdir()
        self.outputs.mkdir()
        self.options = ["--freecad-python", str(Path(args.freecad_python).resolve()),
                        "--freecad-lib", str(Path(args.freecad_lib).resolve())]
        caps = subprocess.run([sys.executable,"-B","-m","design_factory","capabilities"],
                              cwd=ROOT, capture_output=True, timeout=10, check=True)
        self.roles = json.loads(caps.stdout)[OP]
        assert set(self.roles.values()) == BASENAMES

    def task(self, name, raw, *, task_change=None, approved=None, worker=None, expectation=None):
        path = self.intake/name
        path.mkdir()
        (path/"concept.json").write_bytes(raw)
        digest = hash_bytes(raw)
        req = {"schema_version":2, "task_id":name, "operation":OP, "concept_sha256":digest,
               "parameters":{"unit":"mm"}, "outputs": list(self.roles),
               "inputs":[{"role":"concept","path":"concept.json","sha256":digest}],
               "limits":{"seconds":60,"memory_mib":4096,"artifact_mib":48}}
        if task_change:
            task_change(req)
        dump(path/"task.json", req)
        options = self.options if worker is None else ["--freecad-python",str(worker),*self.options[2:]]
        argv = [sys.executable,"-B","-m","design_factory","run","--task","task.json",
                "--input-root",str(path),"--output-root",str(self.outputs),
                "--approved-concept",approved or digest,*options]
        proc = subprocess.run(argv, cwd=ROOT, capture_output=True, timeout=155)
        (self.outputs/f"{name}-stdout.json").write_bytes(proc.stdout)
        (self.outputs/f"{name}-stderr.txt").write_bytes(proc.stderr)
        r = json.loads(proc.stdout)
        result_dir = self.outputs/name
        if expectation is not None:
            returncode, status, codes, no_worker = expectation
            assert (proc.returncode,r["status"]) == (returncode,status), (name,proc.returncode,r)
            assert r["code"] in codes, (name,r)
            assert not result_dir.exists() and not r["artifacts"], (name,r)
            if no_worker:
                assert r["processes"] == [], (name,r)
            else:
                assert r["processes"], (name,r)
            return r
        assert (proc.returncode,r["status"],r["code"],r["schema_version"]) == (0,"success","OK",2), (name,r)
        assert r["concept_sha256"] == digest and r["operation"] == OP and r["task_id"] == name
        assert r["inputs"] == [{**req["inputs"][0],"size":len(raw)}], (name,r["inputs"])
        assert r == content(result_dir/"result.json")
        assert {p.name for p in result_dir.iterdir()} == BASENAMES | {"result.json"}
        assert {a["role"]:a["path"] for a in r["artifacts"]} == self.roles
        for a in r["artifacts"]:
            p = result_dir/a["path"]
            assert p.is_file() and not p.is_symlink() and a["size"] == p.stat().st_size and a["size"] > 0
            assert a["sha256"] == sha(p), (name,a)
        return r

    def fault_worker(self, mode):
        # This wrapper is bound by the trusted test operator, never by untrusted JSON.
        # It wraps the real approved native worker and injects only synthetic output faults.
        path = self.root/f"test-worker-{mode}.py"
        script = f"""#!{sys.executable}
import json, pathlib, subprocess, sys, time
real={self.options[1]!r}
mode={mode!r}
argv=sys.argv[1:]
if mode=='timeout':
    time.sleep(20)
    sys.exit(0)
r=subprocess.run([real,*argv], check=False)
if r.returncode:
    sys.exit(1)
if 'verify' not in pathlib.Path(argv[1]).stem:
    gen=pathlib.Path(argv[3])
    if mode=='corrupt-step':
        (gen/'assembly.step').write_bytes(b'not-a-STEP-file')
    elif mode=='corrupt-native':
        (gen/'assembly.FCStd').write_bytes(b'not-a-native-file')
    elif mode=='wrong-mesh':
        p=gen/'parts-mesh.json'; d=json.loads(p.read_bytes())
        d['parts'][0]['vertices'][0][0]+=31
        p.write_text(json.dumps(d))
    elif mode=='extra':
        (gen/'unexpected.txt').write_bytes(b'synthetic')
    elif mode=='oversize':
        (gen/'preview.svg').write_bytes(b'x'*(1<<20))
else:
    if mode=='mutate':
        gen=pathlib.Path(argv[3])
        p=gen/'preview.svg'; p.write_bytes(p.read_bytes()+b' ')
"""
        path.write_text(script,encoding="utf-8",newline="\n")
        path.chmod(0o700)
        return path

def independently_read(lane, name, fixture, result):
    expected = FROZEN[fixture]
    path = lane.outputs/name
    spec = content(lane.intake/name/"concept.json")
    spec_rows = {p["part_id"]:p for p in spec["parts"]}
    for file in ("parts.json", "parts-mesh.json"):
        r = content(path/file)
        assert all(r[k]==v for k,v in FORMAT.items()), (name,file,r.keys())
        assert [p["part_id"] for p in r["parts"]] == sorted(expected)
        for p in r["parts"]:
            identity = p["part_id"]
            box, dimensions, mat = expected[identity]
            assert all(p[k]==v for k,v in spec_rows[identity].items()), (name,file,identity)
            assert p["material_id"]==mat and same_vector(p["bounds_mm"],box)
            assert same_number(p["volume_mm3"],math.prod(dimensions))
            if file=="parts-mesh.json":
                xyz = list(zip(*p["vertices"], strict=True))
                assert len(xyz)==3
                assert same_vector((*map(min,xyz),*map(max,xyz)),box), (name,file,identity)
                assert len(p["triangles"])==12
    assert tuple(min(x[0][i] for x in expected.values()) for i in range(3))+tuple(
        max(x[0][i] for x in expected.values()) for i in range(3,6)) == EXTREMA[fixture]
    measured=result["measurements"]
    for channel, rows in measured["before"].items():
        assert channel in ("native","step") and rows.keys()==expected.keys()
        for pid, detail in rows.items():
            assert same_vector(detail["bounds_mm"],expected[pid][0]), (name,channel,pid)
            assert same_number(detail["volume_mm3"],math.prod(expected[pid][1])), (name,channel,pid)
    assert set(measured["before"])=={"native","step"}
    for edit in (measured["controlled_edit"],measured["shelf_reposition"]):
        if edit is None:
            continue
        pid=edit["part_id"]
        axis=edit["axis"]
        delta=edit["delta_mm"]
        assert pid in expected and axis in (0,1,2) and delta in (-1,1)
        bounds=list(expected[pid][0])
        dims=list(expected[pid][1])
        field=edit["field"]
        if field=="position_mm":
            bounds[axis]+=delta
            bounds[axis+3]+=delta
        else:
            assert field==("stock_length_mm","stock_width_mm","stock_thickness_mm")[axis]
            world="xyz".index(spec_rows[pid]["axis_permutation"][axis])
            bounds[3+world]+=delta
            dims[axis]+=delta
        for channel,rows in edit["after"].items():
            assert channel in ("native","step") and rows.keys()==expected.keys()
            for key, item in rows.items():
                b,d=(bounds,dims) if key==pid else expected[key][:2]
                assert same_vector(item["bounds_mm"],b) and same_number(item["volume_mm3"],math.prod(d)), (name,pid,key)
    if fixture=="cabinet":
        edit=measured["shelf_reposition"]
        assert (edit["part_id"],edit["field"],edit["axis"],edit["delta_mm"])==("shelf","position_mm",2,1)
    for asset, columns in (
        ("bom.csv",("material_id","stock_length_mm","stock_width_mm","stock_thickness_mm","quantity")),
        ("cutlist.csv",("part_id","material_id","stock_length_mm","stock_width_mm","stock_thickness_mm","grain_axis"))
    ):
        with (path/asset).open(newline="",encoding="utf-8") as f:
            reader=csv.DictReader(f)
            assert reader.fieldnames==list(columns)
            rows=list(reader)
        if asset=="bom.csv":
            groups=Counter((m,*d) for _,d,m in expected.values())
            got={(r["material_id"],*(int(r[k]) for k in columns[1:4])):int(r["quantity"]) for r in rows}
            assert got==groups and len(rows)==len(groups)
            assert sum(got.values())==sum(MATERIAL[fixture].values())
        else:
            assert [r["part_id"] for r in rows] == sorted(expected)
            for r in rows:
                pid=r["part_id"]
                assert (tuple(int(r[k]) for k in columns[2:5]),r["material_id"])==expected[pid][1:]
                assert r["grain_axis"]==spec_rows[pid]["grain_axis"]
    svg_ns="{http://www.w3.org/2000/svg}"
    drawing=ET.parse(path/"drawing.svg").getroot()
    assert drawing.tag==svg_ns+"svg" and drawing.attrib["data-unit"]=="mm"
    boards={(e.attrib["data-part"],e.attrib["data-view"]):e.attrib for e in drawing.iter(svg_ns+"rect") if "data-part" in e.attrib}
    assert set(boards)=={(pid,view) for pid in expected for view in ("front","top")}
    for (pid,view),attrs in boards.items():
        b=expected[pid][0]
        axis=2 if view=="front" else 1
        assert same_vector([float(attrs[k]) for k in ("width","height")],(b[3]-b[0],b[axis+3]-b[axis]))
        assert same_vector([float(attrs[k]) for k in ("x","y")],(b[0]-EXTREMA[fixture][0],b[axis]-EXTREMA[fixture][axis]))
    words=[e.text for e in drawing.iter(svg_ns+"text")]
    for pid,(_,dims,_) in expected.items():
        assert f"{pid}: {' × '.join(map(str,dims))} mm" in words, (name,pid,words)
    overall=[EXTREMA[fixture][i+3]-EXTREMA[fixture][i] for i in range(3)]
    assert f"Overall: {' × '.join(map(str,overall))} mm" in words
    preview=ET.parse(path/"preview.svg").getroot()
    assert preview.attrib["viewBox"]=="0 0 680 420"
    polygons=list(preview.iter(svg_ns+"polygon"))
    assert {e.attrib["data-part"] for e in polygons}==set(expected)
    for elem in polygons:
        points=[tuple(map(float,pt.split(","))) for pt in elem.attrib["points"].split()]
        assert 4 <= len(points) <= 6 and all(0 <= x <= 680 and 0 <= y <= 420 for x,y in points), (name,points)

def negatives(lane, raw, *, native_faults=True):
    def changed(fn):
        spec=json.loads(raw)
        fn(spec)
        return (json.dumps(spec,sort_keys=True)+"\n").encode()
    def setpart(key,value):
        return lambda spec:spec["parts"][0].__setitem__(key,value)
    result={}
    for name,wire,codes in (
        ("duplicate-part",changed(setpart("part_id","right_side")),("DUPLICATE_PART_ID",)),
        ("overlap-positive",changed(setpart("position_mm",[1,0,0])),("OVERLAPPING_PARTS",)),
        ("zero-dimension",changed(setpart("stock_length_mm",0)),("INVALID_DIMENSION",)),
        ("oversize-dimension",changed(setpart("stock_thickness_mm",4097)),("INVALID_DIMENSION",)),
        ("float-dimension",changed(setpart("stock_width_mm",300.0)),("INVALID_DIMENSION",)),
        ("illegal-rotation",changed(setpart("axis_permutation",["y","x","z"])),("INVALID_ORIENTATION",)),
        ("illegal-grain",changed(setpart("grain_axis","x")),("INVALID_GRAIN",)),
        ("imperial-confusion",changed(lambda s:s.__setitem__("unit","in")),("INVALID_UNITS",)),
        ("illegal-id",changed(setpart("part_id","../etc")),("INVALID_STOCK_ID",)),
        ("injected-label",changed(lambda s:s.__setitem__("label","<script>")),("INVALID_STOCK_CONCEPT",)),
        ("unexpected-concept-key",changed(lambda s:s.__setitem__("override","other")),
         ("INVALID_STOCK_CONCEPT",)),
        ("nonfinite",raw.replace(b'"stock_thickness_mm": 18',b'"stock_thickness_mm": NaN',1),
         ("INVALID_NUMBER",)),
        ("duplicate-key",raw.replace(b'"unit": "mm"',b'"unit": "mm", "unit":"mm"',1),
         ("DUPLICATE_FIELD",)),
    ):
        result[name]=lane.task(name,wire,expectation=(2,"invalid_input",codes,True))
    cases=(
        ("wrong-approved-digest",None,"0"*64,("UNAPPROVED_CONCEPT",)),
        ("wrong-input-hash",lambda t:t["inputs"][0].__setitem__("sha256","0"*64),None,("INPUT_HASH_MISMATCH",)),
        ("illegal-input-path",lambda t:t["inputs"][0].__setitem__("path","../concept.json"),None,("INVALID_SCHEMA",)),
        ("unknown-output-role",lambda t:t["outputs"].append("unexpected"),None,("INVALID_OUTPUT_ROLES",)),
        ("limit-too-high",lambda t:t["limits"].__setitem__("seconds",91),None,("INVALID_LIMIT",)),
    )
    for name,change,approved,codes in cases:
        result[name]=lane.task(name,raw,task_change=change,approved=approved,
                               expectation=(2,"invalid_input",codes,True))
    cases_with_workers=(
        ("corrupt-step",None,(4,"failed",("WORKER_FAILED","NATIVE_VALIDATION"),False)),
        ("corrupt-native",None,(4,"failed",("WORKER_FAILED","NATIVE_VALIDATION"),False)),
        ("wrong-mesh",None,(4,"failed",("EXCHANGE_VALIDATION",),False)),
        ("extra",None,(4,"failed",("UNEXPECTED_ARTIFACT",),False)),
        ("oversize",lambda t:t["limits"].__setitem__("artifact_mib",1),
         (4,"failed",("INVALID_ARTIFACT","ARTIFACT_TOTAL_LIMIT","WORKER_SCRATCH_FILE_LIMIT"),False)),
        ("mutate",None,(4,"failed",("VALIDATOR_MUTATED_ARTIFACT",),False)),
        ("timeout",lambda t:t["limits"].__setitem__("seconds",1),(5,"timeout",("WORKER_TIMEOUT",),False)),
    )
    for mode,change,expected in cases_with_workers if native_faults else ():
        worker=lane.fault_worker(mode)
        try:
            result[mode]=lane.task("fault-"+mode,raw,task_change=change,worker=worker,expectation=expected)
        finally:
            worker.unlink()
    return result

def presentation_faults(artifacts, spec):
    """Mutate copies, never accepted originals; no extra native tool calls."""
    faults = (
        ("preview.svg", 'fill-opacity="0.45"', 'fill-opacity="0"'),
        ("preview.svg", 'stroke="#26384a"', 'stroke="none"'),
        ("drawing.svg", 'stroke="#26384a"', 'stroke="none"'),
        ("drawing.svg", '<rect data-part=', '<rect stroke="none" data-part='),
    )
    results = []
    for name, old, new in faults:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp).resolve() / "artifacts"
            shutil.copytree(artifacts, dst)
            p = dst / name
            source = p.read_text(encoding="utf-8")
            assert old in source
            p.write_text(source.replace(old, new, 1), encoding="utf-8")
            try:
                verify_exchange(dst, spec)
            except ValueError:
                results.append({"artifact": name, "mutation": new, "status": "REJECTED"})
            else:
                raise AssertionError(f"presentation fault accepted: {name} {new}")
    return results

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("output",type=Path)
    p.add_argument("--freecad-python",required=True)
    p.add_argument("--freecad-lib",required=True)
    args=p.parse_args()
    start=time.monotonic()
    lane=Lane(args)
    raw={f:(ROOT/"examples"/f"stock-{f}.json").read_bytes() for f in FROZEN}
    results={}
    for task,fixture in (("stock-cabinet","cabinet"),("stock-alternate","alternate"),
                         ("stock-boundary","boundary"),("stock-repeat","cabinet")):
        source=raw[fixture]
        if task=="stock-repeat":
            equivalent=json.loads(source)
            equivalent["parts"].reverse()
            source=(json.dumps(equivalent,sort_keys=True,separators=(",",":"))+"\n").encode()
            assert source!=raw[fixture]
        row=lane.task(task,source)
        independently_read(lane,task,fixture,row)
        results[task]=row
    def measures_without_revision(row):
        return row["measurements"]
    assert measures_without_revision(results["stock-cabinet"])==measures_without_revision(results["stock-repeat"])
    for asset in STABLE_ASSETS:
        assert sha(lane.outputs/"stock-cabinet"/asset)==sha(lane.outputs/"stock-repeat"/asset), asset
    presentation = presentation_faults(lane.outputs/"stock-cabinet", json.loads(raw["cabinet"]))
    neg=negatives(lane,raw["cabinet"])
    dump(lane.root/"summary.json",{
        "status":"PASS_BOUNDED_STOCK_NATIVE","fixture_count":len(results),
        "native_process_count":sum(len(v["processes"]) for v in results.values()),
        "presentation_faults":presentation,
        "negative_count":len(neg),"negative_codes":{k:v["code"] for k,v in neg.items()},
        "measurements":{k:{"stages":[{"seconds":p["seconds"],"peak_rss_kib":p["peak_rss_kib"]} for p in v["processes"]],
                           "artifact_bytes":sum(a["size"] for a in v["artifacts"]),"version":v["tool_version"]}
                        for k,v in results.items()},
        "wall_seconds":round(time.monotonic()-start,3),
        "frozen_oracle":{k:{"parts":v,"extrema_mm":EXTREMA[k],"material_count":MATERIAL[k]} for k,v in FROZEN.items()},
        "not_claimed":["native binary byte identity", "STEP parametric history","structural or fabrication validity"]
    })
if __name__=="__main__":
    main()
