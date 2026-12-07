"""V3 typed shop documents bound to exact v9 source; no native workers."""
import csv as csvmod
from fractions import Fraction as F
from io import StringIO
import json
from xml.etree import ElementTree as ET
from ..contracts import JobError,bounded,json_load
from ..profile_contract import evaluate
from ..profile_documents import csv,exchange,q,NS
from ..profile_mesh import certify
from ..profile_wire import CAPS as BOUNDS,V9_ROLES,approved_manifest
from .angled_values import UNITS,format_values,proof,read_ratio
from .ingress import canonical,pointer
from .numbers import ratio,views
ROLES={n:V9_ROLES[n][0] for n in ('profile-parts','profile-checks','profile-mesh','bom','cutlist','machining','drawing','template')}
CAPS={k:BOUNDS[k] for k in ('concept','cad-manifest',*ROLES)}
def demand(flag,code='MEASUREMENT_SOURCE_MISMATCH'):
    if not flag:raise JobError('invalid_input',code)
def tag(name):return '{'+NS+'}'+name
def _parse(x):
    return list(csvmod.reader(StringIO(x.decode('utf8'),newline=''),strict=True))
def svg_template(raw,concept,plan,approved):
    demand(b'<!' not in raw and b'href' not in raw and b'<script' not in raw)
    r=ET.fromstring(raw)
    demand(r.tag==tag('svg') and r.get('data-role')=='template' and r.get('data-concept-sha256')==approved)
    w,h=(F(r.attrib[k][:-2])*1000 for k in ('width','height'))
    demand(all(r.attrib[k].endswith('mm') for k in ('width','height')))
    view=list(map(F,r.attrib['viewBox'].split()))
    demand(view==[0,0,w/1000,h/1000] and 0<w<=10_000_000 and 0<h<=10_000_000,'PROFILE_TEMPLATE_SCALE')
    docs={}
    for child in r.iter():
        demand(child.tag in {tag(n) for n in ('svg','title','desc','g','rect','text','path','circle','line')})
        a=child.get('id')
        if a is not None:
            demand(a not in docs,'PROFILE_TEMPLATE_DUPLICATE_ID');docs[a]=child
    stocks=[]
    for p,model in zip(concept['parts'],plan['parts'],strict=True):
        pid=p['part_id'];box=docs[pid+'-stock'];group=docs[pid]
        x,y,dx,dy=(F(box.attrib[k])*1000 for k in ('x','y','width','height'))
        demand(dx==p['stock_length_um'] and dy==p['stock_width_um'] and 0<=x<x+dx<=w and 0<=y<y+dy<=h)
        stocks.append((x,y,x+dx,y+dy))
        demand(docs[pid+'-grain'].get('data-grain')==p['grain_axis'])
        origin=docs[pid+'-origin'];demand(F(origin.attrib['cx'])*1000==x and F(origin.attrib['cy'])*1000==y+dy)
        demand(tuple(F(v)*1000 for v in group.attrib['data-origin-mm'].split())==(x,y+dy))
        for l,loop in enumerate(model['loops']):
            el=docs[f'{pid}-loop-{l}'];stream=iter(el.attrib['d'].split())
            def point(expected):
                a,b=(F(next(stream))*1000,F(next(stream))*1000)
                demand(abs(a-(x+expected[0]))<=1 and abs(b-(y+dy-expected[1]))<=1,'PROFILE_SVG_POINT')
            demand(next(stream)=='M');point(loop[0].start)
            for e in loop:
                t=next(stream)
                if e.center is None:demand(t=='L','PROFILE_SVG_CURVE_KIND')
                else:
                    demand(t=='A','PROFILE_SVG_CURVE_KIND')
                    a,b=F(next(stream))*1000,F(next(stream))*1000
                    demand(a==b and max(0,a-1)**2<=e.radius2<=(a+1)**2,'PROFILE_SVG_RADIUS')
                    demand([next(stream) for _ in range(3)]==['0','0',str(int(e.turn<0))],'PROFILE_SVG_SWEEP')
                point(e.end)
            demand(next(stream)=='Z' and next(stream,None) is None,'PROFILE_TEMPLATE_PATH_TAIL')
    for i,(x,y,rp,b) in enumerate(stocks):
        demand(all(not (max(x,u)<min(rp,e) and max(y,v)<min(b,f)) for u,v,e,f in stocks[i+1:]),'PROFILE_TEMPLATE_OVERLAP')
    expected={'horizontal':(100000,0),'vertical':(0,100000)}
    result={}
    for axis,pair in expected.items():
        row=docs['reference-'+axis];x0,y0,x1,y1=tuple(F(row.attrib[k])*1000 for k in ('x1','y1','x2','y2'))
        demand((x1-x0,y1-y0)==pair and row.attrib['data-reference-length-mm']=='100','PROFILE_TEMPLATE_CALIBRATION')
        demand(0<=x0<=x1<=w and 0<=y0<=y1<=h and all(y0>b for x,y,rp,b in stocks),'PROFILE_TEMPLATE_CALIBRATION_CLEARANCE')
        result[axis]=sum(pair)
    expected_ids={'reference-horizontal','reference-vertical'}
    for p in concept['parts']:
        pid=p['part_id'];expected_ids|={pid,pid+'-stock',pid+'-grain',pid+'-origin'}|{pid+'-loop-'+str(i) for i in range(1+len(p['holes']))}
    demand(set(docs)==expected_ids,'PROFILE_TEMPLATE_ID_INVENTORY')
    return result

