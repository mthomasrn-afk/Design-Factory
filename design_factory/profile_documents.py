"""Source-bound nominal schedule and passive, unscaled profile sheets."""
from csv import writer
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from fractions import Fraction as F
from io import StringIO
import json
from xml.etree import ElementTree as ET

from .profile_intervals import PI,div,edge_length,scale,sweep
from .profile_topology import sqrt_interval
from .units.numbers import ratio

NS='http://www.w3.org/2000/svg'
SOURCE='exact-source-line-and-arc'
def q(v):
    a,b=map(F,v)
    return ratio(a) if a==b else {'lo':ratio(a),'hi':ratio(b),'source':SOURCE,'method':'outward-interval'}
def mm(x):
    with localcontext() as ctx:
        ctx.prec=45
        x=F(x)/1000
        s=format((Decimal(x.numerator)/Decimal(x.denominator)).quantize(Decimal('.000000001'),rounding=ROUND_HALF_EVEN),'f').rstrip('0').rstrip('.')
        return '0' if s in ('','-0') else s
def csv(rows):
    buf=StringIO(newline=''); writer(buf,lineterminator='\n').writerows(rows)
    return buf.getvalue().encode()
def encode(o):
    return (json.dumps(o,sort_keys=True,separators=(',',':'))+'\n').encode()
def layout(parts):
    margin=30_000; gutter=20_000; y=margin;loc=[]
    # Fixed row packing by list order; no stock nesting, no automatic scaling.
    for i in range(0,len(parts),4):
        x=margin;hh=0
        for p in parts[i:i+4]:
            loc.append((x,y));x+=p['stock_length_um']+gutter;hh=max(hh,p['stock_width_um'])
        y+=hh+gutter
    width=max(x+p['stock_length_um']+margin for (x,_),p in zip(loc,parts))
    width=max(width,180_000);height=y+150_000
    if max(width,height)>10_000_000:raise ValueError('PROFILE_SHEET_SIZE')
    return width,height,loc
