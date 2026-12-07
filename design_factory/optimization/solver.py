"""Bounded deterministic packing over a forest of live rectangular leaves.

Four stable order/rank variants include the fixed baseline. Limited backtracking
improves small jobs. Only the independent replay may admit a proof label.
"""
from math import prod
from .model import DEPTH, NODES, STATES, group

def oriented(d, s):
    if group(d,d.size)!=group(s,s.size):
        return
    a,b,_=d.size
    if d.grain==s.grain:
        yield a,b,0
    if d.rotate and s.mode=='guillotine':
        g={'length':'width','width':'length','neutral':'neutral'}[d.grain]
        if g==s.grain and (a!=b or d.grain!='neutral'):
            yield b,a,90

def dimensions_fit(w,h,a,b,k):
    return all(x==0 or x>=k for x in (w-a,h-b)) and w>=a and h>=b

def individual(d,s):
    return any(dimensions_fit(s.length,s.width,a,b,s.kerf) for a,b,_ in oriented(d,s))

def leaf_pack(path, box, a,b, rotation,k, order,d):
    """Corner extraction gives at most two cuts; leave the live siblings."""
    x,y,w,h=box
    live=[]; nodes={}
    current=path
    for axis in order:
        span, need = (w,a) if axis=='x' else (h,b)
        if span==need:
            continue
        pos = (x if axis=='x' else y)+need
        nodes[current]={'axis':axis,'at':pos}
        tail=span-need-k
        if tail:
            rect=(pos+k,y,tail,h) if axis=='x' else (x,pos+k,w,tail)
            live.append((current+'1',rect))
        current+='0'
        if axis=='x':
            w=need
        else:
            h=need
    nodes[current]={'demand':d.id,'rotation':rotation}
    return live,nodes

def volume(box,s):
    return box[2]*box[3]*s.size[2]

def is_reusable(box,s):
    return all(a>=b for a,b in zip((*box[2:],s.size[2]),s.reuse))

def cost(forest, stock, demand_volume):
    used = acquired = av = waste = cuts = 0
    for i,(leaves,nodes) in forest.items():
        s=stock[i]; v=prod(s.size)
        used+=v
        if s.acquisition:
            acquired+=1; av+=v
        waste += v - sum(volume(rect,s) for rect in leaves.values() if is_reusable(rect,s))
        cuts += sum('axis' in n for n in nodes.values())
    return acquired,av,used,waste-demand_volume,cuts

def certificate(forest, stock):
    return [{'stock':stock[i].id,'nodes':dict(sorted(({**nodes,**{p:{'remnant':
            'reusable' if is_reusable(r,stock[i]) else 'scrap'} for p,r in leaves.items()}}).items()))}
            for i,(leaves,nodes) in sorted(forest.items())]

