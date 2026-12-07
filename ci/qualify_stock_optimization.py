"""Pure stock optimization qualification; optional exact inherited CAD bundles."""
from copy import deepcopy
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from design_factory.contracts import JobError, sha
from design_factory.optimization import model as m, report, solver, sources, verify, wire
from design_factory.units.numbers import MODES
from stock_opt_oracle import optimum

ROOT=Path(__file__).resolve().parents[1]
ZERO={k:'0 mm' for k in m.FIELDS}
def dimensions(x,y,z):
    return dict(zip(m.FIELDS,(f'{k} mm' for k in (x,y,z))))
def prof(mode='metric'):
    return {'mode':mode,'fraction_denominator':64,'inch_decimal_places':4,
            'metric_decimal_places':6,'metric_unit':'mm'}
def policies(kerf=1):
    return {mode:{'kerf':f'{kerf} mm','reusable_minimum':dimensions(1,1,1)} for mode in m.MODES}
def stock(id,x,y,z,*,qty=1,mode='crosscut',grain='length',material='oak',buy=False,trim=(0,0,0,0)):
    return {'id':id,'quantity':qty,'mode':mode,'grain':grain,'material':material,'acquisition':buy,
            'dimensions':dimensions(x,y,z),'trim':dict(zip(('start','end','left','right'),(f'{v} mm' for v in trim)))}
def want(id,x,y,z,*,qty=1,mode='crosscut',grain='length',material='oak',rotate=False):
    return {'id':id,'quantity':qty,'mode':mode,'grain':grain,'material':material,
            'rotate':rotate,'allowance':dict(ZERO),'dimensions':dimensions(x,y,z)}
def manual(d,s,kerf=1):
    return {'schema_version':1,'source_mode':'manual','demands':d,'assemblies':[],'inventory':s,'policies':policies(kerf)}
def assumptions(mode,dims,stock_sizes,*,rot=False,k=1,trim=None,buy=True):
    d=tuple(m.Demand(f'd-{i}',mode,'oak',x,(0,0,0),'neutral',rot,{}) for i,x in enumerate(dims))
    stock=tuple(m.Stock(f's-{i}',mode,'oak',x,'neutral',i>0 and buy,trim or (0,0,0,0),k,(2,1,1))
                for i,x in enumerate(stock_sizes))
    return d,stock
def write(p,v):
    p.write_bytes(report.canonical(v))
def denial(f, code):
    try:
        f()
    except JobError as e:
        assert e.code==code,(e.code,code)
        return e.code
    raise AssertionError('unexpected acceptance '+code)
def idrow(role,p):
    return {'role':role,'path':p.name,**report.identity(p.read_bytes())}

