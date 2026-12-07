"""Independent certificate interpreter: never imports the placement solver."""
from fractions import Fraction
from math import prod
from ..contracts import JobError
from ..units.numbers import ratio
from .model import DEPTH, NODES, STATES, VARIANTS

def check(flag,code='OPTIMIZATION_CERTIFICATE'):
    if not flag:
        raise JobError('failed',code)

def _allows(d, s, dim, turn):
    g = d.grain
    a,b,t = d.size
    if turn==90:
        check(d.rotate and d.mode=='guillotine')
        a,b=b,a
        if g!='neutral':
            g='length' if g=='width' else 'width'
    return (a,b,t)==dim and d.mode==s.mode and d.material==s.material and g==s.grain

def _single(d,s):
    a,b,_=d.size
    w,h=s.size[0]-sum(s.trim[:2]),s.size[1]-sum(s.trim[2:])
    # A crosscut cannot change the stock cross-section.
    if d.mode=='crosscut' and h!=b:
        return False
    for t, x,y in ((0,a,b),(90,b,a)):
        if t==90 and (not d.rotate or d.mode!='guillotine'):
            continue
        if _allows(d,s,(x,y,s.size[2]),t) and all(g==0 or g>=max(1,s.kerf) for g in (w-x,h-y)):
            return True
    return False

def verify(result, demands, stock):
    d_by={d.id:d for d in demands};s_by={s.id:s for s in stock}
    check(set(result)=={'status','trees','score','baseline','shortages','states','variants','budget_exhausted'})
    check(type(result['states']) is int and 0<=result['states']<=STATES)
    check(type(result['variants']) is int and 0<=result['variants']<=VARIANTS)
    check(type(result['budget_exhausted']) is bool)
    status=result['status']; needed=set(d_by); covered=set(); consumed=set()
    if status in ('NO_PLAN_FOUND','PROVEN_INFEASIBLE'):
        check(result['trees']==[] and result['baseline'] is None and result['score'] is None)
        shortages=sorted(d.id for d in demands if not any(_single(d,s) for s in stock))
        check(result['shortages']==shortages)
        check((status=='PROVEN_INFEASIBLE')==bool(shortages))
        return []
    check(status in ('FEASIBLE','OPTIMAL_PROVEN') and result['shortages']==[])
    observed=[]; total_nodes=0
    for tree in result['trees']:
        key=tree['stock']; nodes=tree['nodes']
        check(set(tree)=={'stock','nodes'} and key in s_by and key not in consumed and type(nodes) is dict)
        consumed.add(key);s=s_by[key]; visited=set()
        cuts=[]; blanks=[]; remnants=[]
        ll,ww,tt=s.size
        start,end,left,right=s.trim
        trim_boxes=[b for b in [(0,0,start,ww),(ll-end,0,end,ww),
                      (start,0,ll-start-end,left),(start,ww-right,ll-start-end,right)] if b[2] and b[3]]
        def visit(path, x,y,w,h):
            nonlocal total_nodes
            total_nodes+=1
            check(total_nodes<=NODES and len(path)-1<=DEPTH and path in nodes and w>0 and h>0)
            check(0<=x and 0<=y and x+w<=ll and y+h<=ww)
            node=nodes[path];visited.add(path)
            check(type(node) is dict)
            if set(node)=={'axis','at'}:
                axis=node['axis'];at=node['at'];k=s.kerf
                check(type(at) is int and axis in ('x','y') and (axis=='x' or s.mode=='guillotine'))
                if axis=='x':
                    first=at-x; remaining=x+w-at-k
                    a=(x,y,first,h); b=(at+k,y,remaining,h); strip=(at,y,k,h)
                else:
                    first=at-y; remaining=y+h-at-k
                    a=(x,y,w,first); b=(x,at+k,w,remaining); strip=(x,at,w,k)
                check(first>0 and remaining>=0 and remaining+k>0)
                cuts.append({'node':path,'axis':axis,'at':at,'kerf':k,'parent':[x,y,w,h],
                             'low':list(a),'high':list(b) if remaining else None,'strip':list(strip)})
                visit(path+'0',*a)
                if remaining:
                    visit(path+'1',*b)
            elif set(node)=={'demand','rotation'}:
                did=node['demand']; rotation=node['rotation']
                check(type(did) is str and did in needed-covered and type(rotation) is int and rotation in (0,90))
                check(_allows(d_by[did],s,(w,h,tt),rotation))
                covered.add(did)
                blanks.append({'node':path,'demand':did,'rotation':rotation,'box':[x,y,w,h]})
            else:
                usable=(w>=s.reuse[0] and h>=s.reuse[1] and tt>=s.reuse[2])
                check(node=={'remnant':'reusable' if usable else 'scrap'})
                remnants.append({'node':path,'class':node['remnant'],'box':[x,y,w,h]})
        visit('r',start,left,ll-start-end,ww-left-right)
        check(visited==set(nodes) and bool(blanks))
        def v(box):
            return box[2]*box[3]*tt
        gross=prod(s.size); blank=sum(v(b['box']) for b in blanks)
        trim=sum(v(b) for b in trim_boxes); kerf=sum(v(c['strip']) for c in cuts)
        reusable=sum(v(r['box']) for r in remnants if r['class']=='reusable')
        scrap=sum(v(r['box']) for r in remnants if r['class']=='scrap')
        check(gross==blank+trim+kerf+reusable+scrap)
        raw=sum(prod(d_by[b['demand']].raw) for b in blanks)
        account={'gross':gross,'usable':gross-trim,'allocated':blank,'allowance':blank-raw,'raw':raw,
            'trim':trim,'kerf':kerf,'reusable':reusable,'scrap':scrap,'waste':trim+kerf+scrap}
        observed.append({'stock':key,'material':s.material,'grain':s.grain,'mode':s.mode,'acquisition':s.acquisition,
            'size':list(s.size),'trim':[list(b) for b in trim_boxes],'cuts':cuts,'blanks':blanks,'remnants':remnants,
            'area':{k:v//tt for k,v in account.items()},'volume':account,
            'yield':{'raw_gross':ratio(Fraction(raw,gross)),'allocated_gross':ratio(Fraction(blank,gross)),
                     'raw_net':ratio(Fraction(raw,gross-trim))}})
    check(covered==needed)
    check([r['stock'] for r in observed]==sorted(consumed))
    score=[sum(x['acquisition'] for x in observed),sum(x['volume']['gross'] for x in observed if x['acquisition']),
           sum(x['volume']['gross'] for x in observed),sum(x['volume']['waste'] for x in observed),
           sum(len(x['cuts']) for x in observed)]
    check(score==result['score'] and all(type(x) is int for x in result['score']))
    check(result['baseline'] is None or (type(result['baseline']) is list and len(result['baseline'])==5 and
          all(type(n) is int and n>=0 for n in result['baseline']) and score<=result['baseline']))
    if status=='OPTIMAL_PROVEN':
        check(score==[0,0,sum(prod(d.size) for d in demands),0,0],'OPTIMIZATION_UNPROVEN_OPTIMALITY')
    return observed
