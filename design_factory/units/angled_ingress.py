"""Additive measurement v2 field inventory, exclusively for canonical CAD v7."""
from .ingress import length, reject, roster, slots

OP = "freecad.build-angled-woodworking-assembly"
GRID = 10
LIMIT = 4096000
FRAME = {
    "member_width_um": length(5000,200000), "thickness_um": length(5000,100000),
    "origin_um": length(0,LIMIT,vector=3),
}
STOCK = {**dict.fromkeys(("stock_length_um","stock_width_um","stock_thickness_um"),length(5000,LIMIT)),
         "position_um": length(0,LIMIT,vector=3)}
ENDS = dict.fromkeys(("at_zero_um","at_max_um"),length(0,LIMIT))
DOVETAIL = {
    **dict.fromkeys(("width_um","tail_thickness_um","pin_thickness_um","root_width_um"),length(5000,LIMIT)),
    **dict.fromkeys(("tail_body_length_um","pin_body_length_um"),length(20000,LIMIT)),
    "end_margin_um": length(3000,LIMIT), "clearance_um": length(0,500),
    "origin_um": length(0,LIMIT,vector=3)
}
VERTEX = length(-LIMIT,LIMIT,vector=2)


def dimensional_slots(concept):
    """Enumerate only authoritative length leaves; nonlengths never coerced."""
    root = ("specification",)
    spec = concept.get("specification")
    kind = concept.get("kind")
    if type(spec) is not dict:
        reject("INVALID_MEASUREMENT_REQUEST",root)
    if kind == "polygon_frame":
        yield from slots(spec,FRAME,root)
        form = spec.get("form")
        if form == "regular":
            yield from slots(spec,{"outer_side_um":length(20000,LIMIT)},root)
        elif form == "explicit_convex":
            vertices = spec.get("vertices_um")
            path = root+("vertices_um",)
            if type(vertices) is not list or not 3<=len(vertices)<=12:
                reject("INVALID_MEASUREMENT_REQUEST",path)
            for i, xy in enumerate(vertices):
                if type(xy) is not list or len(xy)!=2:
                    reject("INVALID_MEASUREMENT_REQUEST",path+(i,))
                yield from ((path+(i,j),VERTEX,v) for j,v in enumerate(xy))
        else:
            reject("INVALID_MEASUREMENT_REQUEST",root+("form",))
    elif kind == "straight_stock":
        for loc, part in roster(spec,"parts",root,16):
            yield from slots(part,STOCK,loc)
            ends = part.get("ends")
            if type(ends) is not dict or set(ends)!={"min","max"}:
                reject("INVALID_MEASUREMENT_REQUEST",loc+("ends",))
            for end in ("min","max"):
                yield from slots(ends[end],ENDS,loc+("ends",end))
    elif kind == "through_dovetail":
        yield from slots(spec,DOVETAIL,root)
    else:
        reject("INVALID_MEASUREMENT_REQUEST",("kind",))
