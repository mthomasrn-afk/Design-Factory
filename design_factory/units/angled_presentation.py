"""Source-bound v2 shop documents. Inputs are immutable and CAD-free here."""
from dataclasses import dataclass
from fractions import Fraction
from io import StringIO
import csv
import html
import json
import re
import xml.etree.ElementTree as ET

from ..contracts import JobError, bounded, json_load, sha
from .angled_values import UNITS, bounds, demand, format_values, proof, read_ratio
from .ingress import canonical, pointer
from .numbers import ratio, views
from .source import _passive_svg
from .verification import independent_views

ROLES={"angled-parts":"angled-parts.json","angled-mesh":"angled-mesh.json","angled-fit":"angled-fit.json",
       "bom":"bom.csv","cutlist":"cutlist.csv","machining":"machining.csv","drawing":"drawing.svg"}
CAPS={**dict.fromkeys(ROLES,1<<20),"angled-mesh":4<<20,"concept":64<<10,"cad-manifest":2<<20}
TABLES=("bom","cutlist","machining")
SOURCE_HEADERS={
    "bom": "part_id material_id grain_axis quantity raw_length_um raw_width_um raw_thickness_um".split(),
    "cutlist": ("part_id material_id grain_axis raw_length_um raw_width_um raw_thickness_um "
        "outside_length_um inside_length_um finished_x_um finished_y_um finished_z_um finished_volume_um3").split(),
    "machining": ("part_id feature_id stage family end reference_face retained_side tool_access at_zero_um "
        "at_max_um long_point_um short_point_um angle_deg root_width_um tip_width_um pitch_um clearance_um "
        "slope_numerator slope_denominator").split(),
}
SOURCE="MEASUREMENT_SOURCE_MISMATCH"
RECORD_LIMIT=4096
DOC_FILES={"bom-shop.csv","cutlist-shop.csv","machining-shop.csv","fit-shop.csv","drawing-shop.svg",
           "drawing-dimensions.csv","drawing-legend.svg","display-ledger.json"}
FIT_HEAD=["source_pointer","quantity","canonical_unit","canonical","metadata","primary_display"]
DRAW_HEAD=["callout","source_pointer","quantity","canonical_unit","primary_display"]
REF=re.compile(r"(?:part:[a-z][a-z0-9_-]{0,31}|feature:[a-z][a-z0-9_-]{0,31}:[a-z][a-z0-9_-]{0,31})")
SVG_ALLOWED={k:set(v.split()) for k,v in {
    "svg":"viewBox width height data-unit","title":"","desc":"",
    "g":"stroke stroke-width fill fill-opacity opacity font-size font-family transform data-part data-feature data-view",
    "path":"d stroke stroke-width fill data-part data-feature data-view",
    "rect":"x y width height rx ry stroke stroke-width fill data-part data-feature data-view",
    "line":"x1 y1 x2 y2 stroke stroke-width fill data-part data-feature",
    "polyline":"points stroke stroke-width fill data-part data-feature",
    "polygon":"points stroke stroke-width fill data-ref data-part data-feature data-view",
    "text":"x y stroke fill font-size font-family data-ref data-part data-feature data-view",
}.items()}


def _declared(ok):
    demand(ok,"invalid_input",SOURCE)


def json_cell(obj):
    return json.dumps(obj,ensure_ascii=True,sort_keys=True,separators=(",",":"),allow_nan=False)


def _csv(content):
    stream=csv.reader(StringIO(content.decode("utf-8"),newline=""),strict=True)
    heads=next(stream,None)
    demand(type(heads) is list and len(heads)==len(set(heads)) and 0<len(heads)<=80)
    result=[]
    for row in stream:
        demand(len(result)<RECORD_LIMIT and len(row)==len(heads))
        result.append(row)
    return heads,result


def _ctable(head, rows):
    buffer=StringIO(newline="")
    writer=csv.writer(buffer,lineterminator="\n")
    writer.writerow(head)
    writer.writerows(rows)
    return buffer.getvalue().encode()


