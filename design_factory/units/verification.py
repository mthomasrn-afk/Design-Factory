"""Receipt arithmetic and CSV bindings independent of the production formatter."""
import csv
from fractions import Fraction
from io import StringIO
import json
import re

from ..contracts import JobError

POWER={"length":1,"area":2,"volume":3,"angle":0}
BASE={"um":1,"mm":1000,"cm":10000,"m":1000000,"in":25400,"deg":1}
UNITS={"length":"um","area":"um2","volume":"um3","angle":"deg"}
RINT=re.compile(r"-?(?:0|[1-9][0-9]{0,79})")

def require(ok):
    if not ok:
        raise JobError("failed","DISPLAY_LEDGER_MISMATCH")

def fraction(row):
    require(type(row) is dict and set(row)=={"numerator","denominator"} and
            all(type(v) is str and RINT.fullmatch(v) for v in row.values()))
    n,d=int(row["numerator"]),int(row["denominator"])
    require(d>0)
    v=Fraction(n,d)
    require(str(v.numerator)==row["numerator"] and str(v.denominator)==row["denominator"])
    return v

def independent_views(profile,q):
    """Selection and step size without calling views(), convert() or display()."""
    if q=="angle":return [("_deg_display","deg",1,1,False,0)]
    exp=POWER[q]; tag="" if exp==1 else str(exp)
    mode=profile["mode"]
    out=[]
    if mode in ("inch-fraction","inch-decimal","dual-fraction","dual-decimal"):
        frac=q=="length" and mode in ("inch-fraction","dual-fraction")
        prec=profile["inch_decimal_places"]
        out.append(("_in"+tag+("_fraction" if frac else "_decimal"),"in"+tag,
                    25400**exp,profile["fraction_denominator"] if frac else 10**prec,frac,prec))
    if mode in ("metric","dual-fraction","dual-decimal"):
        unit=profile["metric_unit"]; prec=profile["metric_decimal_places"]
        out.append(("_"+unit+tag+"_display",unit+tag,BASE[unit]**exp,10**prec,False,prec))
    return out

def render_number(physical,quantity,unit,factor,ticks,den,frac,prec,error):
    v=Fraction(ticks,den)
    if frac:
        abs_v=abs(v)
        whole=abs_v.numerator//abs_v.denominator
        remainder=abs_v-whole
        raw=("-" if v<0 else "")+(" ".join(x for x in (str(whole) if whole else "",
            str(remainder) if remainder else "") if x) or "0")
    else:
        # Count is integral by construction. Place the decimal using its zero-padded digit sequence.
        digits=str(abs(ticks)).rjust(prec+1,"0")
        raw=("-" if ticks<0 else "")+(digits if not prec else digits[:-prec]+"."+digits[-prec:])
    labels=[]
    if physical and not ticks:
        labels.append("nonzero-before-rounding")
        mm=physical/Fraction(1000**POWER[quantity])
        if quantity=="length" and (mm*1000).denominator==1:
            a=str(abs(int(mm*1000))).rjust(4,"0")
            fallback=(("-" if mm<0 else "")+a[:-3]+"."+a[-3:]).rstrip("0").rstrip(".")+" mm"
        else:
            fallback=str(mm)+" "+UNITS[quantity].replace("um","mm")
        suffix=" (exact "+fallback+"; nonzero-before-rounding)"
    else:
        suffix=""
    if physical and 2*abs(error)>=abs(physical):
        labels.append("tight-display")
    return ("~" if error else "")+raw+" "+unit+suffix,labels