def graphic(concept,plan,sha,template):
    w,h,offsets=layout(concept['parts'])
    root=ET.Element('svg',{'xmlns':NS,'width':mm(w)+'mm','height':mm(h)+'mm',
      'viewBox':f'0 0 {mm(w)} {mm(h)}','data-concept-sha256':sha,
      'data-role':'template' if template else 'dimensioned-drawing'})
    ET.SubElement(root,'title').text=concept['label']+(' digital template' if template else ' nominal dimensions')
    ET.SubElement(root,'desc').text='Dimensions are nominal; verify physical print scale independently. No fabrication or machine safety certification.'
    for p,row,(x,y) in zip(concept['parts'],plan['parts'],offsets,strict=True):
        dx,dy=p['stock_length_um'],p['stock_width_um'];pid=p['part_id']
        g=ET.SubElement(root,'g',{'id':pid,'data-origin-mm':mm(x)+' '+mm(y+dy)})
        def point(pt):return f'{mm(x+pt[0])} {mm(y+dy-pt[1])}'
        ET.SubElement(g,'rect',{'id':pid+'-stock','x':mm(x),'y':mm(y),'width':mm(dx),
                            'height':mm(dy),'fill':'none','stroke':'gray','stroke-dasharray':'2 1'})
        ET.SubElement(g,'text',{'x':mm(x),'y':mm(y-4000),'font-size':'3'}).text=f'{pid} ({p["material"]})'
        direction=(min(dx//2,25_000),0) if p['grain_axis']=='length' else (0,min(dy//2,25_000))
        ET.SubElement(g,'path',{'id':pid+'-grain','data-grain':p['grain_axis'],
                        'd':f'M {point((0,0))} L {point(direction)}','stroke':'gray'})
        ET.SubElement(g,'circle',{'id':pid+'-origin','cx':mm(x),'cy':mm(y+dy),'r':'0.5'})
        for i,loop in enumerate(row['loops']):
            commands=[f'M {point(loop[0].start)}']
            for e in loop:
                if e.center is None:commands.append(f'L {point(e.end)}')
                else:
                    r=mm(sum(sqrt_interval(e.radius2))/2)
                    commands.append(f'A {r} {r} 0 0 {int(e.turn<0)} {point(e.end)}')
            loop_id=f'{pid}-loop-{i}'
            ET.SubElement(g,'path',{'id':loop_id,'d':' '.join(commands+['Z']),
                 'fill':'none','stroke':'black','stroke-width':'0.2','data-loop-role':'outer' if i==0 else 'opening'})
            lo=loop[0].start
            ET.SubElement(g,'text',{'x':mm(x+lo[0]+1000),'y':mm(y+dy-lo[1]-1000),
                        'font-size':'2','data-loop-id':loop_id}).text=f'{pid} / loop {i}'
        if not template:
            ET.SubElement(g,'text',{'x':mm(x),'y':mm(y+dy+4500),'font-size':'3'}).text=(
                f'{mm(dx)} × {mm(dy)} × {mm(p["stock_thickness_um"])} mm stock; grain {p["grain_axis"]}')
    cal_x,cal_y=20_000,h-120_000
    for axis,b in [('horizontal',(cal_x+100_000,cal_y)),('vertical',(cal_x,cal_y+100_000))]:
        ET.SubElement(root,'line',{'id':'reference-'+axis,'x1':mm(cal_x),'y1':mm(cal_y),
                      'x2':mm(b[0]),'y2':mm(b[1]),'stroke':'black','stroke-width':'0.2',
                      'data-reference-length-mm':'100'})
    ET.SubElement(root,'text',{'x':mm(cal_x+2000),'y':mm(cal_y-2000),'font-size':'3'}).text=(
        '100 mm digital reference (verify physical print independently)')
    return ET.tostring(root,encoding='utf8',xml_declaration=True)

def exchange(concept,plan,approved):
    bom=[('part_id','material','quantity')]
    cuts=[('part_id','length_um','width_um','thickness_um','grain_axis','x_um','y_um','z_um')]
    edge_table=[('part_id','loop_index','edge_index','kind','start_x_um','start_y_um','via_x_um','via_y_um',
      'end_x_um','end_y_um','center_x_um','center_y_um','radius_um','sweep_deg','length_um','blade_screen')]
    material=[]; checks=[]
    for p,row in zip(concept['parts'],plan['parts'],strict=True):
        part_id=p['part_id']; b=row['blade_screen']
        bom.append((part_id,p['material'],1))
        cuts.append((part_id,p['stock_length_um'],p['stock_width_um'],p['stock_thickness_um'],p['grain_axis'],*p['position_um']))
        material.append({k:v for k,v in p.items() if k not in ('blade_screen','outer','holes')})
        dims=row['metrics']
        checks.append({'part_id':part_id,'area_um2':q(dims['area_um2']),'volume_um3':q(dims['volume_um3']),
          'perimeter_um':q(dims['perimeter_um']),'centroid_um':[q(x) for x in dims['centroid_um']],
          'bounds_um':[[q(t) for t in x] for x in dims['bounds_um']],
          'min_separation_um':None if row['min_separation_um'] is None else q(row['min_separation_um']),
          'blade_screen':b})
        for i,loop in enumerate(row['loops']):
            for j,e in enumerate(loop):
                fmt=lambda x:json.dumps(x,sort_keys=True,separators=(',',':'))
                width=fmt(q(edge_length(e)))
                basic=(part_id,i,j,'line' if e.center is None else 'arc',*e.start,*(e.via or ('','')),*e.end)
                if e.center is None:values=('','','','')
                else:values=(fmt(ratio(e.center[0])),fmt(ratio(e.center[1])),fmt(q(sqrt_interval(e.radius2))),fmt(q(div(scale(sweep(e),180),PI))))
                edge_table.append((*basic,*values,width,b['status']))
    return {'profile-parts':encode({'schema_version':1,'concept_sha256':approved,'parts':material}),
            'profile-checks':encode({'schema_version':1,'concept_sha256':approved,'parts':checks,
                        'segment_count':plan['segment_count'],'clearance_candidate_count':plan['clearance_candidate_count']}),
            'bom':csv(bom),'cutlist':csv(cuts),'machining':csv(edge_table),
            'drawing':graphic(concept,plan,approved,False),'template':graphic(concept,plan,approved,True)}
