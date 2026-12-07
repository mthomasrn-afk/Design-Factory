"""Independent, analytic expectation fixtures; no product-geometry imports.

Units for the fixture construction only are mm; quantities are emitted in μm.
Expected areas use rectangle, orthogonal notch and circle-sector decomposition.
"""
from decimal import Decimal as D, localcontext
from copy import deepcopy
import json,sys
from pathlib import Path
PI=D('3.14159265358979323846264338327950288419716939937510')

def q(x):return int(D(str(x))*1000)
def pt(*p):return [q(v) for v in p]
def line(a,b):return {'kind':'line','start_um':pt(*a),'end_um':pt(*b)}
def arc(a,m,b):return {'kind':'arc','start_um':pt(*a),'via_um':pt(*m),'end_um':pt(*b)}
def polygon(verts):return [line(a,b) for a,b in zip(verts,verts[1:]+verts[:1])]
def circle(cx,cy,r,cw=False):
    s=-1 if cw else 1; a=(cx+r,cy);b=(cx-r,cy)
    return [arc(a,(cx,cy+s*r),b),arc(b,(cx,cy-s*r),a)]
def part(outer,holes=(),*,pid='part',stock=(100,80,10),position=(0,0,0),grain='length',blade=None,feature=1):
    return {'part_id':pid,'material':'maple','stock_length_um':q(stock[0]),'stock_width_um':q(stock[1]),'stock_thickness_um':q(stock[2]),'position_um':pt(*position),'grain_axis':grain,'min_feature_um':q(feature),'outer':outer,'holes':list(holes),'blade_screen':blade}
def blade(minradius):return {'kerf_um':1100,'min_turn_radius_um':q(minradius),'provenance':'Synthetic actual-blade input fixture'}
def make(name,*parts):return {'schema_version':1,'label':name,'unit':'um','parts':list(parts)}
def fixtures():
    r=polygon([(0,0),(100,0),(100,80),(0,80)])
    round_top=[line((0,0),(100,0)),line((100,0),(100,75)),arc((100,75),(98,79),(95,80)),line((95,80),(0,80)),line((0,80),(0,0))]
    notch=[line((0,0),(100,0)),line((100,0),(100,80)),line((100,80),(60,80)),arc((60,80),(50,70),(40,80)),line((40,80),(0,80)),line((0,80),(0,0))]
    mixed=[*round_top[:3],line((95,80),(60,80)),*notch[3:]]
    arch=[line((0,0),(100,0)),line((100,0),(100,40)),arc((100,40),(50,90),(0,40)),line((0,40),(0,0))]
    dec=polygon([(0,0),(100,0),(100,10),(90,10),(90,20),(100,20),(100,30),(90,30),(90,40),(100,40),(100,80),(0,80)])
    c=circle(40,40,30)
    h1=circle(30,40,10,True);h2=circle(51,40,10,True)
    widest=[line((0,0),(500,0)),line((500,0),(1000,0)),line((1000,0),(1500,0)),line((1500,0),(2000,0)),
        line((2000,0),(2000,160)),line((2000,160),(2000,320)),line((2000,320),(1780,320)),line((1780,320),(1560,320)),
        arc((1560,320),(1000,400),(440,320)),line((440,320),(0,320)),line((0,320),(0,160)),line((0,160),(0,0))]
    p10=[part(widest,(circle(500,160,20,True),circle(1500,160,20,True)),pid=f'p{i+1}',stock=(2000,500,5),position=(-5000+2000*(i%4),500*(i//4),0),grain=('length' if i%2==0 else 'width')) for i in range(8)]
    return {
        'P01':make('Rectangular baseline',part(r)), 'P02':make('Convex rounded bracket',part(round_top)),
        'P03':make('Mixed curve leg',part(mixed)), 'P04':make('Symmetric arch',part(arch,stock=(100,90,10))),
        'P05':make('Mixed concavities',part(dec[:10]+[line((100,80),(60,80)),notch[3],*notch[4:]])),
        'P06':make('Semicircular pair',part(c)), 'P07':make('One internal opening',part(r,(h1,))),
        'P08':make('Two holes exact web',part(r,(h1,h2))),
        'P09':make('Assembly with three blade states',part(notch,pid='screen-pass',blade=blade(9),feature=2),
            part(notch,pid='screen-fail',blade=blade(11),feature=2,position=(100,0,0),grain='width'),
            part(notch,pid='not-assessed',position=(201,0,0),stock=(120,85,12))),
        'P10':make('Combined edge and part caps',*p10),
    }
def answers():
    with localcontext() as c:
        c.prec=44
        bracket=D(7975)+D('6.25')*PI
        wide=D(640000)+D(4_000_000)*sum(((-1)**n*(D(7)/24)**(2*n+1)/D(2*n+1) for n in range(60)),D(0))-D(1_075_200)-D(800)*PI
        return {'P01':[D(8000)],'P02':[bracket],'P03':[bracket-50*PI],
        'P04':[4000+1250*PI],'P05':[7800-50*PI],'P06':[900*PI],'P07':[8000-100*PI],
        'P08':[8000-200*PI],'P09':[8000-50*PI]*3,'P10':[wide]*8}
if __name__=='__main__':
    case=fixtures()
    for k,a in answers().items():
        print(k,len(case[k]['parts']),sum(len(t) for p in case[k]['parts'] for t in [p['outer'],*p['holes']]),[str(x) for x in a])
    if len(sys.argv)>1:
        d=Path(sys.argv[1]);d.mkdir(parents=True,exist_ok=True)
        for k,c in case.items():(d/(k.lower()+'.json')).write_text(json.dumps(c,indent=2,sort_keys=True)+'\n')