def display_proof(row,profile):
    q=row["quantity"]
    require(q in UNITS and row["source_unit"]==UNITS[q])
    spec=independent_views(profile,q)
    require(type(row["displays"]) is list and len(row["displays"])==len(spec))
    val=row["canonical"]
    symbol=type(val) is dict and set(val)=={"constant","pi"}
    if symbol:
        require(q in ("area","volume"))
        physical,b=fraction(val["constant"]),fraction(val["pi"])
        require(b!=0)
    else:
        physical,b=fraction(val),0
    highest=Fraction(0)
    for rec,(suffix,unit,factor,sub,frac,prec) in zip(row["displays"],spec):
        require(type(rec) is dict and set(rec)=={"suffix","unit","text","displayed","error","absolute_error","approximate","warnings"})
        require(rec["suffix"]==suffix and rec["unit"]==unit)
        if symbol:
            z=rec["displayed"]
            require(type(z) is dict and set(z)=={"constant","pi"} and
                    fraction(z["constant"])*factor==physical and fraction(z["pi"])*factor==b)
            target=f"{physical/factor} {'-' if b<0 else '+'} {abs(b)/factor}*pi {unit}"
            err=Fraction(0)
            notes=[]
        else:
            k=physical*sub/factor
            choices=(k.numerator//k.denominator,k.numerator//k.denominator+1)
            ticks=min(choices,key=lambda x:(abs(k-x),-abs(x)))
            shown=Fraction(ticks*factor,sub)
            err=shown-physical
            require(fraction(rec["displayed"])==shown)
            target,notes=render_number(physical,q,unit,factor,ticks,sub,frac,prec,err)
        require(rec["text"]==target and rec["warnings"]==notes and rec["approximate"] is bool(err) and
                fraction(rec["error"])==err and fraction(rec["absolute_error"])==abs(err))
        highest=max(highest,abs(err))
    return highest

def verify_table_inventory(data, docs, staged):
    """Check total row/field coverage, identities and metadata against sealed sources.

    Reuse the closed field registry, not the shop-document producer. Each
    required dimensional leaf must bind one independently checked ledger row.
    """
    from .shop_tables import (HEADERS, TABLE_MEASURES, V3_SCALARS, V5_SCALARS,
                              V5_VECTORS, VOLUMES)
    from .ingress import feature_fields
    from .ledger import pointer

    settings=data["profile"]
    records={r["path"]:r for r in data["records"] if not r["path"].startswith("/drawing/")}
    require(len(records)==sum(not r["path"].startswith("/drawing/") for r in data["records"]))
    def labels(path, quantity, source):
        require(path in records)
        row=records.pop(path)
        require(row["quantity"]==quantity and row["source_value"]==source)
        return [v["text"] for v in row["displays"]]
    def read(content):
        rows=csv.reader(StringIO(content.decode("utf-8"),newline=""),strict=True)
        header=next(rows,None)
        require(header is not None and len(header)==len(set(header)))
        body=list(rows)
        require(all(len(r)==len(header) for r in body))
        return header,body
    version=5 if "practical-fit" in staged else 3 if "joint-fit" in staged else 2 if "cutlist" in staged else 1
    for role,declared in HEADERS[version].items():
        require(role in staged and role+"-shop.csv" in docs)
        source_header,original=read(staged[role].read_bytes())
        require(source_header==list(declared))
        header,actual=read(docs[role+"-shop.csv"])
        measures=TABLE_MEASURES[version][role]
        columns={f:[f.removesuffix("_mm").removesuffix("_deg")+v[0]
                    for v in independent_views(settings,q)] for f,q in measures.items()}
        expected_header=[k for f in declared for k in columns.get(f,["edit_parameters_display_json" if f=="edit_parameters" else f])]
        require(header==expected_header and len(actual)==len(original))
        for i,(src,dst) in enumerate(zip(original,actual)):
            wanted=[]
            for f,value in zip(declared,src):
                path=pointer(pointer("/"+role,i),f)
                if f in measures:
                    q=measures[f]
                    wanted.extend(labels(path,q,value+(" mm" if q=="length" else " deg")) if value else [""]*len(columns[f]))
                elif f=="edit_parameters":
                    obj=json.loads(value)
                    for name,q in feature_fields(obj).items():
                        raw=obj[name]; sub=pointer(path,name)
                        obj[name]=[labels(pointer(sub,j),q,str(x)) for j,x in enumerate(raw)] if type(raw) is list else labels(sub,q,str(raw))
                    wanted.append(json.dumps(obj,sort_keys=True,separators=(",",":"),allow_nan=False))
                else:
                    wanted.append(value)
            require(dst==wanted)
    if version in (3,5):
        role="practical-fit" if version==5 else "joint-fit"
        fit=json.loads(staged[role].read_bytes())
        width=len(independent_views(settings,"length"))
        header,actual=read(docs["fit-shop.csv"])
        require(header==["record_type","record_id","joint_or_contact_kind","source_pointer","quantity",
                         "exact_canonical","canonical_unit","source_verdict","primary_display"]+
                        (["secondary_display"] if width==2 else []))
        expected={}
        claim=fit.get("claim","nominal fit; unchanged")
        def add(group,ident,kind,path,q,raw):
            source=json.dumps(raw,separators=(",",":")) if type(raw) is list else str(raw)
            shown=labels(path,q,source)
            require(path not in expected)
            expected[path]=[group,ident,kind,path,q,source,UNITS[q],claim,*shown,*([""]*(width-len(shown)))]
        def vector(group,ident,kind,path,raw,depth):
            if depth:
                require(type(raw) is list)
                for j,x in enumerate(raw):
                    vector(group,ident,kind,pointer(path,j),x,depth-1)
            else:
                add(group,ident,kind,path,"length",raw)
        for group,collection in (("joint","joints"),("pair","pairs")):
            for i,obj in enumerate(fit[collection]):
                base=pointer("/"+role+"/"+collection,i)
                ident=obj["joint_id"] if group=="joint" else "/".join(obj["component_ids" if version==5 else "part_ids"])
                kind=obj.get("kind","dado/rabbet") if group=="joint" else "assembly"
                scalars={k:"volume" for k in VOLUMES}
                vectors={}
                if group=="joint":
                    scalars.update({k:"length" for k in (V5_SCALARS if version==5 else V3_SCALARS)})
                    vectors={k:1 for k in V5_VECTORS} if version==5 else {"engagement_bounds_local_um":1}
                    if version==5:
                        vectors["engagement_bounds_um"]=2
                    for name,wall in obj.get("walls",{}).items():
                        for key,q in (("gap_um","length"),("contact_area_um2","area")):
                            add("wall",ident,name,pointer(pointer(pointer(base,"walls"),name),key),q,wall[key])
                    if version==5:
                        for j,contact in enumerate(obj["contact"]):
                            for key,q in (("gap_um","length"),("area_um2","area")):
                                add("contact",ident+"/"+contact["id"],contact["type"],
                                    pointer(pointer(base+"/contact",j),key),q,contact[key])
                elif version==5:
                    vectors={"raw_overlap_bounds_um":1}
                else:
                    scalars["finished_face_contact_area_um2"]="area"
                for key,q in scalars.items():
                    value=obj.get(key)
                    if value is not None and type(value) is not list:
                        add(group,ident,kind,pointer(base,key),q,value)
                for key,depth in vectors.items():
                    value=obj.get(key)
                    if type(value) is list:
                        vector(group,ident,kind,pointer(base,key),value,depth)
        require(len(actual)==len(expected) and len({r[3] for r in actual})==len(actual))
        require(all(row==expected.get(row[3]) for row in actual))
    require(not records)


def verify_ledger(data,docs,staged=None):
    require(type(data) is dict and set(data)=={"schema_version","profile","records","count","max_display_error"}
            and type(data["schema_version"]) is int and data["schema_version"]==1)
    rows=data["records"]
    require(type(rows) is list and type(data["count"]) is int and len(rows)==data["count"] and len(rows)<=4096)
    if "display-ledger.json" in docs:
        require(docs["display-ledger.json"]==(json.dumps(data,sort_keys=True,indent=2,ensure_ascii=True,allow_nan=False)+"\n").encode())
    if staged is not None:
        try:
            verify_table_inventory(data,docs,staged)
        except (KeyError,TypeError,ValueError,IndexError,ArithmeticError,csv.Error,OSError):
            require(False)
    report={k:Fraction(0) for k in UNITS}
    prior=""
    dircsv={name:list(csv.DictReader(StringIO(content.decode("utf-8"),newline=""),strict=True))
            for name,content in docs.items() if name.endswith(".csv")}
    def tokens(v,keys):
        for k in keys:
            v=v[int(k)] if type(v) is list else v[k]
        return v
    def measured(value,canonical):
        if type(value) is list:
            require(len(value)==3 and all(type(v) is str and RINT.fullmatch(v) for v in value))
            a,b,d=map(int,value)
            if b:
                require(set(canonical)=={"constant","pi"} and fraction(canonical["constant"])==a and
                        fraction(canonical["pi"])==Fraction(b,d))
            else:
                require(fraction(canonical)==a)
        else:
            require(fraction(canonical)==value)
    raw_tables={}
    raw_fits={}
    if staged is not None:
        for role in ("bom","cutlist","machining"):
            if role in staged:
                with staged[role].open("r",encoding="utf-8",newline="") as f:
                    raw_tables[role]=list(csv.DictReader(f,strict=True))
        raw_fits={r:json.loads(staged[r].read_bytes()) for r in ("joint-fit","practical-fit") if r in staged}
    fit={}
    for r in dircsv.get("fit-shop.csv",[]):
        key=r["source_pointer"]
        require(key not in fit)
        fit[key]=r
    traced_fit=set()
    for r in rows:
        require(type(r) is dict and set(r)=={"path","quantity","source_value","source_unit","canonical","displays"})
        path=r["path"]
        require(type(path) is str and len(path)<=512 and path.startswith("/") and prior<path and
                type(r["source_value"]) is str and len(r["source_value"])<=256)
        prior=path
        q=r["quantity"]
        value=display_proof(r,data["profile"])
        report[q]=max(value,report[q])
        parts=[s.replace("~1","/").replace("~0","~") for s in path[1:].split("/")]
        role=parts[0]
        labels=[x["text"] for x in r["displays"]]
        if role in ("bom","cutlist","machining"):
            leaf=parts[2]
            target=dircsv[role+"-shop.csv"][int(parts[1])]
            if leaf=="edit_parameters":
                v=json.loads(target["edit_parameters_display_json"])
                for segment in parts[3:]:
                    v=v[int(segment)] if type(v) is list else v[segment]
                require(v==labels)
                if role in raw_tables:
                    src=json.loads(raw_tables[role][int(parts[1])][leaf])
                    measured(Fraction(tokens(src,parts[3:])),r["canonical"])
            else:
                root=leaf.removesuffix("_mm").removesuffix("_deg")
                require([target[root+x["suffix"]] for x in r["displays"]]==labels)
                if role in raw_tables:
                    src=raw_tables[role][int(parts[1])][leaf]
                    measured(Fraction(src)*(1000 if q=="length" else 1),r["canonical"])
        elif role in ("practical-fit","joint-fit"):
            actual=fit.get(path)
            require(actual is not None and actual["quantity"]==q and actual["canonical_unit"]==r["source_unit"] and
                    actual["exact_canonical"]==r["source_value"])
            require([actual["primary_display"],*( [actual["secondary_display"]] if len(labels)==2 else [])]==labels)
            if role in raw_fits:
                src=tokens(raw_fits[role],parts[1:])
                measured(src if type(src) is list else Fraction(src),r["canonical"])
            traced_fit.add(path)
        elif role=="drawing":
            # A second pass over ordered labels, structural attributes and IDs is performed in shop_drawing.
            require(all(t.encode("utf-8") in docs["drawing-dimensions.csv"] for t in labels))
        else:
            require(False)
    require(set(fit)==traced_fit and type(data["max_display_error"]) is dict and set(data["max_display_error"])==set(UNITS))
    require(all(fraction(data["max_display_error"][k])==maxerr for k,maxerr in report.items()))


def verify_final_drawing(version, staged, model, data, docs):
    """Bind final bytes (not a producer's in-memory tree) to source and label plan."""
    from ..contracts import bounded
    from .shop_drawing import annotation_pairs, legend, mm, safe_svg, verify_derived

    try:
        raw=bounded(staged["drawing"],1<<20 if version in (3,5) else 65536)
        source=safe_svg(raw,version)
        actual=safe_svg(docs["drawing-shop.svg"],version)
        entries=list(csv.DictReader(StringIO(docs["drawing-dimensions.csv"].decode("utf-8"),newline=""),strict=True))
        values={r["path"]:r for r in data["records"] if r["path"].startswith("/drawing/")}
        index={e:i for i,e in enumerate(source.iter())}
        bounds={}
        canonical=[]
        i=0
        for node,context,template,fields in annotation_pairs(version,source,raw,model):
            callouts=[]
            for label,value in fields:
                i+=1
                name=f"D{i:04d}"
                source_path=f"/drawing/{context}/{label}"
                row=values.pop(source_path)
                require(fraction(row["canonical"])==value)
                text=[v["text"] for v in row["displays"]]
                exact=mm(value)+" mm"
                should=dict(callout_id=name,source_pointer=source_path,canonical=exact,
                            **{"length"+v["suffix"]:v["text"] for v in row["displays"]})
                require(entries[i-1]==should)
                canonical.append((name,source_path,exact,*text))
                callouts.append(name)
            bounds[index[node]]=template.format(*callouts)
        require(not values and i==len(entries) and i>0)
        verify_derived(source,actual,bounds)
        require(docs["drawing-legend.svg"]==legend(canonical,version==1))
    except (JobError,ValueError,OSError,IndexError,KeyError,TypeError):
        raise JobError("failed","MEASUREMENT_DRAWING_VERIFY") from None
