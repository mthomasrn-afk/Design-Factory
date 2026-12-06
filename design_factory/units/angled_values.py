"""Bounded v2 quantity serialization and presentation; no CAD quantization."""
from fractions import Fraction
import re

from ..contracts import JobError
from .numbers import (_decimal, _mixed, _rounded_count, convert, display, ratio,
                      views)
from .verification import independent_views, render_number

UNITS = {"length":"um", "area":"um2", "volume":"um3", "angle":"deg"}
EXP = {"length":1, "area":2, "volume":3, "angle":0}
# Much smaller than the language's conversion limit, while allowing rational
# area/volume products of bounded high-precision geometry endpoints.
INT = re.compile(r"-?(?:0|[1-9][0-9]{0,383})")
TOKEN = re.compile(r"[a-zA-Z0-9/_.:+ -]{1,192}")


def demand(ok, status="failed", code="DISPLAY_LEDGER_MISMATCH"):
    if not ok:
        raise JobError(status, code)


def read_ratio(r):
    demand(type(r) is dict and set(r)=={"numerator","denominator"} and
           all(type(v) is str and INT.fullmatch(v) for v in r.values()))
    n,d=int(r["numerator"]),int(r["denominator"])
    demand(d>0)
    q=Fraction(n,d)
    demand(r==ratio(q))
    return q


def bounds(value, quantity):
    demand(type(quantity) is str and quantity in UNITS and type(value) is dict)
    interval = set(value)=={"lo","hi","source","method"}
    if interval:
        for k in ("source","method"):
            demand(type(value[k]) is str and TOKEN.fullmatch(value[k]))
        low,high=read_ratio(value["lo"]),read_ratio(value["hi"])
        demand(low<high)
    else:
        low=high=read_ratio(value)
    lim=4096000**EXP[quantity] if quantity!="angle" else 360
    # Secondary aggregate enclosure bound: 16 parts and signed work offsets.
    if quantity!="angle":
        lim*=16
    demand(-lim<=low<=high<=lim and (quantity not in {"area","volume"} or low>=0))
    if quantity=="length":
        demand(high-low<=Fraction(1,10000))
    elif quantity=="angle":
        demand(high-low<=Fraction(1,100000))
    return low,high,interval


def _interval_fallback(lo,hi,quantity):
    power=EXP[quantity]
    scale=1000**power
    unit={0:"deg",1:"mm",2:"mm2",3:"mm3"}[power]
    return f" ([{lo/scale}, {hi/scale}] {unit}; nonzero-before-rounding)"


def format_values(value,quantity,settings,selected=None):
    """Return display text, canonical rounded value and worst endpoint error."""
    lo,hi,is_interval=bounds(value,quantity)
    if not is_interval and quantity!="angle":
        return [dict(r,max_absolute_error=r["absolute_error"]) for r in display(lo,quantity,settings)]
    if quantity=="angle":
        # v1 integer-angle grammar and formatter remain untouched.
        selected=[{"unit":"deg","suffix":"_deg_display","places":6,"denominator":None}]
    elif selected is None:
        selected=views(settings,quantity)
    middle=(lo+hi)/2
    rows=[]
    for spec in selected:
        unit=spec["unit"]
        factor=1 if quantity=="angle" else convert(1,unit,quantity)
        subdivision=spec["denominator"] or 10**spec["places"]
        ticks=_rounded_count(middle*subdivision/factor)
        shown=Fraction(ticks*factor,subdivision)
        error=shown-middle
        maximum=max(abs(shown-lo),abs(shown-hi))
        approx=bool(maximum)
        text=_mixed(ticks,subdivision) if spec["denominator"] else _decimal(ticks,spec["places"])
        text=("~" if approx else "")+text+" "+unit
        warnings=[]
        if not ticks and (lo>0 or hi<0):
            warnings.append("nonzero-before-rounding")
            text+=_interval_fallback(lo,hi,quantity) if is_interval else f" (exact {lo} deg; nonzero-before-rounding)"
        if middle and maximum*2>=abs(middle):
            warnings.append("tight-display")
        rows.append(dict(suffix=spec["suffix"],unit=unit,text=text,displayed=ratio(shown),
                         error=ratio(error),absolute_error=ratio(abs(error)),max_absolute_error=ratio(maximum),
                         approximate=approx,warnings=warnings))
    return rows


def proof(value, quantity, settings, actual):
    """Independent endpoint, rounding and text verification; no producer calls."""
    lo,hi,is_interval=bounds(value,quantity)
    exact=(lo+hi)/2
    options=( [("_deg_display","deg",1,1000000,False,6)] if quantity=="angle"
              else independent_views(settings,quantity) )
    demand(type(actual) is list and len(actual)==len(options))
    maximum=Fraction()
    labels=[]
    for row,(suffix,unit,scale,n,frac,places) in zip(actual,options):
        demand(type(row) is dict and set(row)=={"suffix","unit","text","displayed","error",
               "absolute_error","max_absolute_error","approximate","warnings"})
        q=exact*n/scale
        floor=q.numerator//q.denominator
        ticks=min((floor,floor+1),key=lambda k:(abs(q-k),-abs(k)))
        physical=Fraction(ticks*scale,n)
        error=physical-exact
        bound=max(abs(physical-lo),abs(physical-hi))
        if not is_interval and quantity!="angle":
            text,notes=render_number(lo,quantity,unit,scale,ticks,n,frac,places,error)
        else:
            if frac:
                whole,remainder=divmod(abs(ticks),n)
                raw=" ".join(([str(whole)] if whole else [])+
                             ([str(Fraction(remainder,n))] if remainder else [])) or "0"
            else:
                s=str(abs(ticks)).rjust(places+1,"0")
                raw=s if not places else s[:-places]+"."+s[-places:]
            text=("~" if bound else "")+("-" if ticks<0 else "")+raw+" "+unit
            notes=[]
            if ticks==0 and not lo<=0<=hi:
                notes.append("nonzero-before-rounding")
                if is_interval:
                    base={0:"deg",1:"mm",2:"mm2",3:"mm3"}[EXP[quantity]]
                    f=1000**EXP[quantity]
                    text+=" ([{}, {}] {}; nonzero-before-rounding)".format(lo/f,hi/f,base)
                else:
                    text+=f" (exact {lo} deg; nonzero-before-rounding)"
            if exact and bound>=abs(exact)/2:
                notes.append("tight-display")
        demand(row["suffix"]==suffix and row["unit"]==unit and row["text"]==text and row["warnings"]==notes and
               read_ratio(row["displayed"])==physical and read_ratio(row["error"])==error and
               read_ratio(row["absolute_error"])==abs(error) and read_ratio(row["max_absolute_error"])==bound and
               row["approximate"] is bool(bound))
        maximum=max(maximum,bound)
        labels.append(text)
    return maximum,labels
