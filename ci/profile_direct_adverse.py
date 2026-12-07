"""Independent fixture mutations of actual FCStd, STEP, scene, and renderer output."""
from pathlib import Path
from shutil import copyfile,copytree
from hashlib import sha256
import json,os,subprocess,sys
ROOT=Path(__file__).resolve().parents[1]
QUAL=Path(sys.argv[1]).resolve();FREE,LIB,BLENDER=map(lambda x:Path(x).resolve(),sys.argv[2:])
WORK=QUAL/'native-direct';WORK.mkdir()
def h(p):return sha256(p.read_bytes()).hexdigest()
def run(args,cwd,receipt,ok):
    env={**os.environ,'HOME':str(cwd),'XDG_CACHE_HOME':str(cwd/'cache'),'XDG_CONFIG_HOME':str(cwd/'config'),'XDG_DATA_HOME':str(cwd/'data')}
    r=subprocess.run([str(x) for x in args],capture_output=True,cwd=cwd,env=env,timeout=90)
    log=receipt.with_suffix('.log');log.write_bytes(r.stdout+r.stderr)
    if ok:assert r.returncode==0,(args,r.stderr[-1600:])
    else:assert r.returncode!=0,(args,r.stdout[-1600:])
    return r.returncode
logs=[]
p01=QUAL/'p01-cad/outputs/p01';p03=QUAL/'p03-cad/outputs/p03';p07=QUAL/'p07-cad/outputs/p07'
csrc=QUAL/'p07-cad/inputs/concept.json'
NATIVE=ROOT/'design_factory/profile_verify.py';SCRIPT=ROOT/'ci/profile_native_fault.py'
for mode,expect in [('constraint','NATIVE_LINKED_ENDPOINTS'),('edge-order','NATIVE_INDEXED_EDGE_IDENTITY'),('placement','NATIVE_PLACEMENT'),('stock','NATIVE_STOCK'),('lost-hole','NATIVE_')]:
    o=WORK/mode;o.mkdir();artifact=o/'assembly.FCStd'
    run([FREE,'-B',SCRIPT,LIB,p07/'assembly.FCStd',artifact,mode],o,o/'inject.json',True)
    copyfile(p07/'assembly.step',o/'assembly.step')
    v=run([FREE,'-B',NATIVE,LIB,o,csrc,o/'receipt.json'],o,o/'check.json',False)
    assert expect.encode() in (o/'check.log').read_bytes()
    logs.append({'name':mode,'expected':expect,'actual_exit':v,'modified_hash':h(artifact),'original_hash':h(p07/'assembly.FCStd')})
cases=[('step-substitution',p01/'assembly.step',p07/'assembly.FCStd',csrc,'STEP_CURVE_OR_PART_MISMATCH')]
for mode in ('arc-via','vertex','hole-radius'):
    case=QUAL/('scratch-'+mode);source=QUAL/({'arc-via':'p03','vertex':'p01','hole-radius':'p07'}[mode]+'-cad/inputs/concept.json')
    cases.append((mode+'-source-denial',case/'edited/assembly.step',case/'edited/assembly.FCStd',source,'NATIVE_SKETCH_EDGE_INCIDENCE_OR_CURVE'))
for name,step,doc,source,expected in cases:
    o=WORK/name;o.mkdir();copyfile(step,o/'assembly.step');copyfile(doc,o/'assembly.FCStd')
    rc=run([FREE,'-B',NATIVE,LIB,o,source,o/'receipt.json'],o,o/'check.json',False)
    assert expected.encode() in (o/'check.log').read_bytes(),name
    logs.append({'name':name,'expected':expected,'actual_exit':rc,'modified_step_sha256':h(step),'concept_sha256':h(source)})
B=[BLENDER,'--background','--factory-startup','--disable-autoexec','--threads','2','--python-exit-code','7','--python']
sc=QUAL/'p07-scene/outputs/p07';scene_src=QUAL/'p07-scene/inputs/concept.json'
for mode in ('mesh','translation','material','lineage','camera','png'):
    o=WORK/('scene-'+mode);o.mkdir();assets=o/'assets';copytree(sc,assets)
    if mode=='png':(assets/'assembled.png').write_bytes(b'not a qualified synthetic render')
    else:
        changed=o/'changed.blend'
        run([*B,SCRIPT,'--',assets/'assembled.blend',changed,mode],o,o/'inject.json',True)
        changed.replace(assets/'assembled.blend')
    trace=o/'trace.json';trace.write_text(json.dumps(json.loads((sc/'scene.json').read_bytes())['trace']))
    scratch=o/'verification';scratch.mkdir()
    v=run([*B,ROOT/'design_factory/blender_profile_verify.py','--',assets,scene_src,p07/'profile-mesh.json',trace,scratch,o/'check.json'],o,o/'check.json',False)
    k='assembled.png' if mode=='png' else 'assembled.blend'
    logs.append({'name':'scene-'+mode,'expected':'native verifier denied altered scene/render','actual_exit':v,
                 'original_sha256':h(sc/k),'modified_sha256':h(assets/k)})
(WORK/'summary.json').write_text(json.dumps(logs,sort_keys=True,indent=2)+'\n')
print('NATIVE_DIRECT_DENIALS',len(logs))
