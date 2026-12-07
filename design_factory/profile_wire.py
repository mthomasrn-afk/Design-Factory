"""Sealed task adapters for v9 and v10. Inherited transaction is unchanged."""
import hashlib
import time
from .contracts import JobError,bounded,json_load,require,sha,shape,write_json
from .joinery_scene import basename,digest,numeric,successful_process
from .practical_wire import V6_ROLES,LIMITS,ENVELOPE,CAD_PIN,BLENDER_PIN,check_inputs,check_render_headers
from .profile_contract import evaluate
from .profile_documents import exchange
from .profile_mesh import certify
from .profile_scene import OP as SCENE_OP,SCENE_CHECKS,TRACE_ROLES,transport

CAD_OP='freecad.build-profile-woodworking-assembly'
V9_ROLES={'native-cad':('assembly.FCStd','application/x-freecad','mm'),'step':('assembly.step','model/step','mm'),
          **{r:(r+'.json','application/json','um') for r in ('profile-parts','profile-mesh','profile-checks')},
          **{r:(r+'.csv','text/csv','um') for r in ('bom','cutlist','machining')},
          **{r:(r+'.svg','image/svg+xml','mm') for r in ('drawing','template')}}
ROLES={9:V9_ROLES,10:V6_ROLES}
OPS={9:CAD_OP,10:SCENE_OP}
CAPS={'concept':65536,'cad-manifest':2<<20,'profile-mesh':4<<20,**dict.fromkeys(
      ('profile-parts','profile-checks','bom','cutlist','machining','drawing','template'),1<<20)}
INPUTS={9:{'concept':CAPS['concept']},10:{k:CAPS[k] for k in
        ('concept','cad-manifest','profile-parts','profile-mesh','profile-checks')}}
CAD_CHECKS=('profile-concept-geometry','profile-native-history-and-solids',
'profile-step-independent-reopen','profile-mesh-certified','profile-nominal-documents',
'profile-inputs-and-artifacts-immutable')

def task(raw,version,task_filename):
    shape(raw,('schema_version','task_id','operation','concept_sha256','inputs','outputs','parameters','limits'))
    require(type(raw['schema_version']) is int and raw['schema_version']==version and raw['operation']==OPS[version])
    require(basename(raw['task_id']),'INVALID_TASK_ID')
    require(digest(raw['concept_sha256']) and raw['parameters']=={'unit':'um'})
    expected=INPUTS[version]; rows=raw['inputs']
    require(type(rows) is list and len(rows)==len(expected))
    for r in rows:
        shape(r,('role','path','sha256'))
        require(type(r['role']) is str and r['role'] in expected and basename(r['path']) and r['path']!=task_filename and digest(r['sha256']))
    require({r['role'] for r in rows}==set(expected) and len({r['path'] for r in rows})==len(expected))
    roles=raw['outputs'];require(type(roles) is list and all(type(r) is str for r in roles) and sorted(roles)==sorted(ROLES[version]),'INVALID_OUTPUT_ROLES')
    shape(raw['limits'],LIMITS)
    for k,(lo,hi) in LIMITS.items():
        x=raw['limits'][k];require(type(x) is int and lo<=x<=hi,'INVALID_LIMIT')
    return raw

def validate_native(m,concept,plan):
    shape(m,{'native','step','tool_version'},'PROFILE_NATIVE_RECEIPT')
    require(m['tool_version']==CAD_PIN,'UNSUPPORTED_NATIVE_VERSION')
    for kind in ('native','step'):
        v=m[kind]
        require(type(v) is list and len(v)==len(plan['parts']),'PROFILE_NATIVE_PARTS')
        for a,b,p in zip(v,plan['parts'],concept['parts'],strict=True):
            shape(a,{'volume_mm3','area_mm2','edges','holes','bounds_mm'},'PROFILE_NATIVE_RECEIPT')
            expected=b['metrics']
            for role,symbol,scale,eps in [('area_mm2','area_um2',1e6,.001),('volume_mm3','volume_um3',1e9,.1)]:
                lo,hi=[float(x)/scale for x in expected[symbol]]
                tol=max(eps,abs(hi)*1e-7)
                require(numeric(a[role],max(0,lo-tol),hi+tol),'PROFILE_NATIVE_ANALYTIC_MISMATCH')
            require(a['edges']==sum(map(len,b['loops'])) and a['holes']==len(p['holes']),'PROFILE_NATIVE_TOPOLOGY')
            s=p['position_um'] if kind=='step' else (0,0,0)
            bb=expected['bounds_um']
            want=[float(sum(bb[i][j])/2+s[i])/1000 for j in (0,1) for i in (0,1)]
            bounds=[want[0],want[1],s[2]/1000,want[2],want[3],(s[2]+p['stock_thickness_um'])/1000]
            require(type(a['bounds_mm']) is list and len(a['bounds_mm'])==6 and all(numeric(v,g-.001,g+.001) for v,g in zip(a['bounds_mm'],bounds)),
                    'PROFILE_NATIVE_PLACEMENT')

