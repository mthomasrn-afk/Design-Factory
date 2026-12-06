"""Render exact operation-specific v2 alternatives; run after ci/schema_stock.py."""
import copy,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]/'schemas'
def update(name,mutate):
    path=ROOT/name
    old=json.loads(path.read_text())
    prior=old.get('oneOf',[{k:v for k,v in old.items() if k!='$schema'}])[0]
    new=copy.deepcopy(prior)
    p=new['properties']; p['operation']={'const':'blender.render-stock-assembly'}
    mutate(new,p)
    path.write_text(json.dumps({'$schema':old['$schema'],'oneOf':[prior,new]},indent=2)+'\n')
output={
 "assembled-scene":("assembled.blend","application/x-blender","m"),
 "assembled-render":("assembled.png","image/png",None),
 "exploded-scene":("exploded.blend","application/x-blender","m"),
 "exploded-render":("exploded.png","image/png",None),
 "scene-settings":("scene.json","application/json","m")}
roles=['concept','cad-manifest','parts-mesh','parts']
def task(d,p):
    p['inputs'].update(minItems=4,maxItems=4,allOf=[
        {'contains':{'required':['role'],'properties':{'role':{'const':k}}},'minContains':1,'maxContains':1} for k in roles])
    p['inputs']['items']['properties']['role']={'enum':roles}
    p['outputs'].update(minItems=5,maxItems=5,items={'enum':list(output)})
def result(d,p):
    artifact=p['artifacts']
    row=artifact.pop('items')
    artifact.update(maxItems=5,items={'oneOf':[]})
    for role,(name,media,unit) in output.items():
        o=copy.deepcopy(row)
        o['properties'].update(role={'const':role},path={'const':name},media_type={'const':media},unit={'const':unit})
        artifact['items']['oneOf'].append(o)
    p['inputs']['maxItems']=4
    d['allOf']=[{'if':{'properties':{'status':{'const':'success'}}},
                 'then':{'properties':{'artifacts':{'minItems':5,'allOf':[
                     {'contains':{'required':['role'],'properties':{'role':{'const':k}}},'minContains':1,'maxContains':1}
                     for k in output]}}}}]
update('task-v2.schema.json',task)
update('result-v2.schema.json',result)
