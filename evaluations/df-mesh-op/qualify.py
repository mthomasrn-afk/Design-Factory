# SPDX-License-Identifier: MIT
"""Native synthetic witness of the actual Factory CLI, with independent analytic box expectations."""
import argparse,copy,hashlib,json,math,os,pathlib,subprocess,sys,tempfile
HERE=pathlib.Path(__file__).resolve().parent
TOP=HERE.parents[1]
TOL=1e-5
def require(ok,label):
    if not ok:raise RuntimeError(label)
def write(p,obj): p.write_bytes((json.dumps(obj,sort_keys=True,indent=2)+'\n').encode())
def box(path,x=2,y=2,z=2,kind='closed'):
    x,y,z=x/2,y/2,z/2
    vertices=[(-x,-y,-z),(x,-y,-z),(x,y,-z),(-x,y,-z),(-x,-y,z),(x,-y,z),(x,y,z),(-x,y,z)]
    faces=[(1,3,2),(1,4,3),(5,6,7),(5,7,8),(1,2,6),(1,6,5),(2,3,7),(2,7,6),(3,4,8),(3,8,7),(4,1,5),(4,5,8)]
    if kind=='open':faces.pop()
    if kind=='degenerate':faces.append((1,1,2))
    if kind=='winding':faces[0]=tuple(reversed(faces[0]))
    path.write_text(''.join('v %s %s %s\n'%p for p in vertices)+''.join('f %s %s %s\n'%p for p in faces),encoding='ascii',newline='\n')
def transform(x=0,y=0,z=0,rot=False):
    return [[0,-1,0,x],[1,0,0,y],[0,0,1,z],[0,0,0,1]] if rot else [[1,0,0,x],[0,1,0,y],[0,0,1,z],[0,0,0,1]]
def part(name,file,x=0,y=0,z=0,rot=False,parent=None):
    d={'id':name,'file':file,'transform':transform(x,y,z,rot)}
    if parent:d['parent']=parent
    return d
def spec(parts,required=.2):return {'unit':'mm','tolerance':TOL,'minimum_clearance':required,'parts':parts}
def invoke(args):
    return subprocess.run([sys.executable,'-B','-m','design_factory',*map(str,args)],cwd=TOP,capture_output=True,text=True,timeout=45)
