"""Freeze v11 ingress and normalize all linear values exactly once."""
from dataclasses import dataclass
from fractions import Fraction
from math import prod
from ..contracts import NAME, SHA, require, shape
from ..units.numbers import parse

GRID = 16
DIM = 4096 * 1000 * GRID
DEMANDS, STOCK, ASSEMBLIES, GROUPS = 64, 32, 4, 32
STATES, VARIANTS, NODES, DEPTH, LEDGER = 20000, 4, 256, 64, 8192
TASK, REQUEST, INPUT, OUTPUT = 64 << 10, 256 << 10, 64 << 20, 8 << 20
FIELDS = ('length', 'width', 'thickness')
GRAINS = ('length', 'width', 'neutral')
MODES = ('crosscut', 'guillotine')
OP = 'woodworking.optimize-stock'

def integer(v, lo, hi):
    require(type(v) is int and lo <= v <= hi, 'OPTIMIZATION_LIMIT')
    return v

def truth(v):
    require(type(v) is bool)
    return v

def name(v):
    require(type(v) is str and NAME.fullmatch(v) and not v.endswith('.'), 'OPTIMIZATION_ID')
    return v

def digest(v):
    require(type(v) is str and SHA.fullmatch(v), 'OPTIMIZATION_BINDING')
    return v

def tick(v, *, zero=False):
    x = (parse(v) if type(v) is str else v) * GRID
    require(x.denominator == 1, 'OPTIMIZATION_GRID')
    return integer(int(x), int(not zero), DIM)

def dims(row, *, zero=False):
    shape(row, FIELDS)
    return tuple(tick(row[k], zero=zero) for k in FIELDS)

def choice(v, opts):
    require(v in opts)
    return v

def rows(v, maximum, minimum=0):
    require(type(v) is list and minimum <= len(v) <= maximum, 'OPTIMIZATION_LIMIT')
    return v

def expand(base, n):
    return base + '@' + str(n)

@dataclass(frozen=True, slots=True)
class Demand:
    id: str
    mode: str
    material: str
    raw: tuple
    allowance: tuple
    grain: str
    rotate: bool
    source: dict

    @property
    def size(self):
        return tuple(a + b for a, b in zip(self.raw, self.allowance))

@dataclass(frozen=True, slots=True)
class Stock:
    id: str
    mode: str
    material: str
    size: tuple
    grain: str
    acquisition: bool
    trim: tuple
    kerf: int
    reuse: tuple

    @property
    def width(self):
        return self.size[1]-self.trim[2]-self.trim[3]

    @property
    def length(self):
        return self.size[0]-self.trim[0]-self.trim[1]

def group(piece, size):
    return (piece.mode, piece.material, *size[1:]) if piece.mode == 'crosscut' else (piece.mode, piece.material, size[2])

def policy(raw):
    shape(raw, ('kerf', 'reusable_minimum'))
    return tick(raw['kerf'], zero=True), dims(raw['reusable_minimum'])

def make_demand(key, raw, settings, source):
    shape(settings, ('mode', 'material', 'grain', 'rotate', 'allowance'))
    mode = choice(settings['mode'], MODES)
    grain = choice(settings['grain'], GRAINS)
    rotate = truth(settings['rotate'])
    allow = dims(settings['allowance'], zero=True)
    require(mode != 'crosscut' or (not rotate and grain != 'width'), 'OPTIMIZATION_CROSS_SECTION')
    require(all(0 < a+b <= DIM for a,b in zip(raw,allow)), 'OPTIMIZATION_LIMIT')
    return Demand(key, mode, name(settings['material']), raw, allow, grain, rotate, source)

def read_manual(value):
    out = []
    for row_index,r in enumerate(rows(value, DEMANDS, 1)):
        shape(r, ('id','quantity','dimensions','mode','material','grain','rotate','allowance'))
        base = name(r['id'])
        n = integer(r['quantity'],1,DEMANDS)
        require(len(out)+n <= DEMANDS,'OPTIMIZATION_LIMIT')
        raw = dims(r['dimensions'])
        conf = {k:r[k] for k in ('mode','material','grain','rotate','allowance')}
        for i in range(1,n+1):
            out.append(make_demand(expand(base,i),raw,conf,{'authority':'manual','row_id':base,'row_index':row_index,'occurrence':i,
                     'dimensions':[f'/demands/{row_index}/dimensions/{k}' for k in FIELDS]}))
    return out

def ingress(raw, load_cad):
    shape(raw, ('schema_version','source_mode','demands','assemblies','inventory','policies'))
    require(type(raw['schema_version']) is int and raw['schema_version']==1)
    shape(raw['policies'], MODES)
    policies = {m:policy(raw['policies'][m]) for m in MODES}
    mode = choice(raw['source_mode'], ('manual','cad'))
    if mode == 'manual':
        require(rows(raw['assemblies'],0)==[])
        demand, excluded = read_manual(raw['demands']), []
    else:
        require(rows(raw['demands'],0)==[])
        demand, excluded = load_cad(rows(raw['assemblies'],ASSEMBLIES,1))
    require(len(demand)+len(excluded) <= DEMANDS, 'OPTIMIZATION_LIMIT')
    require(len({d.id for d in demand}|{r['id'] for r in excluded})==len(demand)+len(excluded),
            'OPTIMIZATION_DUPLICATE_DEMAND')
    stock = []
    for r in rows(raw['inventory'],STOCK,1):
        shape(r, ('id','quantity','mode','material','dimensions','grain','acquisition','trim'))
        base, n = name(r['id']), integer(r['quantity'],1,STOCK)
        require(len(stock)+n <= STOCK,'OPTIMIZATION_LIMIT')
        mode = choice(r['mode'],MODES)
        grain = choice(r['grain'],GRAINS)
        material = name(r['material'])
        acquisition = truth(r['acquisition'])
        size = dims(r['dimensions'])
        shape(r['trim'], ('start','end','left','right'))
        trim = tuple(tick(r['trim'][k],zero=True) for k in ('start','end','left','right'))
        require(sum(trim[:2]) < size[0] and sum(trim[2:]) < size[1], 'OPTIMIZATION_TRIM')
        require(mode != 'crosscut' or (trim[2:]==(0,0) and grain != 'width'),'OPTIMIZATION_CROSS_SECTION')
        kerf, reuse = policies[mode]
        for i in range(1,n+1):
            stock.append(Stock(expand(base,i),mode,material,size,grain,acquisition,trim,kerf,reuse))
    require(len({s.id for s in stock})==len(stock),'OPTIMIZATION_DUPLICATE_STOCK')
    require(len({group(d,d.size) for d in demand}|{group(s,s.size) for s in stock}) <= GROUPS,'OPTIMIZATION_GROUPS')
    return tuple(sorted(demand,key=lambda v:v.id)),tuple(sorted(stock,key=lambda v:v.id)),sorted(excluded,key=lambda r:r['id'])