def approved_manifest(staged,ids,approved_concept,approved_cad,concept,plan,mesh_cert):
    require(digest(approved_cad) and ids['cad-manifest'][0]==approved_cad,'UNAPPROVED_CAD_MANIFEST')
    code='PROFILE_LINEAGE_MISMATCH'
    try:
        c=json_load(staged['cad-manifest'],CAPS['cad-manifest']);shape(c,ENVELOPE,code)
        require(type(c['schema_version']) is int and c['schema_version']==9 and c['operation']==CAD_OP and
                basename(c['task_id']) and digest(c['task_sha256']) and c['status']=='success' and c['code']=='OK' and
                c['concept_sha256']==approved_concept and c['tool_version']==CAD_PIN and c['checks']==list(CAD_CHECKS),code)
        require(type(c['processes']) is list and len(c['processes'])==2 and all(successful_process(x) for x in c['processes']),code)
        require(type(c['inputs']) is list and len(c['inputs'])==1,code)
        a=c['inputs'][0];shape(a,('role','path','sha256','size'),code)
        require(a['role']=='concept' and basename(a['path']) and type(a['size']) is int and (a['sha256'],a['size'])==ids['concept'],code)
        require(type(c['artifacts']) is list and len(c['artifacts'])==len(V9_ROLES),code)
        final={}
        for a in c['artifacts']:
            shape(a,('role','path','sha256','size','media_type','unit'),code);role=a['role']
            require(type(role) is str and role in V9_ROLES and role not in final and
                    (a['path'],a['media_type'],a['unit'])==V9_ROLES[role] and digest(a['sha256']) and
                    type(a['size']) is int and 0<a['size']<=CAPS.get(role,64<<20),code)
            final[role]=a
        require(sum(x['size'] for x in final.values())<=64<<20,code)
        require(all((final[k]['sha256'],final[k]['size'])==v for k,v in ids.items() if k not in ('concept','cad-manifest')),code)
        metrics=c['measurements'];shape(metrics,{'native','step','tool_version','preflight_seconds','mesh'},code)
        require(numeric(metrics['preflight_seconds'],0,90) and metrics['mesh']==mesh_cert,code)
        validate_native({k:metrics[k] for k in ('native','step','tool_version')},concept,plan)
        return c,final
    except (ValueError,TypeError,KeyError,JobError,OSError):
        raise JobError('invalid_input',code) from None

def assets(directory,roles,budget,identity):
    p={r:directory/t[0] for r,t in roles.items()}
    if {x.name for x in directory.iterdir()}!={x.name for x in p.values()}:
        raise JobError('failed','UNEXPECTED_ARTIFACT')
    for k,v in p.items():
        if k in CAPS:sha(v,CAPS[k])
    return p,identity(p,budget)

