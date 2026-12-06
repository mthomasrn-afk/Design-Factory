"""Minimal exact legacy chain regression, not a rerun of the accepted campaign."""
import argparse,json
from pathlib import Path
from qualify import ROOT, digest, task
def main():
    p=argparse.ArgumentParser()
    p.add_argument('output',type=Path)
    for name in ('freecad-python','freecad-lib','blender'):p.add_argument('--'+name,required=True)
    a=p.parse_args()
    out=a.output.resolve()
    (out/'observed').mkdir(parents=True)
    (out/'intake').mkdir()
    fixture=ROOT/'examples/concept.json'
    obs=out/'observed'
    cad=task(out/'intake/cad',obs,fixture,'cad-smoke',
             ['--freecad-python',a.freecad_python,'--freecad-lib',a.freecad_lib])
    scene=task(out/'intake/scene',obs,fixture,'scene-smoke',['--blender',a.blender],'blender.render-table',
               {'mesh':obs/'cad-smoke/mesh.json','cad-manifest':obs/'cad-smoke/result.json'})
    assert cad['schema_version']==scene['schema_version']==1
    assert scene['measurements']['trace']['mesh_sha256']==digest(obs/'cad-smoke/mesh.json')
    print(json.dumps({'disposition':'PASS_TARGETED_V1_FREECAD_BLENDER_CHAIN','versions':[cad['tool_version'],scene['tool_version']]}))
if __name__=='__main__': main()
