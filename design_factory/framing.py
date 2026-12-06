"""Bounded orthographic framing and SVG preview for the table demonstrator.

All calculations are in the caller's units. Camera scale is horizontal span
for a landscape frame with square pixels (Blender's orthographic convention).
"""
import math


def dot(a, b):
    return sum(x*y for x,y in zip(a,b))


def cross(a,b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def unit(v):
    n=math.sqrt(dot(v,v))
    return tuple(x/n for x in v)


def frame(points, width=480, height=360, margin=.06):
    """Fit all critical points with equal minimum screen-space margins."""
    points=list(points)
    if not points or width<height or not 0<margin<.5 or any(
            len(p)!=3 or not all(map(math.isfinite,p)) for p in points):
        raise ValueError("invalid framing input")
    back=unit((1.58,-2.25,1.44))
    right=unit(cross((0,0,1),back))
    up=cross(back,right)
    axes=(right,up,back)
    projected=[tuple(dot(p,a) for a in axes) for p in points]
    lo=[min(p[i] for p in projected) for i in range(3)]
    hi=[max(p[i] for p in projected) for i in range(3)]
    mid=[(a+b)/2 for a,b in zip(lo,hi)]
    target=tuple(sum(mid[j]*axes[j][i] for j in range(3)) for i in range(3))
    scale=max(hi[0]-lo[0],(hi[1]-lo[1])*width/height)/(1-2*margin)
    if scale<=0:
        raise ValueError("degenerate framing input")
    distance=max(scale,hi[2]-lo[2])*3
    camera=tuple(x+distance*d for x,d in zip(target,back))
    return {"target":target,"camera":camera,"right":right,"up":up,"back":back,"scale":scale}


def box_vertices(origin, dims):
    x,y,z=origin
    w,d,h=dims
    return [(x,y,z),(x+w,y,z),(x+w,y+d,z),(x,y+d,z),
            (x,y,z+h),(x+w,y,z+h),(x+w,y+d,z+h),(x,y+d,z+h)]


def preview_svg(geometry, spec):
    """Actual orthographic box faces, fitted above a separate caption."""
    vertices=[(name,box_vertices(origin,dims)) for name,dims,origin,_ in geometry]
    width,height=520,270
    view=frame([p for _,box in vertices for p in box],width,height)
    scale=width/view["scale"]
    def screen(p):
        v=tuple(x-y for x,y in zip(p,view["target"]))
        return (width/2+scale*dot(v,view["right"]),height/2-scale*dot(v,view["up"]))
    # The positive X, negative Y and positive Z faces face this camera.
    faces=((1,2,6,5),(0,1,5,4),(4,5,6,7))
    paints=("#9b6338","#b7804e","#deb279")
    rows=[]
    for name,box in vertices:
        for indices,paint in zip(faces,paints):
            face=[box[i] for i in indices]
            depth=sum(dot(p,view["back"]) for p in face)/4
            coords=" ".join(f"{x:.3f},{y:.3f}" for x,y in map(screen,face))
            rows.append((depth,f'<polygon data-part="{name}" points="{coords}" fill="{paint}" stroke="#724524" stroke-width="1"/>'))
    body="\n".join(row for _,row in sorted(rows))
    w,d,h=spec["top_width"],spec["top_depth"],spec["leg_height"]+spec["top_thickness"]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 520 320">\n'
            f'<title>Synthetic table dimensions preview</title>\n{body}\n'
            f'<text x="35" y="298" font-family="sans-serif" font-size="14">{w} × {d} × {h} mm · synthetic only</text>\n</svg>\n')