def _qty(field):
    for suffix,name in (("_um2","area"),("_um3","volume"),("_deg","angle"),("_um","length")):
        if field.endswith(suffix):
            return name
    return None


def _name(field):
    return field.rsplit("_",1)[0]


def _token(row, quantity):
    # Every physical datum is stored as a canonical exact/interval wire value.
    # Legacy CSV literals are intentionally not admitted onto the new interface.
    if not row:
        return None
    doc=json.loads(row)
    demand(json_cell(doc)==row)
    return _source_value(doc,quantity)


def _source_value(doc,quantity):
    def convert(r):
        demand(type(r) is dict and set(r)=={"numerator","denominator"} and
               type(r["numerator"]) is int and type(r["denominator"]) is int)
        q={k:str(v) for k,v in r.items()}
        read_ratio(q)
        return q
    demand(type(doc) is dict)
    if "lo" in doc:
        demand(set(doc)=={"lo","hi","source","method"} and doc["method"]=="outward-rational-24")
        out={**doc,"lo":convert(doc["lo"]),"hi":convert(doc["hi"])}
    else:
        out=convert(doc)
    bounds(out,quantity)
    return out


def _dimensions(field,obj,path,depth=0):
    """Closed dimensional leaves in a validated source artifact.

    Suffixes are used only on the exact validated v7 role schemas; unknown
    fields are rejected in the source boundary, never interpreted here.
    """
    demand(depth<=24)
    q=_qty(field) or ("length" if field in {"outer","inner"} and "seams" in path else None)
    if q and type(obj) is dict:
        if set(obj)=={"numerator","denominator"} or set(obj)=={"lo","hi","method","source"}:
            yield path,q,_source_value(obj,q),None
            return
    if type(obj) is dict and set(obj)=={"numerator","denominator"}:
        demand(type(obj["numerator"]) is int and type(obj["denominator"]) is int)
        read_ratio({k:str(v) for k,v in obj.items()})
        yield path,None,None,obj
    elif type(obj) is dict:
        if not obj:
            yield path,None,None,{}
        for k,v in sorted(obj.items()):
            yield from _dimensions(k,v,(*path,k),depth+1)
    elif type(obj) is list:
        if not obj:
            yield path,None,None,[]
        for i,v in enumerate(obj):
            yield from _dimensions(field,v,(*path,i),depth+1)
    elif q and type(obj) is int:
        wire=ratio(obj)
        bounds(wire,q)
        yield path,q,wire,None
    else:
        # Preserve categorical fit metadata rather than conflating it with units.
        demand(type(obj) in (str,int,bool,type(None)))
        yield path,None,None,obj


@dataclass
class Validated:
    plan: dict
    tables: dict
    fit: dict
    drawing: bytes
    refs: tuple


def _model_roster(plan, tables):
    """Independent source row scope: start from parts/features, not the producer."""
    part_ids=[p["id"] for p in plan["parts"]]
    cuts=[(p["id"],c["id"]) for p in plan["parts"] for c in p["features"]]
    demand(len(part_ids)==len(set(part_ids)) and len(cuts)==len(set(cuts)))
    for role,(heads,rows) in tables.items():
        demand(heads==SOURCE_HEADERS[role])
        pid=heads.index("part_id")
        if role=="machining":
            demand("feature_id" in heads)
            fid=heads.index("feature_id")
            keys=[(r[pid],r[fid]) for r in rows]
            demand(keys==cuts)
        else:
            keys=[r[pid] for r in rows]
            demand(keys==part_ids)
    return set(part_ids),set(cuts)