def quantity_for(k):
    return next((q for e,q in (('_um2','area'),('_um3','volume'),('_deg','angle'),('_um','length')) if k.endswith(e)),None)
def quantity_value(x):
    if isinstance(x,dict):return x
    return ratio(F(x))
def inventory(concept,checks,cal,source_tables):
    # (receipt path, canonical source pointer, quantity, canonical amount).
    for i,p in enumerate(concept['parts']):
        base=('concept','parts',i)
        lengths=[('stock_length_um',),('stock_width_um',),('stock_thickness_um',),('min_feature_um',),
          *(('position_um',j) for j in range(3))]
        if p['blade_screen'] is not None:lengths+= [('blade_screen','kerf_um'),('blade_screen','min_turn_radius_um')]
        for names in lengths:
            v=p
            for k in names:v=v[k]
            yield base+names,'length',ratio(F(v))
    for i,row in enumerate(checks['parts']):
        base=('profile-checks','parts',i)
        for k in ('area_um2','volume_um3','perimeter_um','min_separation_um'):
            if row[k] is not None:yield base+(k,),quantity_for(k),row[k]
        for key,values in [('centroid_um',row['centroid_um']),('bounds_um',row['bounds_um'])]:
            for j,x in enumerate(values):
                if isinstance(x,list):
                    for n,v in enumerate(x):yield base+(key,j,n),'length',v
                else:yield base+(key,j),'length',x
    for role,(heads,rows) in source_tables.items():
        for i,r in enumerate(rows):
            for k,x in zip(heads,r,strict=True):
                qty=quantity_for(k)
                if qty and x:yield (role,i,k),qty,quantity_value(json.loads(x))
    for axis,m in sorted(cal.items()):
        yield ('template','reference-'+axis),'length',ratio(F(m))

def validate_source(staged,ids,approved,d_manifest):
    """Reuse the exact presentation source proof without generating displays."""
    concept=json_load(staged['concept'],65536); plan=evaluate(concept)
    expected=exchange(concept,plan,approved)
    for k,data in expected.items():
        demand(bounded(staged[k],CAPS[k])==data)
    mesh=json_load(staged['profile-mesh'],4<<20)
    try:cert=certify(mesh,concept,plan,approved)
    except ValueError:raise JobError('invalid_input','MEASUREMENT_SOURCE_MISMATCH') from None
    approved_manifest(staged,ids,approved,d_manifest,concept,plan,cert)
    cal=svg_template(expected['template'],concept,plan,approved)
    source_tables={}
    for role in ('bom','cutlist','machining'):
        heads,*rows=_parse(expected[role]);source_tables[role]=heads,rows
    checks=json.loads(expected['profile-checks'])
    return concept,plan,checks,cal,source_tables,expected

