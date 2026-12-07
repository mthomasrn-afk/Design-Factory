"""Synthetic v9/v10/measurement-v3 qualification through exact runner entry points."""
from __future__ import annotations
import argparse,copy,hashlib,json,math,resource,shutil,subprocess,sys,time
from pathlib import Path
from fractions import Fraction as F
from statistics import median
from profile_reference import answers,fixtures
TOP=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(TOP))
from design_factory.profile_wire import OPS,ROLES
from design_factory.units.profile_presentation import ROLES as PRESENT
from design_factory.units.ingress import canonical
from design_factory.profile_contract import evaluate

def hash(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def put(p,x):p.write_bytes(canonical(x));return hash(p)
def get(p):return json.loads(p.read_bytes())

def main():
 ap=argparse.ArgumentParser();ap.add_argument('root',type=Path);ap.add_argument('--freecad-python',type=Path,required=True);ap.add_argument('--freecad-lib',type=Path,required=True);ap.add_argument('--blender',type=Path,required=True);ns=ap.parse_args()
 r=ns.root.resolve();r.mkdir()
 tools=['--freecad-python',str(ns.freecad_python.resolve()),'--freecad-lib',str(ns.freecad_lib.resolve()),'--blender',str(ns.blender.resolve())]
 records=[]; successes=[]
 def do(label,cwd,inroot,outroot,argv,expected='OK',vocabulary=None):
  t=time.monotonic()
  proc=subprocess.run([sys.executable,'-B','-m',*argv],cwd=TOP,capture_output=True,timeout=115)
  (cwd/(label+'.stderr')).write_bytes(proc.stderr);(cwd/(label+'.json')).write_bytes(proc.stdout)
  try: report=json.loads(proc.stdout)
  except ValueError:report={}
  seen=report.get('code'); count=len(report.get('processes',[]))
  receipt={'id':label,'expected':expected,'actual':seen,'exit':proc.returncode,'workers':count,'elapsed_s':round(time.monotonic()-t,6),
              'input_hashes':{p.name:hash(p) for p in inroot.iterdir() if p.is_file()},
              'output_entries':len(list(outroot.iterdir()))}
  records.append(receipt);put(r/'progress.json',records)
  if expected=='OK':
   assert proc.returncode==0 and seen=='OK',(receipt,proc.stderr[-2000:]);successes.append(report)
   return report
  assert proc.returncode!=0 and (seen==expected or vocabulary and seen in vocabulary) and count==0 and not any(outroot.iterdir()),receipt
  return report
 def execute_build(base,tag,v,concept,prior=None,expected='OK',patch=None):
  base.mkdir();ip=base/'inputs';op=base/'outputs';ip.mkdir();op.mkdir()
  if isinstance(concept,bytes):(ip/'concept.json').write_bytes(concept);d=hash(ip/'concept.json')
  else:d=put(ip/'concept.json',concept)
  roles={'concept':'concept.json'};x=[]
  if v==10:
   for k in ('profile-parts','profile-mesh','profile-checks'):
    p=k+'.json';shutil.copyfile(prior/p,ip/p);roles[k]=p
   shutil.copyfile(prior/'result.json',ip/'cad.json');roles['cad-manifest']='cad.json'
   x=['--approved-cad-manifest',hash(ip/'cad.json')]
  t={'schema_version':v,'task_id':tag,'concept_sha256':d,'parameters':{'unit':'um'},'operation':OPS[v],
     'limits':{'seconds':90,'memory_mib':6144,'artifact_mib':64},'inputs':[{'role':k,'path':p,'sha256':hash(ip/p)} for k,p in roles.items()],'outputs':list(ROLES[v])}
  if patch:patch(t,ip,x)
  put(ip/'task.json',t)
  do(tag,base,ip,op,['design_factory','run','--input-root',str(ip),'--output-root',str(op),'--task','task.json','--approved-concept',d,*tools,*x],expected)
  return op/tag,ip/'concept.json'
 def units(base,tag,verb,data,prior=None,source=None,expected='OK',patch=None):
  base.mkdir();ip=base/'inputs';op=base/'outputs';ip.mkdir();op.mkdir()
  q={'schema_version':3,'request_id':tag,'target_operation':OPS[9],'target_task_schema_version':9,**data}
  x=[]
  if verb=='present':
   shutil.copyfile(source,ip/'concept.json');shutil.copyfile(prior/'result.json',ip/'cad.json')
   for role,n in PRESENT.items():shutil.copyfile(prior/n,ip/n)
   if patch:patch(ip)
   q['inputs']=[{'role':k,'path':n,'sha256':hash(ip/n)} for k,n in {'concept':'concept.json','cad-manifest':'cad.json',**PRESENT}.items()]
   x=['--approved-concept',hash(ip/'concept.json'),'--approved-cad-manifest',hash(ip/'cad.json')]
  d=put(ip/'request.json',q)
  ans=do(tag,base,ip,op,['design_factory.units',verb,'--request','request.json','--input-root',str(ip),'--output-root',str(op),'--approved-request',d,*x],expected)
  return op/tag,ans

 cases=fixtures(); reference=answers(); cad={}
 for name,c in cases.items():
  slug=name.lower()
  root,src=execute_build(r/(slug+'-cad'),slug,9,c)
  for i,row in enumerate(get(root/'result.json')['measurements']['step']):
   assert abs(F(str(row['area_mm2']))-F(reference[name][i])) <= max(F(1,1000),F(reference[name][i])/10_000_000),name
  cad[name]=(root,src)
  execute_build(r/(slug+'-scene'),slug,10,c,root)
  if name not in ('P03','P07','P09','P10'):continue
  for profile in ('metric','inch-fraction','inch-decimal','dual-fraction','dual-decimal'):
   settings=dict(mode=profile,fraction_denominator=32,inch_decimal_places=4,metric_decimal_places=3,metric_unit='mm')
   tag=f'{slug}-{profile}'
   out,result=units(r/tag,tag,'present',{'profile':settings},root,src)
   assert hash(out/'template-shop.svg')==hash(root/'template.svg') and result['measurements']['count']>0
 # Exact measurement aliases on whole concepts; separately approved rounded rerun.
 exact={'mode':'exact','max_error_um':0}
 c=copy.deepcopy(cases['P01']);c['parts'][0]['stock_width_um']='8 cm'
 d=copy.deepcopy(cases['P01']);d['parts'][0]['stock_width_um']='400/127 in'
 a,_=units(r/'normalize-metric','normalize-metric','normalize',{'concept':c,'rounding':exact})
 b,_=units(r/'normalize-inch','normalize-inch','normalize',{'concept':d,'rounding':exact})
 assert (a/'concept.json').read_bytes()==(b/'concept.json').read_bytes()==canonical(cases['P01'])
 c['parts'][0]['stock_width_um']='80.004 mm'
 units(r/'normalize-deny','normalize-deny','normalize',{'concept':c,'rounding':exact},expected='NONREPRESENTABLE_DIMENSION')
 b,report=units(r/'normalize-rounded','normalize-rounded','normalize',{'concept':c,'rounding':{'mode':'nearest-grid','max_error_um':5}})
 assert report['measurements']['rounded_count']==1
 execute_build(r/'rounded-cad','rounded',9,(b/'concept.json').read_bytes())
 bad=copy.deepcopy(cases['P08']);bad['parts'][0]['min_feature_um']='1.006 mm'
 units(r/'rounding-coupled-denial','rounding-coupled','normalize',{'concept':bad,'rounding':{'mode':'nearest-grid','max_error_um':5}},expected='NORMALIZED_CONCEPT_INVALID')

 # Actual editable sketch mutations then a separate FCStd/STEP readback.
 for name,label in [('P03','arc-via'),('P01','vertex'),('P07','hole-radius')]:
  out=r/('scratch-'+label);out.mkdir();q=copy.deepcopy(cases[name]);p=q['parts'][0]
  if label=='arc-via':p['outer'][4]['via_um']=[50000,73000]
  elif label=='vertex':p['outer'][1]['end_um']=p['outer'][2]['start_um']=[95000,75000]
  else:
   from profile_reference import circle
   p['holes'][0]=circle(30,40,11,True)
  src=out/'changed.json';put(src,q);fresh=out/'edited';fresh.mkdir();sealed,original=cad[name]
  args=[str(ns.freecad_python.resolve()),'-B'];lib=str(ns.freecad_lib.resolve())
  for script,arr in [('profile_scratch.py',[sealed,original,src,fresh,out/'edit.json']),('profile_verify.py',[fresh,src,out/'independent.json'])]:
   z=subprocess.run([*args,str(TOP/'design_factory'/script),lib,*map(str,arr)],capture_output=True,timeout=90,cwd=out,
      env={**__import__('os').environ,'HOME':str(out),'XDG_CACHE_HOME':str(out/'cache'),'XDG_CONFIG_HOME':str(out/'config'),'XDG_DATA_HOME':str(out/'data')})
   (out/(script+'.log')).write_bytes(z.stdout+z.stderr);assert z.returncode==0,(label,z.stderr[-1600:])
  assert get(out/'edit.json')['source_immutable'];assert get(out/'independent.json')['native']!=get(out/'edit.json')['before']

 # Direct actual v9 task boundary and v10/present recomputed-hash denials.
 def change(f,call):
  q=get(f);call(q);put(f,q)
 def v9case(tag,concept,expected,patch=None):return execute_build(r/tag,tag,9,concept,expected=expected,patch=patch)
 c=cases['P01'];dup=canonical(c).replace(b'"label":',b'"label": "first", "label":',1)
 v9case('duplicate-concept',dup,'DUPLICATE_FIELD')
 v9case('unknown-role',c,'INVALID_OUTPUT_ROLES',lambda t,ip,x:t['outputs'].__setitem__(0,'surprise'))
 v9case('relative-traversal',c,'INVALID_SCHEMA',lambda t,ip,x:t['inputs'][0].update(path='../concept.json'))
 v9case('mismatched-input-hash',c,'INPUT_HASH_MISMATCH',lambda t,ip,x:t['inputs'][0].update(sha256='0'*64))
 v9case('symlink-concept',c,'PATH_NOT_CANONICAL',lambda t,ip,x:((ip/'concept.json').unlink(),(ip/'concept.json').symlink_to(cad['P01'][1])))
 forged=copy.deepcopy(cases['P01']);forged['parts'][0]['outer'][0]['end_um']=[10000,0]
 v9case('direct-open-loop',forged,'PROFILE_OPEN_LOOP')
 def geom_fail(name,base,fn,expected):
  q=copy.deepcopy(cases[base]);fn(q,q['parts'][0]);v9case(name,q,expected)
 geom_fail('direct-left-winding','P01',lambda q,p:p.update(outer=__import__('profile_reference').polygon([(0,0),(0,80),(100,80),(100,0)])),'PROFILE_LOOP_WINDING')
 geom_fail('direct-extrema','P04',lambda q,p:p.update(stock_width_um=89000),'PROFILE_ARC_EXTREMA')
 geom_fail('direct-inexact-web','P08',lambda q,p:p.update(min_feature_um=1010),'PROFILE_MIN_FEATURE')
 geom_fail('direct-stock-overlap','P09',lambda q,p:q['parts'][1].update(position_um=[99990,0,0]),'PROFILE_BLANK_OVERLAP')
 geom_fail('direct-invalid-blade','P09',lambda q,p:p['blade_screen'].update(provenance=''), 'PROFILE_INVALID_BLADE_DATA')
 def coherent(t,ip,x,who,path,modified):
  f=ip/path;change(f,modified); dig=hash(f);res=get(ip/'cad.json')
  next(o for o in res['artifacts'] if o['role']==who).update(sha256=dig,size=f.stat().st_size)
  put(ip/'cad.json',res);x[-1]=hash(ip/'cad.json')
  for entry in t['inputs']:
   if entry['role']==who:entry['sha256']=dig
   if entry['role']=='cad-manifest':entry['sha256']=x[-1]
 execute_build(r/'direct-forged-screen','forged-screen',10,cases['P09'],cad['P09'][0],expected='PROFILE_EXCHANGE_MISMATCH',
      patch=lambda t,p,x:coherent(t,p,x,'profile-checks','profile-checks.json',lambda m:m['parts'][1]['blade_screen'].update(status='GEOMETRIC_SCREEN_PASS')))
 execute_build(r/'direct-forged-mesh','forged-mesh',10,cases['P07'],cad['P07'][0],expected='PROFILE_MESH_LAYER',
      patch=lambda t,p,x:coherent(t,p,x,'profile-mesh','profile-mesh.json',lambda m:m['parts'][0]['vertices_um'][0].__setitem__(2,10)))
 def edit_svg(ip):
  f=ip/'template.svg';f.write_bytes(f.read_bytes().replace(b'data-reference-length-mm="100"',b'data-reference-length-mm="90"',1))
  d=get(ip/'cad.json');next(o for o in d['artifacts'] if o['role']=='template').update(sha256=hash(f),size=f.stat().st_size);put(ip/'cad.json',d)
 settings=dict(mode='metric',fraction_denominator=32,inch_decimal_places=4,metric_decimal_places=3,metric_unit='mm')
 units(r/'direct-forged-scale','forged-scale','present',{'profile':settings},*cad['P03'],expected='MEASUREMENT_SOURCE_MISMATCH',patch=edit_svg)
 z=subprocess.run([sys.executable,'-B',str(TOP/'ci/profile_direct_adverse.py'),str(r),str(ns.freecad_python.resolve()),
     str(ns.freecad_lib.resolve()),str(ns.blender.resolve())],capture_output=True,cwd=TOP,timeout=240)
 (r/'native-direct.log').write_bytes(z.stdout+z.stderr)
 assert z.returncode==0,z.stderr[-2400:]
 resource_rows={}
 for x in successes:
  for proc in x.get('processes',[]):resource_rows.setdefault(x.get('operation'),[]).append(proc)
 timing={k:{'processes':len(v),'seconds_median':median(p['seconds'] for p in v),'seconds_max':max(p['seconds'] for p in v),
            'peak_rss_kib_median':median(p['peak_rss_kib'] for p in v),'peak_rss_kib_max':max(p['peak_rss_kib'] for p in v)} for k,v in resource_rows.items()}
 output={'status':'PASS_PROFILE_NATIVE_MATRIX','positive_families':list(cases),'presentation_checks':20,'native_scratch_edits':3,
         'native_processes':timing,'checks_observed':len(records),'records':records,'scope':'exact hosted worker routes only; no physical fabrication, machine access or printed-scale certification'}
 put(r/'summary.json',output);print(json.dumps({k:v for k,v in output.items() if k!='records'}))
if __name__=='__main__':main()
