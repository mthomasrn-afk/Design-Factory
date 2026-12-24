#!/usr/bin/env python3
"""Reusable no-dependency LEGO model intake and build-readiness gate.
No physical geometry certification; no shopping/pricing. Python 3.10+.
"""
import argparse, collections, csv, hashlib, json, pathlib, sys

REQUIRED_GATES = (
 "part_identity_and_color", "connection_graph", "track_hinge_coincidence",
 "sprocket_mesh_and_mount", "blade_motion_and_retention",
 "solid_collision_clearance", "assembly_accessibility",
 "structural_review", "document_reconciliation")
def parse(path):
    models={}; name=None; total=0; steps={}
    for n,s in enumerate(path.read_text(encoding="utf-8-sig").splitlines(),1):
        f=s.strip().split()
        if f[:2]==["0","FILE"]:
            name=" ".join(f[2:]).lower()
            if not name or name in models:raise ValueError(f"duplicate/empty model at line {n}")
            models[name]=[];steps[name]=0
        elif f[:2]==["0","STEP"] and name:
            steps[name]+=1
        elif f and f[0]=="1":
            if len(f)!=15:raise ValueError(f"line {n}: expected 15 fields")
            if name is None:raise ValueError(f"line {n}: part before FILE")
            for z in f[2:14]:float(z)
            models[name].append({"color":f[1],"part":f[-1].lower(),"line":n})
            total+=1
    if not models or total==0:raise ValueError("no model references")
    refs=set(models);root=next(iter(models))
    visited=set();active=set();parts=collections.Counter()
    def walk(m):
        if m in active:raise ValueError("cyclic submodel: "+m)
        if m not in refs:raise ValueError("missing submodel: "+m)
        active.add(m);visited.add(m)
        for x in models[m]:
            p=x["part"]
            if p in refs:walk(p)
            elif p.endswith((".ldr",".mpd")):raise ValueError("unresolved submodel: "+p)
            else:parts[(p,x["color"])]+=1
        active.remove(m)
    walk(root)
    return root,models,parts,steps,visited

def run(source,out):
    out.mkdir(parents=True,exist_ok=True)
    root,models,parts,steps,visited=parse(source)
    with (out/"parts-provisional.csv").open("w",newline="",encoding="utf8") as f:
        w=csv.writer(f);w.writerow(["ldraw_part","ldraw_color","quantity","catalog_verified","shopping_authorized"])
        for (p,c),qty in sorted(parts.items()):
            w.writerow([p,c,qty,"UNVERIFIED","NO"])
    # No PASS claims generated from syntax-only analysis.
    gates={g:{"status":"UNVERIFIED","evidence":None} for g in REQUIRED_GATES}
    result={
        "schema":"design-factory-lego-evidence-v1",
        "input_sha256":hashlib.sha256(source.read_bytes()).hexdigest(),
        "root_model":root,"submodels_reachable":len(visited),
        "raw_submodel_reference_count":sum(map(len,models.values())),
        "expanded_piece_count":sum(parts.values()),
        "unique_part_color_pairs":len(parts),
        "per_model_steps":steps,
        "gates":gates,
        "construction_ready":False,
        "pricing_out_of_scope":True,
        "notes":["Inventory is unverified for catalog existence or color availability.",
                 "Model positions have not been proved mechanically connected.",
                 "No blueprints or assembly PDF certified."]}
    (out/"qualification.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf8")
    (out/"SUMMARY.md").write_text(
        "# LEGO intake report\n\nModel SHA-256: `"+result["input_sha256"]+
        "`\n\nExpanded pieces: "+str(result["expanded_piece_count"])+
        "\n\n**NOT CONSTRUCTION-READY.** All physical geometry and document gates remain UNVERIFIED.\n",
        encoding="utf8")
    print(json.dumps({"intake":"PASS","model_sha256":result["input_sha256"],
          "expanded_piece_count":result["expanded_piece_count"],
          "construction_ready":False,"out":str(out)}))
    return 0

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("model",type=pathlib.Path)
    p.add_argument("--out",type=pathlib.Path,required=True)
    a=p.parse_args()
    try:sys.exit(run(a.model,a.out))
    except (ValueError,OSError) as exc:
        print("INTAKE_FAIL:",exc,file=sys.stderr);sys.exit(2)