def _reference_tables(plan,tables):
    """Independent nominal source dimensions, row identities and metadata."""
    from ..angled_oracle import bounds as enclosure_of, quantity
    lookup={p["id"]:p for p in plan["parts"]}
    def width(p,j):
        # Compute over the independently defined cells. Propagate exact
        # rational endpoint products without intermediate decimal rounding.
        def product(x,y):
            v=[a*b for a in x for b in y]
            return min(v),max(v)
        def summed(seq):
            seq=list(seq)
            return sum(x[0] for x in seq),sum(x[1] for x in seq)
        intervals=[]
        ax=[enclosure_of(x[j]) for x in p["axes"]]
        for c in p["stages"][-1]:
            p0=enclosure_of(c["start"])
            p1=summed([p0,enclosure_of(c["depth"])])
            other=sorted(set(range(3))-{c["axis"]})
            for point in c["profile"]:
                flat=[product(ax[i],enclosure_of(x)) for i,x in zip(other,point)]
                for height in (p0,p1):
                    terms=[enclosure_of(p["origin"][j]),*flat,product(ax[c["axis"]],height)]
                    intervals.append(summed(terms))
        return (max(lo for lo,_ in intervals)-min(hi for _,hi in intervals),
                max(hi for _,hi in intervals)-min(lo for lo,_ in intervals))
    for role,(heads,rows) in tables.items():
        for row in rows:
            actual=dict(zip(heads,row))
            p=lookup[actual["part_id"]]
            expected={"part_id":p["id"]}
            identity=p["id"]
            if role=="machining":
                f=next(f for f in p["features"] if f["id"]==actual["feature_id"])
                orders=[c["id"] for c in p["cuts"]]
                identity+=":"+f["id"]
                expected.update(feature_id=f["id"],stage=orders.index(f["id"])+1 if f["id"] in orders else 0,
                                family=f["kind"],end={"min-end":"min","max-end":"max"}.get(f["id"],"through"),
                                reference_face=f["reference_face"],retained_side=f.get("retained_side","outside-cutter"),
                                tool_access="not_assessed")
                for k in heads[8:17]:
                    if k in f:
                        expected[k]=f[k]
                if "slope" in f:
                    # Independently derive the two cutter widths from its actual
                    # local polygon, rather than trusting feature display metadata.
                    cut=next(c for c in p["cuts"] if c["id"]==f["id"])
                    profile=cut["profile"]
                    xs=sorted({x for x,_ in profile})
                    demand(len(xs)==2)
                    def across(x):
                        ys=[y for u,y in profile if u==x]
                        demand(len(ys)==2)
                        return max(ys)-min(ys)
                    expected.update(root_width_um=across(xs[0]),tip_width_um=across(xs[1]),
                                    slope_numerator=f["slope"].numerator,slope_denominator=f["slope"].denominator,
                                    angle_deg=f["geometric_angle_deg"])
            else:
                expected.update(material_id=p["material"],grain_axis=p["grain"],
                    **dict(zip(("raw_length_um","raw_width_um","raw_thickness_um"),p["size"])))
                if role=="bom":
                    expected["quantity"]=1
                else:
                    expected["finished_volume_um3"]=p["volume"]
                    for j,axis in enumerate("xyz"):
                        expected[f"finished_{axis}_um"]=width(p,j)
                    for k,s in (("outside_length_um","outer_edge_um"),("inside_length_um","inner_edge_um")):
                        if s in p["dimensions"]:
                            expected[k]=p["dimensions"][s]
            for field in heads:
                if field not in expected:
                    demand(not actual[field])
                elif not _qty(field):
                    demand(actual[field]==str(expected[field]))
                else:
                    observed=_token(actual[field],_qty(field))
                    pointer_for_value=f"/{role}/{identity}/{field}"
                    if field.startswith("finished_") and field.endswith("_um"):
                        lo,hi,iv=bounds(observed,_qty(field))
                        wl,wh=expected[field]
                        demand(lo<=wl<=wh<=hi and wl-lo+hi-wh<=Fraction(1,10**20))
                        if iv:
                            demand(observed["source"]==pointer_for_value)
                    else:
                        q=quantity(expected[field])
                        if "lo" in q:
                            q["source"]=pointer_for_value
                        demand(observed==_source_value(q,_qty(field)))