def solve(demands, stock, limit=STATES, *, improve=True):
    assert type(limit) is int and 0<=limit<=STATES
    if not demands:
        return {'status':'FEASIBLE','trees':[],'score':[0]*5,'baseline':[0]*5,
                'shortages':[],'states':0,'variants':0,'budget_exhausted':False}
    indexes={}
    for i,s in enumerate(stock):
        indexes.setdefault(group(s,s.size),[]).append(i)
    options={d.id:[i for i in indexes.get(group(d,d.size),[]) if individual(d,stock[i])] for d in demands}
    bad=[d.id for d in demands if not options[d.id]]
    if bad:
        return {'status':'PROVEN_INFEASIBLE','trees':[],'score':None,'baseline':None,
                'shortages':bad,'states':0,'variants':0,'budget_exhausted':False}
    demand_volume=sum(prod(d.size) for d in demands)
    best=None; baseline=None; states=variants=0
    def selected(forest, i, p, siblings, nodes):
        nxt=dict(forest)
        leaves, allnodes=entry(forest,i)
        keep=dict(leaves); del keep[p]; keep.update(siblings)
        nxt[i]=(keep,{**allnodes,**nodes})
        return nxt

    def entry(forest,i):
        s=stock[i]
        return forest[i] if i in forest else ({'r':(s.trim[0],s.trim[2],s.length,s.width)},{})

    def moves(forest,d,variant):
        count=sum(len(n)+len(l) for l,n in forest.values())
        ans=[]
        for i in options[d.id]:
            s=stock[i]
            leaves,nodes=entry(forest,i)
            fresh=i not in forest
            for p,box in leaves.items():
                _,_,w,h=box
                for a,b,turn in oriented(d,s):
                    if not dimensions_fit(w,h,a,b,s.kerf):
                        continue
                    orders=((0,('x','y')),(1,('y','x'))) if s.mode=='guillotine' and w!=a and h!=b else ((0,('x','y')),)
                    for order_id,axes in orders:
                        siblings, new = leaf_pack(p,box,a,b,turn,s.kerf,axes,d)
                        if count+len(siblings)+len(new)-int(not fresh)>NODES or max(map(len,new))>DEPTH+1 or any(len(r)>DEPTH+1 for r,_ in siblings):
                            continue
                        excess=w*h-a*b
                        split=len(new)-1
                        residuals=[r[2]*r[3] for _,r in siblings]
                        largest=max(residuals,default=0)
                        edge=min(w-a,h-b)
                        waste=w*h - sum(r[2]*r[3] for _,r in siblings if is_reusable(r,s)) - a*b
                        rank=((excess,split,order_id),(waste,split,-largest),
                              (edge,-largest,excess),(excess,-largest,split))[variant]
                        rank=(fresh and s.acquisition,prod(s.size) if fresh else 0,*rank,s.id,p,turn,order_id)
                        ans.append((rank,i,p,siblings,new))
        ans.sort(key=lambda m:m[0])
        return ans

    def record(forest):
        nonlocal best
        score=cost(forest,stock,demand_volume)
        trees=certificate(forest,stock)
        # Plan order and local split order are platform-neutral scalar data.
        tie=tuple((x['stock'],tuple((p,tuple(sorted(n.items()))) for p,n in x['nodes'].items())) for x in trees)
        if best is None or (score,tie)<best[:2]:
            best=score,tie,trees
        return score
    keys=(lambda d:(-prod(d.size),-max(d.size[:2]),d.id),
          lambda d:(len(options[d.id]),-max(d.size[:2]),-prod(d.size),d.id),
          lambda d:(-max(d.size[:2]),-min(d.size[:2]),d.id),
          lambda d:(-d.size[1],-d.size[0],d.id))
    orders=[]
    for v,key in enumerate(keys if improve else keys[:1]):
        if states>=limit:
            break
        variants+=1
        ordered=sorted(demands,key=key);orders.append(ordered)
        f={}
        for d in ordered:
            if states>=limit:
                break
            states+=1
            m=moves(f,d,v)
            if not m:
                break
            f=selected(f,*m[0][1:])
        else:
            if states>=limit:
                break
            states+=1  # A complete incumbent is also an explored state.
            value=record(f)
            if v==0:
                baseline=list(value)
    if improve and len(demands)<=8 and orders:
        ordered=orders[1 if len(orders)>1 else 0]
        def improve_small(n, f, choices_left):
            nonlocal states
            if states>=limit:
                return
            states+=1
            if n==len(ordered):
                record(f); return
            seen=set()
            for j,(_,i,p,sib,new) in enumerate(moves(f,ordered[n],1)):
                if j and not choices_left or j>=8 or states>=limit:
                    break
                s=stock[i]
                # Fresh identical pieces differ only in deterministic names;
                # retaining the first is sufficient for numeric improvement.
                signature=(s.size,s.trim,s.kerf,s.reuse,s.grain,s.acquisition)
                if i not in f and (signature,tuple((q, tuple(c.items())) for q,c in new.items())) in seen:
                    continue
                if i not in f:
                    seen.add((signature,tuple((q, tuple(c.items())) for q,c in new.items())))
                improve_small(n+1,selected(f,i,p,sib,new),choices_left - int(j!=0))
        improve_small(0,{},2)
    if best is None:
        return {'status':'NO_PLAN_FOUND','trees':[],'score':None,'baseline':baseline,'shortages':[],
                'states':states,'variants':variants,'budget_exhausted':states>=limit}
    score,_,trees=best
    # Independently checkable global lower bound: existing stock, exact demand
    # volume, zero unrecoverable loss and zero cuts.
    status='OPTIMAL_PROVEN' if score==(0,0,demand_volume,0,0) else 'FEASIBLE'
    return {'status':status,'trees':trees,'score':list(score),'baseline':baseline,'shortages':[],
            'states':states,'variants':variants,'budget_exhausted':states>=limit}
