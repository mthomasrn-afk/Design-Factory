"""Bounded v11 CLI staging, trust binding and no-clobber commit."""
import hashlib
from pathlib import Path
import shutil
import signal
import tempfile
from ..contracts import JobError, bounded, json_load, local_artifact, require, sha, shape, write_json
from ..units.numbers import profile
from . import model as m, report, solver, sources, verify

def stage(inputs, task, request, folders, work, result):
    expected={'request':(None,'request.json',m.REQUEST)}
    assemblies= m.rows(request.get('assemblies'),m.ASSEMBLIES)
    for v in assemblies:
        require(type(v) is dict)
        label=m.name(v.get('id'));require(len(label)<=24 and label not in folders,'OPTIMIZATION_SOURCE_ROSTER')
        folders[label]=({}, {})
        n,caps=sources.contract(v.get('version'))
        for role,path in n.items():
            key=label+':'+role
            expected[key]=(label,path,caps[role])
    specs={}
    for row in m.rows(task['inputs'],60,1):
        shape(row,('role','path','sha256','size'))
        role=row['role']
        require(type(role) is str and role not in specs and role in expected,'OPTIMIZATION_SOURCE_ROSTER')
        specs[role]=row
        m.integer(row['size'],1,expected[role][2]);m.digest(row['sha256'])
        local_artifact(inputs,row['path'])
    require(set(specs)==set(expected),'OPTIMIZATION_SOURCE_ROSTER')
    require(sum(row['size'] for row in specs.values())<=m.INPUT,'OPTIMIZATION_INPUT_CAP')
    require(len({row['path'] for row in specs.values()})==len(specs),'OPTIMIZATION_SOURCE_ROSTER')
    originals={}
    for role, (group, filename, cap) in sorted(expected.items()):
        row=specs[role]
        original=inputs/row['path']
        if role=='request':
            original_sha=sha(original,cap)
            require(original_sha==(row['sha256'],row['size']),'INPUT_HASH_MISMATCH')
        else:
            b=bounded(original,min(cap,row['size']));original_sha=(hashlib.sha256(b).hexdigest(),len(b))
            require(original_sha==(row['sha256'],row['size']),'INPUT_HASH_MISMATCH')
            folder=work/('assembly-'+group);folder.mkdir(exist_ok=True)
            target=folder/filename
            with target.open('xb') as f:
                f.write(b)
            local_role=role.split(':',1)[1]
            folders[group][0][local_role]=target
            folders[group][1][local_role]=original_sha
        originals[role]=(original,original_sha,cap)
        result['inputs'].append(row.copy())
    return originals

def run(a, task, task_path, inputs, outputs, result):
    def timeout(_sig,_frame):
        raise JobError('timeout','OPTIMIZATION_DEADLINE')
    old=signal.signal(signal.SIGALRM,timeout)
    signal.setitimer(signal.ITIMER_REAL,30.0)
    try:
        _run(a,task,task_path,inputs,outputs,result)
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        signal.signal(signal.SIGALRM,old)

def _run(a, task, task_path, inputs, outputs, result):
    shape(task,('schema_version','operation','task_id','concept_sha256','inputs','presentation'))
    result.update(schema_version=11,operation=m.OP,task_id=m.name(task['task_id']))
    binding=sha(task_path,m.TASK)
    require(json_load(task_path,m.TASK)==task and sha(task_path,m.TASK)==binding,'TASK_MUTATED')
    result['task_sha256']=binding[0]
    final=local_artifact(outputs,task['task_id'])
    if final.exists() or final.is_symlink():
        raise JobError('blocked','OUTPUT_EXISTS')
    approved=m.digest(task['concept_sha256'])
    require(a.approved_concept==approved,'UNAPPROVED_CONCEPT')
    settings=profile(task['presentation'])
    checks=set()
    for x in m.rows(a.approved_stock_source,m.ASSEMBLIES):
        parts=x.split(':')
        require(len(parts)==2,'OPTIMIZATION_CAD_APPROVAL')
        pair=tuple(m.digest(x) for x in parts)
        require(pair not in checks,'OPTIMIZATION_CAD_APPROVAL');checks.add(pair)
    require(not a.approved_cad_manifest,'OPTIMIZATION_CAD_APPROVAL')
    request_rows=[r for r in m.rows(task['inputs'],60,1) if type(r) is dict and r.get('role')=='request']
    require(len(request_rows)==1 and request_rows[0].get('sha256')==approved,'UNAPPROVED_CONCEPT')
    req_path=local_artifact(inputs,request_rows[0].get('path'))
    request_bytes=bounded(req_path,m.REQUEST)
    require(hashlib.sha256(request_bytes).hexdigest()==approved,'UNAPPROVED_CONCEPT')
    with tempfile.TemporaryDirectory(prefix='.design-',dir=outputs) as directory:
        work=Path(directory)
        frozen=work/'request.json'
        with frozen.open('xb') as f:
            f.write(request_bytes)
        request=json_load(frozen,m.REQUEST)
        require(type(request) is dict)
        folders={}
        originals=stage(inputs,task,request,folders,work,result)
        if request.get('source_mode')=='manual':
            require(not checks and not folders,'OPTIMIZATION_SOURCE_ROSTER')
        d,s,exclusions=m.ingress(request,lambda rows:sources.convert_cad(rows,folders,checks))
        solution=solver.solve(d,s)
        observed=verify.verify(solution,d,s)
        plan=report.plan_document(solution,observed,d,s,exclusions,
            {'request_sha256':approved,'source_mode':request['source_mode'],
             'inputs':[{'role':k,'sha256':ident[0],'size':ident[1]}
                      for k,(_,ident,_) in sorted(originals.items()) if k!='request']})
        docs=report.render(plan,settings)
        report.verify_docs(docs,settings)
        assets=[]
        for role,data in sorted(docs.items()):
            filename,media,unit=report.ROLES[role]
            with (work/filename).open('xb') as f:
                f.write(data)
            assets.append({'role':role,'path':filename,'media_type':media,'unit':unit,**report.identity(data)})
        try:
            stable=sha(task_path,m.TASK)==binding and all(sha(p,cap)==old for p,old,cap in originals.values())
        except (OSError,JobError):
            stable=False
        if not stable:
            raise JobError('failed','WORKER_MUTATED_INPUT')
        complete={**result,'status':'success','code':'OK','artifacts':assets,
                  'concept_sha256':approved,'tool_version':'stdlib-stock-v1',
                  'plan_status':solution['status'],'coverage':plan['coverage'],
                  'checks':['trusted-input-binding','independent-certificate','conservation','reports-readback','phase-no-clobber']}
        marker=work/'completed.json'
        write_json(marker,complete)
        try:
            final.mkdir(mode=0o700)
        except FileExistsError:
            raise JobError('blocked','OUTPUT_EXISTS') from None
        try:
            for item in assets:
                (work/item['path']).replace(final/item['path'])
            marker.replace(final/'result.json')
        except BaseException:
            shutil.rmtree(final)
            raise
        result.update(complete)