def present(staged,ids,settings,approved,d_manifest):
    concept,plan,checks,cal,source_tables,expected=validate_source(staged,ids,approved,d_manifest)
    expected_records={pointer(a):(qty,val) for a,qty,val in inventory(concept,checks,cal,source_tables)}
    demand(len(expected_records)<=8192,'PROFILE_LEDGER_CAP')
    records={}; worst=dict.fromkeys(UNITS,F(0))
    for path,(qty,value) in sorted(expected_records.items()):
        shown=format_values(value,qty,settings)
        records[path]={'path':path,'quantity':qty,'source_unit':UNITS[qty],'source_pointer':path,'canonical':value,'displays':shown}
        worst[qty]=max(worst[qty],*(read_ratio(d['max_absolute_error']) for d in shown))
    data={'schema_version':3,'profile':settings,'records':list(records.values()),'count':len(records),
          'max_display_error':{k:ratio(v) for k,v in worst.items()}}
    docs={}
    units=['primary_display','secondary_display']
    for role,(head,rows) in source_tables.items():
        columns=[];out=[]
        def suffixes(qty):
            return ['_deg_display'] if qty=='angle' else [x['suffix'] for x in views(settings,qty)]
        for k in head:
            qty=quantity_for(k)
            columns.extend([k+s for s in suffixes(qty)] if qty else [k])
        for i,r in enumerate(rows):
            entries=[]
            for k,x in zip(head,r,strict=True):
                qty=quantity_for(k); rr=records.get(pointer((role,i,k)))
                if not qty:entries.append(x)
                elif rr:entries.extend(d['text'] for d in rr['displays'])
                else:entries.extend(['']*len(suffixes(qty)))
            out.append(entries)
        docs[role+'-shop.csv']=csv([columns,*out])
    header=['source_pointer','quantity','canonical_unit',*units]
    values=[]
    for src,rr in records.items():
        labels=[d['text'] for d in rr['displays']];values.append([src,rr['quantity'],rr['source_unit'],*labels,*(['']*(2-len(labels)))])
    docs['drawing-dimensions.csv']=csv([header,*values])
    docs['profile-checks-shop.csv']=csv([header,*[v for v in values if v[0].startswith('/profile-checks/')],
         *[(f'/profile-checks/parts/{i}/blade_screen',r['blade_screen']['status'],'',r['blade_screen']['closed_opening'],'')
           for i,r in enumerate(checks['parts'])]])
    legend=ET.Element('svg',{'xmlns':NS,'viewBox':'0 0 800 '+str(20+15*len(values))})
    ET.SubElement(legend,'title').text='Nominal profile dimension legend'
    for i,(path,qty,_,a,b) in enumerate(values):
        t=ET.SubElement(legend,'text',{'x':'4','y':str(16+i*15),'font-size':'11','data-source':path})
        t.text=f'{path} ({qty})  {a}'+(f'  {b}' if b else '')
    docs['drawing-legend.svg']=ET.tostring(legend,encoding='utf8',xml_declaration=True)
    docs['drawing-shop.svg']=expected['drawing'];docs['template-shop.svg']=expected['template']
    docs['display-ledger.json']=canonical(data)
    # Read back the serialized ledger and verify exact source inventory plus
    # independent number formatting and error bounds. No role may supply its
    # own approved quantity or geometry.
    observed=json.loads(docs['display-ledger.json'])
    demand(observed['count']==len(expected_records) and len(observed['records'])==len(expected_records),'PROFILE_LEDGER_COVERAGE')
    used=set();seen_errors=dict.fromkeys(UNITS,F(0))
    for r in observed['records']:
        key=r['source_pointer'];demand(key==r['path'] and key not in used and key in expected_records,'PROFILE_LEDGER_POINTER')
        used.add(key)
        qty, val=expected_records[key]
        demand(qty==r['quantity'] and val==r['canonical'] and r['source_unit']==UNITS[qty],'PROFILE_LEDGER_QUANTITY')
        seen_errors[qty]=max(seen_errors[qty],proof(val,qty,settings,r['displays'])[0])
    demand(used==set(expected_records) and observed['max_display_error']=={k:ratio(v) for k,v in seen_errors.items()},'PROFILE_LEDGER_REPLAY')
    demand(svg_template(docs['template-shop.svg'],concept,plan,approved)==cal,'PROFILE_TEMPLATE_COPY')
    return docs,{'count':data['count'],'max_display_error':data['max_display_error']}
