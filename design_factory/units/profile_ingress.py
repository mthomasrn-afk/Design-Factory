"""Closed v3 measurement length inventory for profile task v9."""
from .ingress import length, reject, roster, slots
LENGTHS={'stock_length_um':length(10_000,2_000_000),
         'stock_width_um':length(10_000,2_000_000),
         'stock_thickness_um':length(2_000,100_000),
         'position_um':length(-5_000_000,5_000_000,vector=3),
         'min_feature_um':length(1_000,100_000)}
POINT=length(0,2_000_000,vector=2)
BLADE={'kerf_um':length(100,10000),'min_turn_radius_um':length(1000,200000)}
def dimensional_slots(concept):
    for path,p in roster(concept,'parts',(),8):
        yield from slots(p,LENGTHS,path)
        blade=p.get('blade_screen')
        if blade is not None:yield from slots(blade,BLADE,path+('blade_screen',))
        holes=p.get('holes')
        if type(holes) is not list or len(holes)>2:reject('INVALID_MEASUREMENT_REQUEST',path+('holes',))
        rows=[(path+('outer',),p.get('outer'))]+[(path+('holes',i),q) for i,q in enumerate(holes)]
        for prefix,r in rows:
            if type(r) is not list or not 2<=len(r)<=32:reject('INVALID_MEASUREMENT_REQUEST',prefix)
            for i,e in enumerate(r):
                site=prefix+(i,)
                if type(e) is not dict or e.get('kind') not in ('line','arc'):
                    reject('INVALID_MEASUREMENT_REQUEST',site)
                keys=('start_um','end_um','via_um') if e['kind']=='arc' else ('start_um','end_um')
                yield from slots(e,dict.fromkeys(keys,POINT),site)