def near(a,b):return isinstance(a,(int,float)) and math.isclose(a,b,abs_tol=TOL,rel_tol=0)
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--evidence',type=pathlib.Path,required=True);ap.add_argument('--consumer-only',action='store_true');args=ap.parse_args()
    evidence=args.evidence.resolve();evidence.mkdir(parents=True,exist_ok=True)
    cases=[]; failures=[]
    cap=invoke(['capabilities']);require(cap.returncode==0 and 'mesh.assess' in json.loads(cap.stdout),'capability missing')
    require(invoke(['--version']).returncode==0,'version failure')
    def attempt(name,s,oracle,expect):
        inp=root/(name+'.json');out=root/(name+'-report.json');write(inp,s)
        r=invoke(['mesh','--input',inp,'--output',out]);d=json.loads(out.read_text()) if out.exists() else None
        try:
            require(r.returncode in expect,'unexpected exit '+str(r.returncode))
            require(oracle(d),'oracle mismatch')
            status='PASS'
        except Exception as exc:
            status='FAIL';failures.append(name)
        record={'id':name,'status':status,'exit':r.returncode,'expected_exit':expect,'input':s,'report':d,'stdout':r.stdout,'stderr':r.stderr,'report_sha256':hashlib.sha256(out.read_bytes()).hexdigest() if out.exists() else None}
        cases.append(record)
        write(evidence/'cases.json',cases)
        return d
    def pair(s):return s['pairs']['base|moving']
    def paircase(x,clearance=.2,file='cube.obj'):return spec([part('base','cube.obj'),part('moving',file,x)],clearance)
    def accepted(d,dist):
        return d and d['clearance_status']=='ACCEPTED' and pair(d)['clearance']=='ACCEPTED' and near(pair(d)['minimum_distance'],dist)
    def refused(d):return d and d['clearance_status']=='NOT_ACCEPTED'
    with tempfile.TemporaryDirectory(prefix='df-mesh-synth-') as t:
        root=pathlib.Path(t)
        box(root/'cube.obj');box(root/'smaller.obj',1,1,1);box(root/'long.obj',2,4,2)
        for kind in ['open','degenerate','winding']:box(root/(kind+'.obj'),kind=kind)
        if not args.consumer_only:
            attempt('M01',paircase(3),lambda d:accepted(d,1),[0])
            attempt('M02',paircase(2),lambda d:refused(d) and pair(d)['classification']!='SEPARATED',[1])
            attempt('M03',paircase(1),lambda d:refused(d) and pair(d)['fcl_collision'] is True,[1])
            attempt('M04',paircase(2.1),lambda d:refused(d) and pair(d)['clearance']=='INSUFFICIENT' and near(pair(d)['minimum_distance'],.1),[1])
            attempt('M05',paircase(2.3),lambda d:accepted(d,.3),[0])
            m6=spec([part('base','cube.obj'),part('moving','long.obj',4,rot=True)])
            attempt('M06',m6,lambda d:accepted(d,1),[0])
            attempt('M07',paircase(0,file='smaller.obj'),lambda d:refused(d) and pair(d)['classification']!='SEPARATED',[1])
            for ident,kind,clas in [('M08','open','INDETERMINATE_OPEN_GEOMETRY'),('M09','degenerate','INDETERMINATE_DEGENERATE_GEOMETRY'),('M10','winding','INDETERMINATE_ORIENTATION_OR_COMPONENTS')]:
                attempt(ident,paircase(3,file=kind+'.obj'),lambda d,c=clas:refused(d) and pair(d)['classification']==c,[1])
            attempt('M11',paircase(3,file='absent.obj'),lambda d:d is None,[2])
            invalid=paircase(3);invalid['parts'][1]['transform'][0][0]=2
            attempt('M12',invalid,lambda d:d is None,[2])
            duplicate=paircase(3);duplicate['parts'][1]['id']='base'
            attempt('M13',duplicate,lambda d:d is None,[2])
            # Real backend absence in this owned venv only (no mock).
            import importlib.util
            backend=pathlib.Path(importlib.util.find_spec('fcl').origin).parent
            require(pathlib.Path(sys.prefix).resolve() in backend.resolve().parents and backend.name=='fcl','backend outside test venv')
            hidden=backend.with_name('fcl-held-for-test')
            backend.rename(hidden)
            try:attempt('M14',paircase(3),lambda d:d is None,[6])
            finally:hidden.rename(backend)
            original=attempt('M15-A',paircase(3),lambda d:accepted(d,1),[0])
            attempt('M15-B',paircase(3),lambda d:accepted(d,1) and d==original,[0])
            # Generic three solids. Parent hierarchy tested separately in retained regression.
            before=spec([part('base','cube.obj'),part('moving','cube.obj',1),part('obstruction','cube.obj',8)])
            bad=attempt('CORRECTION-BEFORE',before,lambda d:refused(d) and d['pairs']['base|moving']['fcl_collision'],[1])
            fixed=copy.deepcopy(before);fixed['parts'][1]['transform']=transform(4)
            attempt('CORRECTION-AFTER',fixed,lambda d:d and d['clearance_status']=='ACCEPTED' and all(x['clearance']=='ACCEPTED' for x in d['pairs'].values()),[0])
        # Separate consumer fixture, independent of primary cubes and transformations.
        box(root/'consumer-a.obj',1,2,3);box(root/'consumer-b.obj',2,1,1)
        consumer=spec([part('base','consumer-a.obj'),part('moving','consumer-b.obj',4)],required=.4)
        attempt('CONSUMER',consumer,lambda d:accepted(d,2.5),[0])
    result={'capability_discovery':json.loads(cap.stdout),'mode':'consumer-only' if args.consumer_only else 'integrated','cases':len(cases),'passes':sum(c['status']=='PASS' for c in cases),'failed':failures,'cleanup':not root.exists()}
    write(evidence/'summary.json',result)
    print(json.dumps(result,sort_keys=True));return int(bool(failures) or not result['cleanup'])
if __name__=='__main__':sys.exit(main())
