"""Keep one stock cabinet -> assembled/exploded scene regression on the modern lane."""
from argparse import ArgumentParser
from copy import deepcopy
import json
from pathlib import Path

from qualify_stock import dump
from qualify_stock_scene import CadLane, Replay, cad_inputs, matrix_scene, encode, hash_bytes

def main():
    ap=ArgumentParser(description=__doc__)
    ap.add_argument("output",type=Path)
    for option in ("freecad-python","freecad-lib","blender"):
        ap.add_argument("--"+option,required=True)
    ap.add_argument("--joinery-output-root",type=Path)
    args=ap.parse_args()
    replay=Replay(args,args.output)
    cad_args=deepcopy(args)
    cad_args.output=replay.output/"fresh-stock-cad"
    cad=CadLane(cad_args)
    rows=cad_inputs(cad,"cabinet")
    result=replay.cli("scene-cabinet",rows)
    checks=matrix_scene(replay,"scene-cabinet","cabinet",rows,result)
    joinery={"status":"NOT_RUN","detail":"no sealed joinery cabinet was supplied"}
    native=args.joinery_output_root
    if native is not None and (native/"cabinet"/"result.json").is_file():
        cabinet=native/"cabinet"
        foreign_cad={**rows,"cad-manifest":(cabinet/"result.json").read_bytes()}
        mesh=(cabinet/"joinery-mesh.json").read_bytes()
        manifest=json.loads(rows["cad-manifest"])
        advertised=next(row for row in manifest["artifacts"] if row["role"]=="parts-mesh")
        advertised.update(sha256=hash_bytes(mesh),size=len(mesh))
        foreign_mesh={**rows,"parts-mesh":mesh,"cad-manifest":encode(manifest)}
        rejects={}
        for tag,inputs,code in (("deny-b03-cad",foreign_cad,"STOCK_LINEAGE_MISMATCH"),
                                ("deny-b03-mesh",foreign_mesh,"STOCK_GEOMETRY_MISMATCH")):
            denial=replay.cli(tag,inputs,expected=(2,"invalid_input",(code,),True))
            rejects[tag]=denial["code"]
        joinery={"status":"PASS","denials":rejects}
    dump(replay.output/"summary.json",{"status":"PASS_TARGETED_STOCK_SCENE_COMPATIBILITY",
         "cad_jobs":1,"scene_jobs":1,"reopened_scene_states":2,"verified_checks":checks,"joinery_input_isolation":joinery})

if __name__=="__main__":
    main()