class Qualification:
    def __init__(self,out,prior):
        self.out=out; self.prior=prior;self.records={};self.metrics=[]
        out.mkdir(parents=True,exist_ok=False)
    def phase(self, label, fn, ceiling=5):
        t=time.perf_counter();c=time.process_time()
        value=fn()
        wall=time.perf_counter()-t
        self.metrics.append({'phase':label,'wall_seconds':wall,'process_cpu_seconds':time.process_time()-c,
                             'python_highwater_kib':resource.getrusage(resource.RUSAGE_SELF).ru_maxrss})
        assert wall<=ceiling and self.metrics[-1]['python_highwater_kib']<=262144,self.metrics[-1]
        return value
    def direct(self,id,d,s,*,expected=None,oracle=False,limit=m.STATES):
        p=self.phase('solver:'+id,lambda:solver.solve(d,s,limit))
        obs=self.phase('certificate:'+id,lambda:verify.verify(p,d,s))
        if expected is not None:
            assert p['status']==expected,p
        rec={'solution':p,'accounting':obs}
        if oracle:
            rec['oracle']=optimum(d,s)
        self.records[id]=rec
        return p,obs
    def task(self,id,doc,settings=None,fixture_roles=None):
        dst=self.out/id;dst.mkdir()
        inputs=dst/'inputs';inputs.mkdir()
        output=dst/'outputs';output.mkdir()
        rp=inputs/'request.json';write(rp,doc)
        rows=[idrow('request',rp)]
        for prefix, data in (fixture_roles or {}).items():
            for role,p in data.items():
                dest=inputs/f'{prefix}-{p.name.lower()}'
                shutil.copyfile(p,dest)
                rows.append(idrow(f'{prefix}:{role}',dest))
        req=rows[0]['sha256']
        task={'schema_version':11,'operation':m.OP,'task_id':id,'concept_sha256':req,
              'inputs':rows,'presentation':settings or prof()}
        write(inputs/'task.json',task)
        a=SimpleNamespace(approved_concept=req,approved_cad_manifest=None,
            approved_stock_source=[r['concept_sha256']+':'+r['manifest_sha256'] for r in doc['assemblies']])
        return inputs,output,task,a
    def cli(self, inputs,output,a,expected='OK'):
        cmd=[sys.executable,'-B','-m','design_factory','run','--task','task.json',
             '--input-root',str(inputs),'--output-root',str(output),'--approved-concept',a.approved_concept]
        for v in a.approved_stock_source:
            cmd+=['--approved-stock-source',v]
        t=time.perf_counter();c0=resource.getrusage(resource.RUSAGE_CHILDREN)
        p=subprocess.run(cmd,cwd=ROOT,capture_output=True,timeout=30)
        c1=resource.getrusage(resource.RUSAGE_CHILDREN);elapsed=time.perf_counter()-t
        (output.parent/'stdout.json').write_bytes(p.stdout)
        (output.parent/'stderr.log').write_bytes(p.stderr)
        obj=json.loads(p.stdout)
        assert obj['code']==expected and bool(p.returncode)==(expected!='OK'),(obj,p.stderr.decode())
        self.metrics.append({'phase':'cli:'+output.parent.name,'wall_seconds':elapsed,
            'child_cpu_seconds':c1.ru_utime-c0.ru_utime+c1.ru_stime-c0.ru_stime,'child_highwater_kib':c1.ru_maxrss})
        assert elapsed<=30 and c1.ru_maxrss<=262144
        if expected!='OK':
            assert not list(output.iterdir()),list(output.iterdir())
            return obj,{},{}
        out=output/obj['task_id']
        assert json.loads((out/'result.json').read_text())==obj
        docs={r['role']:(out/r['path']).read_bytes() for r in obj['artifacts']}
        assert all(report.identity(docs[r['role']])=={k:r[k] for k in ('sha256','size')} for r in obj['artifacts'])
        assert len(docs)==len(obj['artifacts']) and set(p.name for p in out.iterdir())=={'result.json',*(r['path'] for r in obj['artifacts'])}
        report.verify_docs(docs,json.loads((inputs/'task.json').read_text())['presentation'])
        self.metrics[-1]['artifact_bytes']=sum(map(len,docs.values()))
        return obj,json.loads(docs['stock-plan']),docs
    def run_cad(self):
        if self.prior is None:
            self.records['CAD_HOSTED_FIXTURES']='NOT_RUN in standalone mode; supply independently retained bundles'
            return
        entries={}
        for v in (2,3,5,7,9):
            n,cap=sources.contract(v);f={k:self.prior/str(v)/p for k,p in n.items()}
            ids={k:sha(p,cap[k]) for k,p in f.items()}
            ca,ma=ids['concept'][0],ids['cad-manifest'][0]
            a={'id':'v'+str(v),'version':v,'concept_sha256':ca,'manifest_sha256':ma,
               'material_map':{k:k for k in {2:['plywood','shelf_stock'],3:['plywood'],5:['birch'],7:['oak'],9:['pine']}[v]},
               'default':{'mode':'guillotine','rotate':False,'allowance':ZERO},'overrides':{},'exclusions':[]}
            if v==5:
                a['exclusions']=[{'id':ca+':dowel-'+str(i)+'@1','reason':'unsupported-cylinder'} for i in (1,2)]
            if v==9:
                c=json.loads(f['concept'].read_text());a['material_map']={x['material']:x['material'] for x in c['parts']}
            d,e=sources.convert_cad([a],{a['id']:(f,ids)},{(ca,ma)})
            stock_rows=[stock('v'+str(v)+'-s'+str(j),*(Fraction(x,16000) for x in x.raw),
                              mode='guillotine',material=x.material,grain=x.grain)
                              for j,x in enumerate(d)]
            for r,x in zip(stock_rows,d):
                # Existing fixtures are integer micrometres. Use explicit um
                # even where mm dimensions would have fractional text.
                r['dimensions']=dict(zip(m.FIELDS,(f'{u//16} um' for u in x.raw)))
                assert all(u%16==0 for u in x.raw)
            entries[v]=(a,f,d,e,stock_rows)
        for key, vs in [('O05-legacy',(2,3)),('O05-scoped',(5,)),('O06-four-assemblies',(2,3,7,9))]:
            rec=[entries[v] for v in vs]
            req=manual([],sum((r[-1] for r in rec),[]));req.update(source_mode='cad',assemblies=[r[0] for r in rec])
            ip,op,task,a=self.task(key.lower(),req,fixture_roles={r[0]['id']:r[1] for r in rec})
            _,observed,_=self.cli(ip,op,a)
            assert len(observed['demands'])==sum(len(r[2]) for r in rec)
            assert observed['coverage']==('SCOPED_PLAN' if 5 in vs else 'COMPLETE_PLAN')
            assert len(observed['excluded'])==sum(len(r[3]) for r in rec)
            assert all(r['source']['authority']=='cad' for r in observed['demands'])
            expected={x.id:x.raw for z in rec for x in z[2]}
            assert {r['id']:tuple(r['raw']) for r in observed['demands']}==expected
            self.records[key]={'demands':len(expected),'sources':list(vs),'status':observed['coverage']}
            if 7 in vs:
                a7=entries[7][0]['concept_sha256'];raw={r['source']['row_id']:r for r in observed['demands'] if r['id'].startswith(a7)}
                assert raw['member-02']['raw']==[200000*16,25000*16,19050*16]
                d9=next(r for r in observed['demands'] if r['source']['task_version']==9)
                assert d9['raw']==[100000*16,80000*16,10000*16] and d9['source']['material_pointer'].startswith('/concept/')
        for tag,bad,code in [('cad-cylinder',5,'OPTIMIZATION_UNSUPPORTED_CYLINDER'),
                             ('cad-tamper',7,'OPTIMIZATION_CAD_APPROVAL'),
                             ('cad-tamper-bound',7,'MEASUREMENT_SOURCE_MISMATCH'),
                             ('cad-roles',9,'OPTIMIZATION_SOURCE_ROSTER')]:
            r,f,_,_,items=entries[bad]
            r=deepcopy(r);req=manual([],items);req.update(source_mode='cad',assemblies=[r])
            if tag=='cad-cylinder':
                r['exclusions']=[]
            ip,op,t,a=self.task(tag,req,fixture_roles={r['id']:f})
            if tag.startswith('cad-tamper'):
                cut=next(x for x in t['inputs'] if x['role'].endswith(':cutlist'))
                cp=ip/cut['path'];cp.write_bytes(cp.read_bytes().replace(b'member-01',b'member-xx'))
                cut.update(report.identity(cp.read_bytes()))
                man=next(x for x in t['inputs'] if x['role'].endswith(':cad-manifest'))
                mp=ip/man['path'];mj=json.loads(mp.read_text());orig=r['manifest_sha256']
                ar=next(x for x in mj['artifacts'] if x['role']=='cutlist')
                ar.update(report.identity(cp.read_bytes()));write(mp,mj);man.update(report.identity(mp.read_bytes()))
                r['manifest_sha256']=man['sha256'];write(ip/'request.json',req)
                t['inputs'][0].update(report.identity((ip/'request.json').read_bytes()))
                a.approved_concept=t['concept_sha256']=t['inputs'][0]['sha256']
                if tag.endswith('bound'):
                    a.approved_stock_source=[r['concept_sha256']+':'+r['manifest_sha256']]
            if tag=='cad-roles':
                t['inputs'].pop()
            write(ip/'task.json',t)
            self.cli(ip,op,a,code)
            self.records[tag]=code

    def qualify(self):
        # O01: exact/no final kerf; trim inclusive hand calculation; fixed greedy counterexamples.
        d,s=assumptions('crosscut',[(10,3,2)],[(10,3,2)])
        p,o=self.direct('O01-exact',d,s,expected='OPTIMAL_PROVEN',oracle=True)
        assert p['score']==[0,0,60,0,0] and o[0]['cuts']==[]
        d,s=assumptions('crosscut',[(4,3,2),(5,3,2)],[(14,3,2)],k=1,trim=(1,1,0,0))
        p,o=self.direct('O01-conservation',d,s,oracle=True)
        assert o[0]['volume']==dict(gross=84,usable=72,allocated=54,allowance=0,raw=54,trim=12,
                                     kerf=12,reusable=0,scrap=6,waste=30)
        for mode,a,b in [('crosscut',[(3,1,2),(6,1,2),(4,1,2),(3,1,2)],[(12,1,2),(9,1,2)]),
                         ('guillotine',[(6,2,2),(2,3,2),(6,6,2),(3,4,2)],[(14,8,2),(12,8,2)])]:
            d,s=assumptions(mode,a,b,rot=mode=='guillotine')
            ident='O01-greedy' if mode=='crosscut' else 'O03-greedy'
            p,o=self.direct(ident,d,s,oracle=True)
            oracle=self.records[ident]['oracle']
            assert p['score']<p['baseline'] and oracle['status']=='OPTIMAL' and tuple(p['score'])==oracle['score']
        from random import Random
        seed=Random(31907)
        for mode in m.MODES:
            for j in range(10):
                w=lambda:1 if mode=='crosscut' else seed.randint(2,5)
                d,s=assumptions(mode,[(seed.randint(2,7),w(),1) for _ in range(2+j%3)],
                          [(8,1 if mode=='crosscut' else 7,1),(9,1 if mode=='crosscut' else 6,1)],
                          rot=mode=='guillotine')
                key=f'oracle-{mode}-{j}'
                p,_=self.direct(key,d,s,oracle=True)
                opt=self.records[key]['oracle']
                if p['score'] is not None and opt['status']=='OPTIMAL':
                    assert tuple(p['score'])>=opt['score']
                if p['status']=='PROVEN_INFEASIBLE':
                    assert opt['status']=='INFEASIBLE',opt
        # O02: objective chooses inventory over smaller prospective stock.
        r=manual([want('piece',20,10,5,qty=2),want('different',16,7,4,material='pine')],
                 [stock('existing',45,10,5),stock('purchase',20,10,5,qty=2,buy=True),
                  stock('pine',16,7,4,material='pine'),stock('wrong',50,11,5)])
        ip,op,_,a=self.task('o02-inventory',r)
        _,p,_=self.cli(ip,op,a);assert p['result']['score'][0]==0 and len(p['accounting'])==2
        assert p['unallocated']==['purchase@1','purchase@2','wrong@1']
        self.records['O02']={'score':p['result']['score'],'unallocated':p['unallocated']}
        # O03 rotation required to meet grain and exact shape.
        d=(m.Demand('d','guillotine','oak',(8,5,1),(0,0,0),'width',True,{}),)
        s=(m.Stock('s','guillotine','oak',(5,8,1),'length',False,(0,0,0,0),1,(1,1,1)),)
        _,obs=self.direct('O03-rotation',d,s,expected='OPTIMAL_PROVEN',oracle=True)
        assert obs[0]['blanks'][0]['rotation']==90
        from dataclasses import replace
        self.direct('O03-grain-deny',(replace(d[0],rotate=False),),s,expected='PROVEN_INFEASIBLE',oracle=True)
        # O04: repeated rectangles, exact edge threshold, no partial kerf.
        d,s=assumptions('guillotine',[(5,5,1)],[(6,5,1)],k=2)
        self.direct('O04-short-kerf',d,s,expected='PROVEN_INFEASIBLE',oracle=True)
        d,s=assumptions('guillotine',[(5,5,1)],[(7,5,1)],k=2)
        _,obs=self.direct('O04-kerf-only',d,s,oracle=True)
        assert obs[0]['cuts'][0]['high'] is None
        d,s=assumptions('guillotine',[(4,4,1),(4,4,1)],[(14,10,1)],k=1,trim=(1,1,1,1))
        s=(replace(s[0],reuse=(2,3,1)),)
        p,obs=self.direct('O04-panel',d,s,oracle=True)
        assert obs[0]['volume']['trim']==44
        assert all((b['class']=='reusable')==(b['box'][2]>=2 and b['box'][3]>=3) for b in obs[0]['remnants'])
        # O07: all presentation choices read back independently on identical plan bytes.
        r=manual([want('piece',25.4,10,5)], [stock('board',65,10,5)])
        r['demands'][0]['allowance']['length']='1/128 in'
        r['policies']['crosscut']['kerf']='1/32 in'
        by_mode={}
        for mode in MODES:
            ip,op,task,a=self.task('o07-'+mode,r,settings=prof(mode))
            _,p,docs=self.cli(ip,op,a)
            by_mode[mode]={'plan':report.identity(docs['stock-plan']),
                           'ledger':report.identity(docs['display-ledger']),
                           'records':json.loads(docs['display-ledger'])['count']}
        assert len({x['plan']['sha256'] for x in by_mode.values()})==1
        assert len({x['ledger']['sha256'] for x in by_mode.values()})==5
        assert m.tick('25.4 mm')==m.tick('1 in')==m.tick('1.0000 in')
        exact=[m.tick(f'1/{n} in') for n in (16,32,64,128)]
        assert exact==[25400,12700,6350,3175]
        denial(lambda:m.tick('0.000001 mm'),'OPTIMIZATION_GRID')
        self.records['O07']={'profiles':by_mode,'fractional_ticks':exact}
        # O08: cap vs impossible and direct independent mutations.
        d,s=assumptions('guillotine',[(3,3,1),(4,4,1)],[(9,6,1)],k=1)
        self.direct('O08-budget',d,s,expected='NO_PLAN_FOUND',limit=0)
        impossible=(replace(d[0],material='pine'),d[1])
        self.direct('O08-no-compatible-stock',impossible,s,expected='PROVEN_INFEASIBLE',oracle=True)
        ip,op,_,a=self.task('o08-no-stock',manual([want('piece',10,5,1)], [stock('wrong',30,5,1,material='pine')]))
        _,no_plan,diags=self.cli(ip,op,a)
        assert no_plan['coverage']=='NO_PLAN' and no_plan['result']['status']=='PROVEN_INFEASIBLE'
        assert 'shortages' in diags and 'cut-schedule' not in diags and 'stock-layout' not in diags
        p,o=self.direct('O08-certificate',d,s)
        mut=[]
        for k in ('score','status','gap','orientation','missing','overlap','remnant','coverage'):
            bad=deepcopy(p);nodes=bad['trees'][0]['nodes']
            cut=next(n for n in nodes.values() if 'axis' in n)
            leaf=next(n for n in nodes.values() if 'demand' in n)
            if k=='score':bad['score'][2]+=1
            if k=='status':bad['status']='OPTIMAL_PROVEN'
            if k=='gap':cut['at']+=1
            if k=='orientation':leaf['rotation']=90
            if k=='missing':nodes.pop('r0')
            if k=='overlap':cut['at']=1000
            if k=='remnant':next(n for n in nodes.values() if 'remnant' in n)['remnant']='not-a-class'
            if k=='coverage':leaf['demand']='missing-demand'
            mut.append([k,denial(lambda:verify.verify(bad,d,s),
                           'OPTIMIZATION_UNPROVEN_OPTIMALITY' if k=='status' else 'OPTIMIZATION_CERTIFICATE')])
        self.records['O08-mutations']=mut
        # O09: 32 stock, 64 demands, both modes and many groups at max length.
        deep_d=tuple(m.Demand(f'd-{i}','crosscut','oak',(1,1,1),(0,0,0),'length',False,{}) for i in range(64))
        deep_s=(m.Stock('s','crosscut','oak',(127,1,1),'length',False,(0,0,0,0),1,(1,1,1)),)
        deep,readback=self.direct('O09-depth-exact-64',deep_d,deep_s,expected='FEASIBLE')
        assert len(readback[0]['cuts'])==63 and len(readback[0]['blanks'])==64
        assert max(map(len,deep['trees'][0]['nodes']))==64
        assert deep['score']==[0,0,127,63,63]
        budget,readback=self.direct('O09-count-terminal-state',deep_d[:1],deep_s,limit=1,expected='NO_PLAN_FOUND')
        assert budget['states']==1 and budget['budget_exhausted']

        r=manual([want('stick',2047,10,5,qty=32),want('panel',2047,20,8,qty=32,mode='guillotine')],
                 [stock('stick',4096,10,5,qty=16),stock('panel',4096,20,8,qty=16,mode='guillotine')])
        d,s,e=m.ingress(r,None)
        p,o=self.direct('O09-boundary',d,s,expected='FEASIBLE')
        assert len(p['trees'])==32 and sum(len(r['blanks']) for r in o)==64
        plan=report.plan_document(p,o,d,s,e,{'request_sha256':'0'*64})
        docs=self.phase('presentation:O09-dual',lambda:report.render(plan,prof('dual-decimal')))
        self.phase('presentation-proof:O09-dual',lambda:report.verify_docs(docs,prof('dual-decimal')))
        assert sum(map(len,docs.values()))<=m.OUTPUT
        for rid,doc in [('o09-full',r),('o09-reordered',{**r,'inventory':r['inventory'][::-1],'demands':r['demands'][::-1]})]:
            ip,op,_,a=self.task(rid,doc,settings=prof('dual-decimal'))
            _,actual,_=self.cli(ip,op,a)
            assert actual['result']==p and actual['accounting']==plan['accounting']
        many=manual([want('want-'+str(i),1,1,1,qty=2,material='m'+str(i)) for i in range(32)],
            [stock('stock-'+str(i),2,1,1,material='m'+str(i)) for i in range(32)],kerf=0)
        u,v,e=m.ingress(many,None)
        p,_=self.direct('O09-32-groups',u,v,expected='FEASIBLE')
        assert len(p['trees'])==32
        big=deepcopy(r);big['demands'][0]['quantity']+=1
        self.records['O09-over-cap']=denial(lambda:m.ingress(big,None),'OPTIMIZATION_LIMIT')
        # O10: fresh command path denies malformed requests; mutation and commit rollback are injected locally.
        self.run_cad()
        negative={}
        for tag,code in [('duplicate','DUPLICATE_FIELD'),('link','PATH_NOT_CANONICAL'),
                         ('traversal','UNSAFE_ARTIFACT_NAME'),('overlimit','OPTIMIZATION_LIMIT'),
                         ('grid','OPTIMIZATION_GRID'),('wrong-version','INVALID_SCHEMA'),('unapproved','UNAPPROVED_CONCEPT')]:
            req=manual([want('one',10,5,1)],[stock('board',30,5,1)])
            if tag=='overlimit':req['inventory'][0]['quantity']=33
            if tag=='grid':req['demands'][0]['dimensions']['length']='0.000001 mm'
            ip,op,t,a=self.task('deny-'+tag,req)
            rp=ip/'request.json'
            if tag=='duplicate':
                rp.write_bytes(rp.read_bytes().replace(b'{"assemblies":',b'{"source_mode":"manual","assemblies":',1))
                t['inputs'][0].update(report.identity(rp.read_bytes()));a.approved_concept=t['concept_sha256']=t['inputs'][0]['sha256']
            if tag=='link':
                rp.rename(ip/'linked.json');rp.symlink_to(ip/'linked.json')
            if tag=='traversal':t['inputs'][0]['path']='../request.json'
            if tag=='wrong-version':t['schema_version']=10
            if tag=='unapproved':a.approved_concept='a'*64
            write(ip/'task.json',t);self.cli(ip,op,a,code);negative[tag]=code
            if tag=='link':
                rp.unlink()  # Preserve result and target, not a hosted artifact symlink.
        req=manual([want('one',10,5,1)],[stock('board',30,5,1)])
        for tag in ('source-mutation','output-conflict','rollback'):
            ip,op,t,a=self.task('deny-'+tag,req)
            res={'schema_version':1,'inputs':[],'artifacts':[],'processes':[]}
            invoke=lambda:wire.run(a,t,ip/'task.json',ip,op,res)
            if tag=='source-mutation':
                old=report.render
                def mutate(*args):
                    result=old(*args)
                    (ip/'request.json').write_bytes((ip/'request.json').read_bytes()+b' ')
                    return result
                with patch.object(report,'render',mutate):
                    negative[tag]=denial(invoke,'WORKER_MUTATED_INPUT')
                assert not list(op.iterdir())
            if tag=='output-conflict':
                keep=op/t['task_id'];keep.mkdir();sentinel=keep/'keep.txt';sentinel.write_text('keep')
                negative[tag]=denial(invoke,'OUTPUT_EXISTS')
                assert list(keep.iterdir())==[sentinel] and sentinel.read_text()=='keep'
            if tag=='rollback':
                old=Path.replace
                def fault(path,target):
                    if target.name=='stock-plan.json':raise OSError('fixture commit fault')
                    return old(path,target)
                with patch.object(Path,'replace',fault):
                    try:invoke()
                    except OSError as exc:assert str(exc)=='fixture commit fault'
                    else:raise AssertionError('failed to inject commit fault')
                assert not list(op.iterdir());negative[tag]='ROLLBACK_NO_MARKER'
        d,s,e=m.ingress(req,None);p=solver.solve(d,s)
        valid=report.render(report.plan_document(p,verify.verify(p,d,s),d,s,e,{}),prof())
        for key,change,code in (
            ('stock-layout',lambda b:b.replace(b'<title>',b'<script></script><title>'),'OPTIMIZATION_REPORT'),
            ('cut-schedule',lambda b:b+b'bad,row\n','OPTIMIZATION_REPORT'),
            ('display-ledger',lambda b:b.replace(b'"quantity":"area"',b'"quantity":"volume"',1),'OPTIMIZATION_DISPLAY'),
            ('artifact-manifest',lambda b:b.replace(b'"files":[',b'"files_fake":[',1),'OPTIMIZATION_MANIFEST')):
            wrong={**valid,key:change(valid[key])}
            assert wrong[key]!=valid[key]
            negative[key]=denial(lambda:report.verify_docs(wrong,prof()),code)
        self.records['O10']=negative

def main():
    target=Path(sys.argv[1]).resolve()
    q=Qualification(target,Path(sys.argv[2]).resolve() if len(sys.argv)>2 else None)
    try:
        q.qualify()
    finally:
        write(target/'qualification.json',{'fixtures':q.records,'metrics':q.metrics,
              'python':sys.version,'platform':sys.platform,'unit':'1/16 um'})
    print(f"PASS: {len(q.records)} check groups, {len(q.metrics)} phase observations")
if __name__=='__main__':main()
