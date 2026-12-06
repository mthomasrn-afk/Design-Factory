"""Pure SVG supporting artifact production; no CAD dependency."""
if __package__:
    from .framing import preview_svg
else:
    from framing import preview_svg

def supporting_drawings(out,spec,geometry):
    w,d,t,l,h,i=(spec[k] for k in ("top_width","top_depth","top_thickness","leg_width","leg_height","inset"))
    overall=t+h
    drawing=f'''<svg xmlns="http://www.w3.org/2000/svg" width="{2*w+145}mm" height="{max(d,overall)+95}mm" viewBox="0 0 {2*w+145} {max(d,overall)+95}" data-width-mm="{w}" data-depth-mm="{d}" data-height-mm="{overall}" data-leg-width-mm="{l}" data-leg-height-mm="{h}" data-inset-mm="{i}">
<title>Orthographic elevations at 1:1 mm. Synthetic, not for fabrication.</title>
<g fill="none" stroke="#202936" stroke-width="1">
<rect x="25" y="32" width="{w}" height="{t}"/><rect x="{25+i}" y="{32+t}" width="{l}" height="{h}"/><rect x="{25+w-i-l}" y="{32+t}" width="{l}" height="{h}"/>
<rect x="{w+68}" y="32" width="{w}" height="{d}"/><path d="M25 20 h{w} M25 16 v8 M{25+w} 16 v8 M{w+68} 20 h{w} M{w+68} 16 v8 M{2*w+68} 16 v8 M{2*w+78} 32 v{d} M{2*w+74} 32 h8 M{2*w+74} {32+d} h8 M15 32 v{overall} M11 32 h8 M11 {32+overall} h8"/></g>
<g font-family="sans-serif" font-size="9"><text x="{25+w/2}" y="15">{w} mm</text><text x="{w+68+w/2}" y="15">{w} mm</text><text x="{2*w+84}" y="{30+d/2}">{d} mm</text><text x="22" y="{70+max(d,overall)}">Front height {overall} mm; leg {l} × {l} × {h} mm; inset {i} mm</text><text x="{w+68}" y="{47+d}">Plan</text></g></svg>'''
    (out/"drawing.svg").write_text(drawing+"\n",encoding="utf8")
    (out/"preview.svg").write_text(preview_svg(geometry,spec),encoding="utf8")
