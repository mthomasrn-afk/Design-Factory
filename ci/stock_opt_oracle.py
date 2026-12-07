"""Independent finite oracle for tiny lattice fixtures.

Enumerate every material partition and every integral blade position in each
available rectangle. No production search, fit, split, accounting or
certificate functions. Each fixture is provided directly in canonical ticks.
"""
from functools import lru_cache
from itertools import combinations
from math import prod

def optimum(demands, stock, max_states=20_000):
    if not demands or len(demands)>8 or len(stock)>4:
        raise ValueError("tiny oracle only")
    if any(s.mode == 'guillotine' for s in stock) and (len(demands)>5 or len(stock)>2):
        raise ValueError("tiny sheet oracle only")
    visited = 0
    def charge():
        nonlocal visited
        visited += 1
        if visited > max_states:
            raise OverflowError
    @lru_cache(None)
    def panel(sidx, w, h, subset):
        charge()
        s = stock[sidx]
        if not subset:
            return (0 if all(a>=b for a,b in zip((w,h,s.size[2]),s.reuse)) else w*h*s.size[2],0)
        if len(subset)==1:
            d=demands[subset[0]]
            if d.mode==s.mode and d.material==s.material and d.size[2]==s.size[2]:
                for turn in range(1+int(d.rotate and d.mode=='guillotine')):
                    g=d.grain
                    if turn and g!='neutral':
                        g='width' if g=='length' else 'length'
                    if g==s.grain and (d.size[turn],d.size[1-turn])==(w,h):
                        return (0,0)
        winners=[]
        k=s.kerf
        for axis,(span,other) in enumerate(((w,h),(h,w))[:1+(s.mode=='guillotine')]):
            if span>128:
                raise ValueError("tiny oracle limits: 128 ticks per span")
            for first in range(1,min(span,span-k+1)):
                tail=span-first-k
                for count in range(len(subset)+1):
                    for left in combinations(subset,count):
                        right=tuple(i for i in subset if i not in left)
                        if tail==0 and right:
                            continue
                        a=panel(sidx,*( (first,other) if axis==0 else (other,first) ),left)
                        if a is None:
                            continue
                        b=panel(sidx,*( (tail,other) if axis==0 else (other,tail) ),right) if tail else (0,0)
                        if b is not None:
                            winners.append((a[0]+b[0]+k*other*s.size[2],1+a[1]+b[1]))
        return min(winners,default=None)
    @lru_cache(None)
    def solve(i, left):
        charge()
        if not left:
            return (0,0,0,0,0)
        if i==len(stock):
            return None
        s=stock[i]
        best=solve(i+1,left)
        for n in range(1,len(left)+1):
            for here in combinations(left,n):
                a=panel(i,s.length,s.width,here)
                if a is None:
                    continue
                b=solve(i+1,tuple(k for k in left if k not in here))
                if b is None:
                    continue
                v=prod(s.size)
                score=tuple(x+y for x,y in zip(b,(int(s.acquisition),v*s.acquisition,v,
                            a[0]+v-s.length*s.width*s.size[2],a[1])))
                if best is None or score<best:
                    best=score
        return best
    try:
        score=solve(0,tuple(range(len(demands))))
    except OverflowError:
        return {'status':'NOT_PROVEN','states':max_states}
    return {'status':'OPTIMAL' if score is not None else 'INFEASIBLE','score':score,'states':visited}