def validate_source(staged,ids,approved_concept,approved_manifest):
    from ..angled_emit import build_documents
    from ..angled_oracle import derive
    from .. import angled_wire
    _declared(set(staged)==set(ids)==set(CAPS) and len(set(staged.values()))==len(CAPS))
    _declared(all(staged[r].name==name for r,name in ROLES.items()))
    _declared(all(sha(staged[r],cap)==ids[r] for r,cap in CAPS.items()))
    manifest,_=angled_wire.approved_manifest(staged,ids,approved_concept,approved_manifest)
    try:
        concept=json_load(staged["concept"],CAPS["concept"])
        plan=derive(concept)
        expected=build_documents(concept,plan)
        actual={r:bounded(staged[r],CAPS[r]) for r in ROLES}
        _declared(actual["drawing"]==expected["drawing"])
        _verify_exchange(actual,staged,concept,plan,approved_concept,manifest)
        tables={r:_csv(actual[r]) for r in TABLES}
        part_ids,cuts=_model_roster(plan,tables)
        _reference_tables(plan,tables)
        shape=_passive_svg(actual["drawing"],SVG_ALLOWED)
        ref_nodes={}
        for node in shape.iter():
            ref=node.attrib.get("data-ref")
            if ref is not None:
                label=node.text if node.tag.endswith("}text") else ref
                demand(type(label) is str)
                if ref not in ref_nodes or label!=ref:
                    ref_nodes[ref]=label
        # A source callout must refer to a real part/feature, be uniquely
        # located and have stable passive text. Reused references are allowed.
        for ref,label in ref_nodes.items():
            demand(REF.fullmatch(ref) and type(label) is str and 0<len(label)<=192)
            role,*keys=ref.split(":")
            demand(keys[0] in part_ids if role=="part" else tuple(keys) in cuts)
        expected_refs={"part:"+p for p in part_ids}|{f"feature:{p}:{c}" for p,c in cuts}
        demand(set(ref_nodes)==expected_refs)
        fit=json.loads(actual["angled-fit"])
        demand(type(fit) is dict)
        return Validated(plan,tables,fit,actual["drawing"],tuple(ref_nodes.items()))
    except (JobError,csv.Error,ET.ParseError,UnicodeError,TypeError,KeyError,ValueError,ArithmeticError,OSError) as e:
        raise JobError("invalid_input",SOURCE) from e


def _verify_exchange(actual,staged,concept,plan,approved_concept,manifest):
    from ..angled_emit import exchange
    from ..angled_mesh import certify
    from ..angled_wire import assess_native
    expected=exchange(concept,plan,approved_concept)
    _declared(set(expected)=={"angled-fit","angled-parts"} and all(actual[k]==v for k,v in expected.items()))
    parsed=json_load(staged["angled-mesh"],CAPS["angled-mesh"])
    certify(parsed,plan,approved_concept)
    assess_native(manifest["measurements"],plan,parsed,source=True)


def _views(quantity,settings):
    if quantity=="angle":
        return ["_deg_display"]
    return [r["suffix"] for r in views(settings,quantity)]


def _vfields(settings, role, header, row, n):
    for col,value in zip(header,row):
        quantity=_qty(col)
        if not quantity:
            yield col,None,None,value,None
            continue
        canonical_value=_token(value,quantity)
        yield col,quantity,canonical_value,None,pointer((role,n,col))


def _columns(settings,head):
    return [name for col in head for name in (
        [_name(col)+s for s in _views(_qty(col),settings)] if _qty(col) else [col])]


def _width(settings):
    return 2 if settings["mode"].startswith("dual-") else 1


def _drawing_items(model):
    """Resolve SVG symbol origins to sealed source dimensions."""
    tables=model.tables
    indexes={}
    for role in TABLES:
        header,rows=tables[role]
        i=header.index("part_id")
        j=header.index("feature_id") if role=="machining" else None
        for k,row in enumerate(rows):
            key=f"feature:{row[i]}:{row[j]}" if j is not None else f"part:{row[i]}"
            indexes.setdefault(key,[]).append((role,k,row))
    for key,label in model.refs:
        matches=indexes.get(key,[])
        demand(matches)
        for role,k,row in matches:
            header=tables[role][0]
            for name,value in zip(header,row):
                quantity=_qty(name)
                if quantity and value:
                    path=pointer((role,k,name))
                    yield key,label,pointer(("drawing",key,label,role,k,name)),path,quantity,_token(value,quantity)


