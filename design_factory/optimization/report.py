"""Canonical exchange and passive presentation derived from replayed geometry."""
import csv
from dataclasses import asdict
from fractions import Fraction
import hashlib
from io import StringIO
import json
from math import prod
from xml.etree import ElementTree as ET
from ..units import numbers, verification
from ..units.ledger import pointer
from .model import GRID, LEDGER, OUTPUT
from .verify import check

NS='http://www.w3.org/2000/svg'
ROLES={role:(name,media,unit) for role,name,media,unit in (
    ('stock-plan','stock-plan.json','application/json','1/16 um'),
    ('cut-schedule','cut-schedule.csv','text/csv','1/16 um'),
    ('stock-usage','stock-usage.csv','text/csv','1/16 um'),
    ('remnants','remnants.csv','text/csv','1/16 um'),
    ('material-summary','material-summary.csv','text/csv','1/16 um'),
    ('shortages','shortages.csv','text/csv',None),
    ('stock-layout','stock-layout.svg','image/svg+xml','1/16 um'),
    ('display-ledger','display-ledger.json','application/json',None),
    ('presentation-receipt','presentation-receipt.json','application/json',None),
    ('artifact-manifest','artifact-manifest.json','application/json',None))}

def canonical(doc):
    return (json.dumps(doc,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()

def identity(data):
    return {'size':len(data),'sha256':hashlib.sha256(data).hexdigest()}

def aggregate(observed):
    materials={}
    for row in observed:
        key=row['material']; vol=row['volume']
        a=materials.setdefault(key,{k:0 for k in (*vol,'stock_pieces','acquired_pieces','acquired_volume','cuts')})
        for k,v in vol.items():
            a[k]+=v
        a['stock_pieces']+=1;a['acquired_pieces']+=row['acquisition']
        a['acquired_volume']+=vol['gross'] if row['acquisition'] else 0
        a['cuts']+=len(row['cuts'])
    for row in materials.values():
        row['raw_gross']=numbers.ratio(Fraction(row['raw'],row['gross']))
        row['allocated_gross']=numbers.ratio(Fraction(row['allocated'],row['gross']))
        row['raw_net']=numbers.ratio(Fraction(row['raw'],row['usable']))
    return materials

def plan_document(solved, observed, d, s, excluded, binding):
    used={r['stock'] for r in observed}
    has_plan=solved['status'] in ('FEASIBLE','OPTIMAL_PROVEN')
    return {'schema_version':1,'algorithm':'bounded-guillotine-v1','binding':binding,
        'canonical_length_grid':{'unit':'um','numerator':'1','denominator':'16'},
        'coverage':'SCOPED_PLAN' if excluded and has_plan else 'COMPLETE_PLAN' if has_plan else 'NO_PLAN',
        'idealized_zero_kerf':any(x.kerf==0 for x in s if x.id in used), 'result':solved,
        'demands':[asdict(x) for x in d], 'stock':[asdict(x) for x in s], 'excluded':excluded,
        'accounting':observed,'materials':aggregate(observed),'unallocated':[x.id for x in s if x.id not in used],
        'limitations':['nominal subdivisions only','not machine instructions or a print template',
                       'no pricing, purchasing, downstream machining loss, or fabrication claims']}

def _physical(plan):
    # Every pointer below addresses an exact quantity in stock-plan.json.
    def row(path, vals, q='length'):
        for i,v in enumerate(vals):
            yield pointer('/'+'/'.join(map(str,path)),i),q,Fraction(v,GRID**numbers.POWERS[q])
    for i,d in enumerate(plan['demands']):
        for k in ('raw','allowance'):
            yield from row(['demands',i,k],d[k])
    for i,s in enumerate(plan['stock']):
        for k in ('size','trim','reuse'):
            yield from row(['stock',i,k],s[k])
        yield f'/stock/{i}/kerf','length',Fraction(s['kerf'],GRID)
    for i,e in enumerate(plan['excluded']):
        for k in ('length_ticks','diameter_ticks'):
            yield f'/excluded/{i}/{k}','length',Fraction(e[k],GRID)
    for i,r in enumerate(plan['accounting']):
        for k in ('area','volume'):
            for key,v in sorted(r[k].items()):
                yield f'/accounting/{i}/{k}/{key}',k,Fraction(v,GRID**numbers.POWERS[k])
        for j, b in enumerate(r['trim']):
            yield from row(['accounting',i,'trim',j],b)
        for j,c in enumerate(r['cuts']):
            for k in ('parent','low','high','strip'):
                if c[k] is not None:
                    yield from row(['accounting',i,'cuts',j,k],c[k])
            for k in ('at','kerf'):
                yield f'/accounting/{i}/cuts/{j}/{k}','length',Fraction(c[k],GRID)
        for kind in ('blanks','remnants'):
            for j,b in enumerate(r[kind]):
                yield from row(['accounting',i,kind,j,'box'],b['box'])
    for m,r in sorted(plan['materials'].items()):
        for k,v in sorted(r.items()):
            if k not in ('stock_pieces','acquired_pieces','cuts','raw_gross','allocated_gross','raw_net'):
                yield f'/materials/{m}/{k}','volume',Fraction(v,GRID**3)

def ledger(plan, settings):
    records=[]
    for p,k,v in sorted(_physical(plan)):
        records.append({'source_pointer':p,'quantity':k,'source_unit':verification.UNITS[k],
                        'canonical':numbers.ratio(v),'displays':numbers.display(v,k,settings)})
    check(len(records)<=LEDGER,'OPTIMIZATION_LEDGER_CAP')
    return {'schema_version':1,'profile':settings,'records':records,'count':len(records)}

def _csv(head, rows):
    def safe(x):
        s=str(x)
        return "'"+s if s.lstrip().startswith(('=','+','-','@')) or s[:1] in ('\t','\r','\n') else s
    stream=StringIO(newline='')
    writer=csv.writer(stream,lineterminator='\n')
    writer.writerow(head)
    writer.writerows([safe(x) for x in r] for r in rows)
    return stream.getvalue().encode()

VOLS=('gross','usable','raw','allocated','allowance','trim','kerf','reusable','scrap','waste')
CUT=('stock','parent_piece','axis','position_ticks','kerf_ticks','low_child','high_child','low_blank','high_blank',
     'position_display','kerf_display')
STOCK=('stock','mode','material','state','grain','length_ticks','width_ticks','thickness_ticks',
       'length_display','width_display','thickness_display')
REM=('stock','piece','class','material','grain','x_ticks','y_ticks','length_ticks','width_ticks','thickness_ticks',
     'length_display','width_display')
MAT=('material','stock_pieces','acquired_pieces','cuts',*(k+'_ticks3' for k in VOLS),'acquired_volume_ticks3',
     'gross_display','waste_display')
SHORT=('demand','disposition')

def tables(plan,labels):
    def display(path):
        return labels[path]
    cuts=[];remnants=[];used=set()
    for i,r in enumerate(plan['accounting']):
        stock=r['stock'];used.add(stock)
        d={x['node']:x['demand'] for x in r['blanks']}
        for j,c in enumerate(r['cuts']):
            p=c['node'];base=f'/accounting/{i}/cuts/{j}/'
            cuts.append((stock,p,c['axis'],c['at'],c['kerf'],p+'0',p+'1' if c['high'] else '',
                         d.get(p+'0',''),d.get(p+'1',''),display(base+'at'),display(base+'kerf')))
        for j,b in enumerate(r['remnants']):
            base=f'/accounting/{i}/remnants/{j}/box/'
            remnants.append((stock,b['node'],b['class'],r['material'],r['grain'],*b['box'],r['size'][2],
                              display(base+'2'),display(base+'3')))
    stocks=[(r['id'],r['mode'],r['material'],('proposed-acquisition' if r['acquisition'] else 'existing-used')
             if r['id'] in used else ('candidate-unused' if r['acquisition'] else 'existing-unused'),
             r['grain'],*r['size'],*(display(f'/stock/{i}/size/{j}') for j in range(3)))
             for i,r in enumerate(plan['stock'])]
    material=[(k,r['stock_pieces'],r['acquired_pieces'],r['cuts'],*(r[n] for n in VOLS),r['acquired_volume'],
               display(f'/materials/{k}/gross'),display(f'/materials/{k}/waste'))
              for k,r in sorted(plan['materials'].items())]
    out={'cut-schedule':(CUT,cuts),'stock-usage':(STOCK,stocks),'remnants':(REM,remnants),'material-summary':(MAT,material)}
    status=plan['result']['status']
    if status in ('NO_PLAN_FOUND','PROVEN_INFEASIBLE'):
        out['shortages']=(SHORT,[(k,'no-compatible-stock') for k in plan['result']['shortages']]
                         if status=='PROVEN_INFEASIBLE' else [('', 'allocation-not-found')])
        for role in ('cut-schedule','remnants','material-summary'):
            del out[role]
    return out

def layout(plan,labels):
    used=plan['accounting']
    pad=32*GRID*1000
    wide=max((x['size'][0] for x in used),default=pad*3)
    high=sum(row['size'][1]+pad*2 for row in used)+pad
    svg=ET.Element('svg',{'xmlns':NS,'viewBox':f'0 0 {wide+pad*2} {high}'})
    ET.SubElement(svg,'title').text='Nominal stock layout; not machine instructions or a print template'
    pos=pad
    si={r['id']:i for i,r in enumerate(plan['stock'])}
    demand_ids={x['id']:x['source']['row_id']+' #'+str(x['source']['occurrence'])
                for x in plan['demands'] if 'row_id' in x['source']}
    for r in used:
        g=ET.SubElement(svg,'g',{'data-stock':r['stock'],'transform':f'translate({pad} {pos})'})
        def rect(kind, ref, b, color):
            ET.SubElement(g,'rect',dict(zip(('x','y','width','height'),map(str,b)),fill=color,
                                           **{'data-kind':kind,'data-ref':ref}))
        l,w,_=r['size'];rect('stock',r['stock'],(0,0,l,w),'#dddddd')
        for j,b in enumerate(r['trim']):
            rect('trim',str(j),b,'#edc98a')
        for c in r['cuts']:
            if c['kerf']:
                rect('kerf',c['node'],c['strip'],'#101010')
        for b in r['blanks']:
            rect('blank',b['demand'],b['box'],'#a5c2d0')
            x,y,wl,wh=b['box']
            ET.SubElement(g,'text',{'data-kind':'blank-label','data-ref':b['demand'],'x':str(x),'y':str(y+wh//2),
                           'font-size':str(max(1,min(pad//4,wh//8,wl//50)))}).text=demand_ids.get(b['demand'],b['demand'])
        for b in r['remnants']:
            rect(b['class'],b['node'],b['box'],'#c6e6b4' if b['class']=='reusable' else '#e6b8a2')
        font=max(1,min(pad//4,w//5,l//30))
        i=si[r['stock']];detail=' × '.join(labels[f'/stock/{i}/size/{j}'] for j in range(3))
        ET.SubElement(g,'text',{'data-kind':'stock-label','x':'0','y':str(-font),
                               'font-size':str(font)}).text=f"{r['stock']} | {detail} | grain {r['grain']}"
        grain=r['grain']
        if grain!='neutral':
            z=min(l,w,pad)//4
            ET.SubElement(g,'path',{'data-kind':'grain','stroke':'#111111','stroke-width':str(max(1,z//20)),
                           'fill':'none','d':_arrow(grain,z)})
        pos+=w+pad*2
    return ET.tostring(svg,encoding='utf-8',xml_declaration=True)

def _arrow(grain,z):
    a=max(1,z//5)
    return (f'M 0 0 L {z} 0 M {z-a} {a} L {z} 0' if grain=='length'
            else f'M 0 0 L 0 {z} M {a} {z-a} L 0 {z}')

def _verified_ledger(raw,plan,settings):
    d=json.loads(raw);expected={p:(kind,v) for p,kind,v in _physical(plan)}
    check(len(expected)==d['count']==len(d['records'])<=LEDGER and d['profile']==settings,'OPTIMIZATION_DISPLAY')
    labels={}
    for r in d['records']:
        p=r['source_pointer']
        check(p in expected and p not in labels,'OPTIMIZATION_DISPLAY')
        k,v=expected[p]
        check(r['quantity']==k and verification.fraction(r['canonical'])==v,'OPTIMIZATION_DISPLAY')
        # Re-resolve the serialized plan, independently of ledger enumeration.
        obj=plan
        for k0 in p.split('/')[1:]:
            key=k0.replace('~1','/').replace('~0','~')
            obj=obj[int(key)] if isinstance(obj,list) else obj[key]
        check(type(obj) is int and Fraction(obj,GRID**numbers.POWERS[k])==v,'OPTIMIZATION_DISPLAY')
        verification.display_proof(r,settings)
        labels[p]=' / '.join(x['text'] for x in r['displays'])
    return labels

def _verify_layout(data,plan,labels):
    raw=data.decode()
    check('<!' not in raw and not any(s in raw for s in ('href=', 'url(', 'script>', 'onload=')),'OPTIMIZATION_REPORT')
    root=ET.fromstring(raw)
    def tag(x):return '{'+NS+'}'+x
    check(root.tag==tag('svg') and set(root.attrib)=={'viewBox'} and len(root) and root[0].tag==tag('title') and not root[0].attrib and not len(root[0])
          and root[0].text=='Nominal stock layout; not machine instructions or a print template','OPTIMIZATION_REPORT')
    pad=32*GRID*1000;pos=pad
    width=max((x['size'][0] for x in plan['accounting']),default=pad*3)
    check(root.get('viewBox')==f"0 0 {width+pad*2} {sum(r['size'][1]+2*pad for r in plan['accounting'])+pad}",'OPTIMIZATION_REPORT')
    stock_index={r['id']:i for i,r in enumerate(plan['stock'])}
    demand_labels={x['id']:f"{x['source']['row_id']} #{x['source']['occurrence']}"
                   for x in plan['demands'] if 'row_id' in x['source']}
    palette={'stock':'#dddddd','trim':'#edc98a','kerf':'#101010','blank':'#a5c2d0',
             'reusable':'#c6e6b4','scrap':'#e6b8a2'}
    for group,r in zip(list(root)[1:],plan['accounting'],strict=True):
        key=r['stock'];l,w,_=r['size']
        check(group.tag==tag('g') and group.attrib=={'data-stock':key,'transform':f'translate({pad} {pos})'},'OPTIMIZATION_REPORT')
        pos+=w+2*pad
        expected={('stock',key):(0,0,l,w)}
        expected.update({('trim',str(i)):tuple(b) for i,b in enumerate(r['trim'])})
        expected.update({('kerf',x['node']):tuple(x['strip']) for x in r['cuts'] if x['kerf']})
        expected.update({('blank',x['demand']):tuple(x['box']) for x in r['blanks']})
        expected.update({(x['class'],x['node']):tuple(x['box']) for x in r['remnants']})
        dims=' × '.join(labels[f"/stock/{stock_index[key]}/size/{j}"] for j in range(3))
        stock_font=max(1,min(pad//4,w//5,l//30))
        words={('stock-label',None):(f"{key} | {dims} | grain {r['grain']}",
               {'data-kind':'stock-label','x':'0','y':str(-stock_font),'font-size':str(stock_font)})}
        for blank in r['blanks']:
            x,y,bl,bw=blank['box'];ref=blank['demand']
            words[('blank-label',ref)]=(demand_labels.get(ref,ref),
                {'data-kind':'blank-label','data-ref':ref,'x':str(x),'y':str(y+bw//2),
                 'font-size':str(max(1,min(pad//4,bw//8,bl//50)))})
        grain=r['grain'];mark=0
        for el in group:
            kind=(el.get('data-kind'),el.get('data-ref'))
            if el.tag==tag('rect'):
                check(set(el.attrib)=={'data-kind','data-ref','x','y','width','height','fill'} and el.get('fill')==palette.get(kind[0]) and
                      tuple(int(el.get(k)) for k in ('x','y','width','height'))==expected.pop(kind,None),'OPTIMIZATION_REPORT')
            elif el.tag==tag('text'):
                check((el.text,el.attrib)==words.pop(kind,None),'OPTIMIZATION_REPORT')
            else:
                check(el.tag==tag('path') and set(el.attrib)=={'data-kind','stroke','stroke-width','fill','d'} and
                      kind==('grain',None) and grain!='neutral' and el.get('fill')=='none' and el.get('stroke')=='#111111' and
                      el.get('stroke-width')==str(max(1,min(l,w,pad)//80)) and el.get('d')==_arrow(grain,min(l,w,pad)//4),
                      'OPTIMIZATION_REPORT')
                mark+=1
            check(not len(el),'OPTIMIZATION_REPORT')
        check(not expected and not words and mark==int(grain!='neutral'),'OPTIMIZATION_REPORT')

def verify_docs(docs, settings):
    plan=json.loads(docs['stock-plan'])
    labels=_verified_ledger(docs['display-ledger'],plan,settings)
    expected=tables(plan,labels)
    graphic={'stock-layout'} if plan['coverage']!='NO_PLAN' else set()
    check(set(docs)==set(expected)|{'stock-plan','display-ledger','presentation-receipt','artifact-manifest'}|graphic,
          'OPTIMIZATION_REPORT')
    for key,(head,want) in expected.items():
        actual=list(csv.reader(StringIO(docs[key].decode(),newline=''),strict=True))
        check(actual==[list(head),*(list(map(str,x)) for x in want)],'OPTIMIZATION_REPORT')
    if graphic:
        _verify_layout(docs['stock-layout'],plan,labels)
    check(json.loads(docs['presentation-receipt'])=={'schema_version':1,'plan':identity(docs['stock-plan']),
          'ledger':identity(docs['display-ledger']),'profile':settings},'OPTIMIZATION_REPORT')
    check(json.loads(docs['artifact-manifest'])==make_manifest(docs),'OPTIMIZATION_MANIFEST')

def make_manifest(docs):
    return {'schema_version':1,'files':[{'role':k,'path':ROLES[k][0],'media_type':ROLES[k][1],'unit':ROLES[k][2],**identity(x)}
            for k,x in sorted(docs.items()) if k!='artifact-manifest']}

def render(plan,settings):
    data=ledger(plan,settings)
    labels={r['source_pointer']:' / '.join(v['text'] for v in r['displays']) for r in data['records']}
    docs={'stock-plan':canonical(plan),'display-ledger':canonical(data)}
    if plan['coverage']!='NO_PLAN':
        docs['stock-layout']=layout(plan,labels)
    for kind,(head,rows) in tables(plan,labels).items():
        docs[kind]=_csv(head,rows)
    docs['presentation-receipt']=canonical({'schema_version':1,'plan':identity(docs['stock-plan']),
                                           'ledger':identity(docs['display-ledger']),'profile':settings})
    docs['artifact-manifest']=canonical(make_manifest(docs))
    check(sum(map(len,docs.values()))<=OUTPUT,'OPTIMIZATION_OUTPUT_CAP')
    return docs
