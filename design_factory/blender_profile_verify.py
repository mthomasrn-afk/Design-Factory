"""Reopen the profile scenes independently of the producer transport."""
import sys,json,hashlib
from pathlib import Path
import bpy
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from design_factory.blender_angled_verify import independent_grid,verify_scenes
from design_factory.contracts import SHA,bounded,json_load
from design_factory.profile_contract import evaluate
from design_factory.profile_documents import exchange
from design_factory.profile_mesh import certify
from design_factory.profile_scene import OP,POLICY,TRACE,catalog_for

def need(flag,code):
    if not flag:raise ValueError(code)
if __name__=='__main__':
    if bpy.app.version_string!='4.5.17 LTS':
        print('UNSUPPORTED_NATIVE_VERSION: '+bpy.app.version_string,flush=True);raise SystemExit(64)
    out,src,mp,tr,scratch,result=map(Path,sys.argv[sys.argv.index('--')+1:])
    trace=json_load(tr,65536)
    need(type(trace) is dict and set(trace)==set(TRACE) and all(type(v) is str and SHA.fullmatch(v) for v in trace.values()),'PROFILE_SCENE_TRACE')
    digest=hashlib.sha256(bounded(src,65536)).hexdigest()
    need(digest==trace['concept_sha256'] and hashlib.sha256(bounded(mp,4<<20)).hexdigest()==trace['profile_mesh_sha256'],'PROFILE_SCENE_SOURCE')
    concept=json_load(src,65536);mesh=json_load(mp,4<<20)
    plan=evaluate(concept);expected=exchange(concept,plan,digest)
    for k in ('profile-parts','profile-checks'):
        need(hashlib.sha256(expected[k]).hexdigest()==trace[k.replace('-','_')+'_sha256'],'PROFILE_SCENE_EXCHANGE')
    cert=certify(mesh,concept,plan,digest)
    catalog=catalog_for(concept,plan,mesh,cert);layout,moves=independent_grid(catalog)
    proof=verify_scenes(out,trace,scratch,catalog,{x['part_id']:x for x in mesh['parts']},layout,moves,operation=OP,policy=POLICY)
    proof['checks']=[k.replace('angled-scene-','profile-scene-',1) for k in proof['checks']]
    with result.open('x',encoding='utf8') as f:json.dump(proof,f,sort_keys=True)