def _legend(rows,width):
    # Separately generate a passive symbol-to-value sheet. Never edit the
    # original geometry/viewBox, even to make a long label fit.
    lines=[]
    for ref,source,q,unit,*vals in rows:
        text=" | ".join([ref,source,*[v for v in vals if v]])
        lines.append(html.escape(text,quote=False))
    items=[f'<text x="12" y="{38+17*i}">{line}</text>' for i,line in enumerate(lines)]
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1400 '
            f'{max(55,50+17*len(items))}"><title>Nominal dimension callout legend</title>'
            '<g font-size="12" font-family="sans-serif">'+''.join(items)+'</g></svg>\n').encode()


def _receipt(path,kind,v,src,shown):
    return dict(path=path,quantity=kind,source_unit=UNITS[kind],source_pointer=src,canonical=v,displays=shown)


def render(model,settings):
    docs={}
    records={}
    errors=dict.fromkeys(UNITS,Fraction())
    def record(path,q,v,src=None):
        demand(path not in records and len(records)<RECORD_LIMIT)
        shown=format_values(v,q,settings)
        records[path]=_receipt(path,q,v,src or path,shown)
        errors[q]=max(errors[q],*(read_ratio(x["max_absolute_error"]) for x in shown))
        return [x["text"] for x in shown]
    for role,(header,rows) in model.tables.items():
        prepared=[]
        for i,row in enumerate(rows):
            converted=[]
            for col,q,v,metadata,path in _vfields(settings,role,header,row,i):
                converted.extend([metadata] if q is None else record(path,q,v) if v else [""]*len(_views(q,settings)))
            prepared.append(converted)
        docs[role+"-shop.csv"]=_ctable(_columns(settings,header),prepared)
    width=_width(settings)
    extra=["secondary_display"] if width==2 else []
    def pad(vals):
        return vals+[""]*(width-len(vals))
    fit_rows=[]
    for parts,q,v,metadata in _dimensions("",model.fit,("angled-fit",)):
        path=pointer(parts)
        if q:
            fit_rows.append([path,q,UNITS[q],json_cell(v),"",*pad(record(path,q,v))])
        else:
            fit_rows.append([path,"","","",json_cell(metadata),*pad([])])
    docs["fit-shop.csv"]=_ctable(FIT_HEAD+extra,fit_rows)
    drawing_rows=[]
    for key,label,path,src,q,v in _drawing_items(model):
        drawing_rows.append([label,src,q,UNITS[q],*pad(record(path,q,v,src))])
    docs["drawing-dimensions.csv"]=_ctable(DRAW_HEAD+extra,drawing_rows)
    docs["drawing-legend.svg"]=_legend(drawing_rows,width)
    docs["drawing-shop.svg"]=model.drawing
    ledger=dict(schema_version=2,profile=settings,records=[records[k] for k in sorted(records)],
                count=len(records),max_display_error={k:ratio(v) for k,v in errors.items()})
    docs["display-ledger.json"]=canonical(ledger)
    return docs,ledger


