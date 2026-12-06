"""Scratch-only native edit qualification; never change a sealed source or its approval."""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sys
import time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from design_factory.execution import run
from qualify_joinery import encode, file_ids, identity, note_error, read
from qualify_stock import dump

# case: source, part, feature, editable field, delta um, exact volume change mm3,
# joint allowance edited separately in the scratch design.
EDITS={
    "cabinet-width":("cabinet","left","shelf","width_um",200,-360.0,("left-shelf","side_clearance_high_um",200)),
    "alternate-width":("alternate","host","groove","width_um",200,-7.2,None),
    "alternate-t-min-depth":("alternate","host","low","depth_um",10,-0.6,("flush","bottom_clearance_um",10)),
    "alternate-t-max-depth":("alternate","host","high","depth_um",100,-8.0,None),
}

def bounded_worker(args,work,command):
    record=run([args.freecad_python,"-B",Path(__file__).resolve(),"--worker",args.freecad_lib,*command],
               work,{"seconds":80,"memory_mib":4096,"artifact_mib":48})
    dump(work/"worker.json",record)
    assert record["exit"]==0 and not record["timed_out"],(record["exit"],record["log"][-1200:])

def edits(args):
    args.output.mkdir(parents=True)
    start=time.monotonic()
    results={}
    for case,(source,*_) in EDITS.items():
        source_path=(args.sealed/source).resolve()
        if not (source_path/"result.json").is_file():
            results[case]={"status":"BLOCKED","detail":"sealed producer and verifier source not available"}
            continue
        work=(args.output/case).resolve()
        work.mkdir()
        before=file_ids(source_path)
        try:
            bounded_worker(args,work,[source_path,work,case])
            results[case]={"status":"PASS",**read(work/"result.json")}
        except Exception as exc:
            results[case]=note_error(exc)
            print(case,results[case],flush=True)
        finally:
            if before!=file_ids(source_path):
                results[case]={"status":"FAIL","detail":"qualifying scratch edit changed sealed source"}
    counts={s:sum(row["status"]==s for row in results.values()) for s in ("PASS","FAIL","BLOCKED")}
    dump(args.output/"summary.json",{"wall_seconds":round(time.monotonic()-start,4),"status_counts":counts,"cases":results})
    print(json.dumps(counts,sort_keys=True),flush=True)
    return int(counts["FAIL"]>0 or counts["BLOCKED"]>0)

def native_worker(lib,sealed,work,case):
    sys.path.insert(0,str(lib))
    import FreeCAD as App
    import Part
    # Bind local imports after the bundled FreeCAD interpreter initializes __main__.
    import json
    import shutil
    from copy import deepcopy
    from design_factory.joinery_oracle import evaluate
    from design_factory.joinery_verify import contacts, native, step

    source,pid,fid,field,delta,change,allowance=EDITS[case]
    original=(ROOT/"examples"/f"joinery-{source}.json").read_bytes()
    manifest=read(sealed/"result.json")
    assert identity(ROOT/"examples"/f"joinery-{source}.json")[0]==manifest["concept_sha256"]
    assert all(identity(sealed/a["path"])==(a["sha256"],a["size"]) for a in manifest["artifacts"])
    wanted=deepcopy(json.loads(original))
    part=next(x for x in wanted["parts"] if x["part_id"]==pid)
    target=next(x for x in part["features"] if x["feature_id"]==fid)
    target[field]+=delta
    if allowance:
        jid,key,offset=allowance
        next(j for j in wanted["joints"] if j["joint_id"]==jid)[key]+=offset
    expected=evaluate(wanted)
    (work/"scratch-concept.json").write_bytes(encode(wanted))
    shutil.copyfile(sealed/"assembly.FCStd",work/"original-copy.FCStd")
    doc=App.openDocument(str(work/"original-copy.FCStd"))
    try:
        group=next(o for o in doc.Objects if o.Label==pid+" container")
        f=next(o for o in group.Group if o.Label==f"{pid} cutter {fid}")
        if field=="width_um":
            member="Width" if target["run_axis"]=="l" else "Length"
            setattr(f,member,getattr(f,member).Value+delta/1000)
            f.WidthUm=target[field]
        else:
            f.Height=f.Height.Value+delta/1000
            f.DepthUm=target[field]
            if f.Face=="t_max":
                placement=f.Placement
                prior=placement.Base
                placement.Base=App.Vector(prior.x,prior.y,prior.z-delta/1000)
                f.Placement=placement
        doc.recompute()
        doc.saveAs(str(work/"edited.FCStd"))
        finished=[]
        for board in expected["parts"]:
            obj=next(o for o in doc.Objects if o.Label==board)
            shape=obj.Shape.copy()
            shape.Placement=obj.getParentGeoFeatureGroup().Placement.multiply(shape.Placement)
            assert len(shape.Solids)==1
            finished.extend(shape.Solids)
        Part.Compound(finished).exportStep(str(work/"edited.step"))
    finally:
        App.closeDocument(doc.Name)
        (work/"original-copy.FCStd").unlink()
    reopened=App.openDocument(str(work/"edited.FCStd"))
    try:
        native_metrics,native_solids=native(reopened,expected)
        native_contacts=contacts(native_solids,expected)
    finally:
        App.closeDocument(reopened.Name)
    step_metrics,step_solids=step(work/"edited.step",expected)
    step_contacts=contacts(step_solids,expected)
    observed={}
    for channel, metrics, measured_contacts in (
        ("native",native_metrics,native_contacts),("step",step_metrics,step_contacts),
    ):
        old=manifest["measurements"][channel]
        assert set(old)==set(metrics)
        assert abs(metrics[pid]["volume_mm3"]-old[pid]["volume_mm3"]-change)<=.001
        assert all(abs(metrics[board]["volume_mm3"]-old[board]["volume_mm3"])<=.001
                   and all(abs(a-b)<=.001 for a,b in zip(metrics[board]["bounds_mm"],old[board]["bounds_mm"],strict=True))
                   and metrics[board]["coverage_um2"]==old[board]["coverage_um2"]
                   for board in old if board!=pid)
        observed[channel]={"parts":metrics,"contacts":measured_contacts}
    result={"source":source,"changed_part":pid,"changed_feature":fid,"changed_field":field,"delta_um":delta,
            "expected_delta_mm3":change,"independent_reopen":observed,
            "artifacts":{f.name:identity(f) for f in work.iterdir() if f.is_file()}}
    dump(work/"result.json",result)

def main():
    if len(sys.argv)>1 and sys.argv[1]=="--worker":
        lib,sealed,work=(Path(x) for x in sys.argv[2:5])
        native_worker(lib,sealed,work,sys.argv[5])
        return 0
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path)
    ap.add_argument("--sealed",type=Path,required=True)
    ap.add_argument("--freecad-python",type=Path,required=True)
    ap.add_argument("--freecad-lib",type=Path,required=True)
    if not __debug__:
        ap.error("qualification must run without Python optimization")
    return edits(ap.parse_args())

if __name__=="__main__":
    raise SystemExit(main())