def adapt(a,work,staged,g,limits,records,*,version,here,configure,execute,identity,source_check,source_ids):
    start=time.perf_counter(); extras=();scratch=work/'verify';scratch.mkdir()
    metric=scratch/'native.json';budget=limits['artifact_mib']<<20;pin=CAD_PIN if version==9 else BLENDER_PIN
    def unchanged():check_inputs(source_check,staged,source_ids,extras,caps=CAPS)
    def invoke(args):
        try:execute(args,work,limits,records,scratch_mib=256 if version==10 else 0)
        except JobError as e:
            if e.code=='WORKER_FAILED' and records and any(x.startswith('UNSUPPORTED_NATIVE_VERSION: ') for x in records[-1]['log'].splitlines()):
                raise JobError('blocked','UNSUPPORTED_NATIVE_VERSION') from None
            raise
    unchanged()
    concept=json_load(staged['concept'],65536);plan=evaluate(concept);d=a.approved_concept
    docs=exchange(concept,plan,d)
    require(all(0<len(v)<=CAPS[k] for k,v in docs.items()),'PROFILE_OUTPUT_SIZE')
    if version==9:
        p=configure(a.freecad_python);lib=configure(a.freecad_lib,True)
        require((lib/'FreeCAD.so').is_file(),'MISSING_FREECAD_LIBRARY')
        args=[p,'-B',here/'profile_build.py',lib,g,staged['concept']]
        verifier=[p,'-B',here/'profile_verify.py',lib,g,staged['concept'],metric]
    else:
        try:
            require(digest(a.approved_cad_manifest) and source_ids['cad-manifest'][0]==a.approved_cad_manifest,'UNAPPROVED_CAD_MANIFEST')
            require(all(bounded(staged[k],CAPS[k])==docs[k] for k in ('profile-parts','profile-checks')),'PROFILE_EXCHANGE_MISMATCH')
            mesh=json_load(staged['profile-mesh'],4<<20);certificate=certify(mesh,concept,plan,d)
        except ValueError as e:raise JobError('invalid_input',str(e)) from None
        cad,up=approved_manifest(staged,source_ids,d,a.approved_cad_manifest,concept,plan,certificate)
        trace={'concept_sha256':d,'cad_manifest_sha256':a.approved_cad_manifest,'cad_task_sha256':cad['task_sha256'],
               **{r.replace('-','_')+'_sha256':up[r]['sha256'] for r in TRACE_ROLES}}
        trans=transport(concept,plan,mesh,trace,certificate)
        tp,tx=work/'profile-transport.json',work/'profile-trace.json'
        write_json(tp,trans);write_json(tx,trace)
        extras=tuple((x,n,sha(x,n)) for x,n in ((tp,12<<20),(tx,65536)))
        p=configure(a.blender);opts=[p,'--background','--factory-startup','--disable-autoexec','--threads','2','--python-exit-code','7','--python']
        args=[*opts,here/'blender_profile_build.py','--',g,tp]
        verifier=[*opts,here/'blender_profile_verify.py','--',g,staged['concept'],staged['profile-mesh'],tx,scratch,metric]
    dt=round(time.perf_counter()-start,6)
    try:invoke(args)
    finally:unchanged()
    if version==9:
        assets(g,{r:V9_ROLES[r] for r in ('native-cad','step','profile-mesh')},budget,identity)
        try:certificate=certify(json_load(g/'profile-mesh.json',4<<20),concept,plan,d)
        except ValueError as e:raise JobError('failed',str(e)) from None
        for k,v in docs.items():
            with (g/V9_ROLES[k][0]).open('xb') as f:f.write(v)
    paths,before=assets(g,ROLES[version],budget,identity)
    if version==10:check_render_headers(paths)
    try:invoke(verifier)
    finally:
        unchanged()
        if assets(g,ROLES[version],budget,identity)[1]!=before:raise JobError('failed','VALIDATOR_MUTATED_ARTIFACT')
    r=json_load(metric,1<<20)
    require(len(records)==2 and all(successful_process(p) for p in records),'PROFILE_WORKER_RECEIPTS')
    if version==9:
        validate_native(r,concept,plan)
        return paths,pin,list(CAD_CHECKS),dict(r,mesh=certificate,preflight_seconds=dt)
    require(type(r) is dict and r.get('version')==pin and set(r.get('states',{}))=={'assembled','exploded'} and numeric(r.get('worst_error_mm'),0,.005),'PROFILE_SCENE_NATIVE_RECEIPT')
    require(json_load(paths['scene-settings'],1<<20).get('trace')==trace,'PROFILE_SCENE_TRACE')
    return paths,pin,list(SCENE_CHECKS),dict(r,preflight_seconds=dt)