def verify_outputs(data,docs,staged,model,settings):
    """Replay a sealed canonical source's entire inventory; reject coherent omissions."""
    try:
        demand(set(docs)==DOC_FILES and docs["display-ledger.json"]==canonical(data))
        demand(type(data) is dict and set(data)=={"schema_version","profile","records","count","max_display_error"}
               and type(data["schema_version"]) is int and data["schema_version"]==2 and data["profile"]==settings)
        rows=data["records"]
        demand(type(rows) is list and type(data["count"]) is int and len(rows)==data["count"]<=RECORD_LIMIT)
        paths=[r["path"] for r in rows]
        demand(paths==sorted(set(paths)))
        remaining=dict(zip(paths,rows))
        maxima=dict.fromkeys(UNITS,Fraction())
        width=_width(settings)
        suffix=["secondary_display"] if width==2 else []
        def displays(path,q,v,src):
            demand(path in remaining)
            r=remaining.pop(path)
            demand(type(r) is dict and set(r)=={"path","quantity","source_unit","source_pointer","canonical","displays"} and
                   r["path"]==path and r["quantity"]==q and r["source_unit"]==UNITS[q] and
                   r["source_pointer"]==src and r["canonical"]==v)
            hi,labels=proof(v,q,settings,r["displays"])
            maxima[q]=max(maxima[q],hi)
            return labels
        # Reopen source tables independently; do not count from candidate documents.
        source_tables={k:_csv(bounded(staged[k],CAPS[k])) for k in TABLES}
        demand(source_tables==model.tables)
        _model_roster(model.plan,source_tables)
        for role,(sheads,srows) in source_tables.items():
            keys={}
            for col in sheads:
                q=_qty(col)
                if q=="angle":
                    keys[col]=[_name(col)+"_deg_display"]
                elif q:
                    keys[col]=[_name(col)+v[0] for v in independent_views(settings,q)]
                else:
                    keys[col]=[col]
            heads,values=_csv(docs[role+"-shop.csv"])
            demand(heads==[k for col in sheads for k in keys[col]] and len(values)==len(srows))
            for i,(source,dst) in enumerate(zip(srows,values)):
                target=[]
                for j,col in enumerate(sheads):
                    q=_qty(col)
                    if not q:
                        target.append(source[j])
                    elif source[j]:
                        path=pointer((role,i,col))
                        target.extend(displays(path,q,_token(source[j],q),path))
                    else:
                        target.extend([""]*len(keys[col]))
                demand(target==dst)
        source_fit=json_load(staged["angled-fit"],CAPS["angled-fit"])
        demand(source_fit==model.fit)
        heads,fit=_csv(docs["fit-shop.csv"])
        demand(heads==FIT_HEAD+suffix)
        expected_fit={}
        for path,q,v,metadata in _dimensions("",source_fit,("angled-fit",)):
            key=pointer(path)
            if q:
                vals=displays(key,q,v,key)
                expected_fit[key]=[key,q,UNITS[q],json_cell(v),"",*vals,*([""]*(width-len(vals)))]
            else:
                expected_fit[key]=[key,"","","",json_cell(metadata),*([""]*width)]
        demand(len(fit)==len(expected_fit) and len({r[0] for r in fit})==len(fit)
               and all(r==expected_fit[r[0]] for r in fit))
        # Original SVG geometry and labels are exact bytes, no rounded reconstruction.
        demand(docs["drawing-shop.svg"]==model.drawing==bounded(staged["drawing"],CAPS["drawing"]))
        head,draw=_csv(docs["drawing-dimensions.csv"])
        expected=[]
        for _,label,path,src,q,v in _drawing_items(model):
            vals=displays(path,q,v,src)
            expected.append([label,src,q,UNITS[q],*vals,*([""]*(width-len(vals)))])
        demand(head==DRAW_HEAD+suffix and draw==expected and docs["drawing-legend.svg"]==_legend(expected,width))
        demand(not remaining and data["max_display_error"]=={k:ratio(v) for k,v in maxima.items()})
    except (KeyError,TypeError,ValueError,IndexError,ArithmeticError,OSError,csv.Error) as e:
        raise JobError("failed","DISPLAY_LEDGER_MISMATCH") from e
    return dict(count=data["count"],max_display_error=data["max_display_error"])


def present(staged,ids,settings,approved_concept,approved_manifest):
    model=validate_source(staged,ids,approved_concept,approved_manifest)
    docs,ledger=render(model,settings)
    return docs,verify_outputs(ledger,docs,staged,model,settings)
