"""Producer-only deterministic joinery exchange; never an acceptance oracle."""
from collections import Counter, defaultdict
import csv
from itertools import combinations, product
from math import prod

from .joinery_contract import BOM, CUTLIST, DIMS, FRAME, MACHINING, ROLES, SVG_TITLE


def board_cut(part, feature):
    """Local stock operation in L/W/T; full run along L or W."""
    length, width, thick = (part[k] for k in DIMS)
    span, start, depth = (feature[k] for k in ("width_um", "cross_start_um", "depth_um"))
    lower_t = 0 if feature["face"] == "t_min" else thick - depth
    if feature["run_axis"] == "l":
        return (0, start, lower_t), (length, start + span, lower_t + depth)
    return (start, 0, lower_t), (start + span, width, lower_t + depth)


def volume(box):
    low, high = box
    return prod(b - a for a, b in zip(low, high))


def intersect(first, second):
    low = tuple(max(x, y) for x, y in zip(first[0], second[0]))
    high = tuple(min(x, y) for x, y in zip(first[1], second[1]))
    return (low, high) if all(a < b for a, b in zip(low, high)) else None


def surface(stock, cuts):
    """Cartesian boundary planes, then mark cutter index spans and visit occupied cells."""
    axes = tuple(sorted({stock[0][i], stock[1][i]} |
                        {end[i] for cut in cuts for end in cut}) for i in range(3))
    index = [{p: j for j, p in enumerate(axis)} for axis in axes]
    empty = set()
    for low, high in cuts:
        span = tuple(range(index[i][low[i]], index[i][high[i]]) for i in range(3))
        empty.update(product(*span))
    shape = tuple(len(axis) - 1 for axis in axes)
    for at in product(*(range(n) for n in shape)):
        if at in empty:
            continue
        for i in range(3):
            j, k = (i + 1) % 3, (i + 2) % 3
            terms = (axes[j][at[j]], axes[j][at[j] + 1], axes[k][at[k]], axes[k][at[k] + 1])
            for sign in (-1, 1):
                neighbor = list(at)
                neighbor[i] += sign
                if 0 <= neighbor[i] < shape[i] and tuple(neighbor) not in empty:
                    continue
                yield i, axes[i][at[i] + (sign > 0)], sign, terms


def assembly_geometry(part):
    origin = part["position_um"]
    perm = tuple("xyz".index(a) for a in part["axis_permutation"])
    world_ix = tuple(perm.index(i) for i in range(3))

    def to_world(point):
        return tuple(origin[i] + point[world_ix[i]] for i in range(3))

    stock = (0, 0, 0), tuple(part[k] for k in DIMS)
    cuts = {f["feature_id"]: board_cut(part, f) for f in part["features"]}
    stock_world = tuple(map(to_world, stock))
    faces = []
    for i, plane, sign, (jmin, jmax, kmin, kmax) in surface(stock, cuts.values()):
        # The rotations are cyclic, so increasing local cyclic axes gives outward
        # positive-world orientation without an axis-reflection branch.
        ax = perm[i]
        j, k = (ax + 1) % 3, (ax + 2) % 3
        faces.append((ax, plane + origin[ax], sign,
                      (jmin + origin[j], jmax + origin[j], kmin + origin[k], kmax + origin[k])))
    return stock, cuts, stock_world, faces


def canonical_mesh(faces):
    vertices, oriented = set(), []
    for axis, plane, sign, (j_lo, j_hi, k_lo, k_hi) in faces:
        j, k = (axis + 1) % 3, (axis + 2) % 3
        quad = []
        for u, v in ((j_lo, k_lo), (j_hi, k_lo), (j_hi, k_hi), (j_lo, k_hi)):
            p = [None] * 3
            p[axis], p[j], p[k] = plane, u, v
            quad.append(tuple(p))
        if sign < 0:
            quad.reverse()
        offset = quad.index(min(quad))
        a, b, c, d = quad[offset:] + quad[:offset]
        oriented.extend(((a, b, c), (a, c, d)))
        vertices.update(quad)
    verts = sorted(vertices)
    lookup = {p: i for i, p in enumerate(verts)}

    def indices(tri):
        i = [lookup[v] for v in tri]
        at = i.index(min(i))
        return i[at:] + i[:at]

    return verts, sorted(indices(t) for t in oriented)


def faces_by_plane(faces):
    by_plane = defaultdict(list)
    for ax, p, sign, r in faces:
        by_plane[ax, p, sign].append(r)
    return by_plane


def face_contact(a, b):
    # Broad phase: no contact if separated strictly along one world dimension.
    alo, ahi, blo, bhi = *a["world"], *b["world"]
    if any(ahi[i] < blo[i] or bhi[i] < alo[i] for i in range(3)):
        return 0
    result = 0
    for (ax, plane, sign), rectangles in a["planes"].items():
        peer = b["planes"].get((ax, plane, -sign))
        if not peer:
            continue
        # Sweep over first in-plane axis, then clip second axis locally.
        peer = sorted(peer)
        for u0, u1, v0, v1 in rectangles:
            for p0, p1, q0, q1 in peer:
                if p0 >= u1:
                    break
                if p1 <= u0:
                    continue
                length = min(u1, p1) - max(u0, p0)
                width = min(v1, q1) - max(v0, q0)
                result += length * max(0, width)
    return result


def joined(j, shapes):
    h, g = (shapes[j[k]] for k in ("host_id", "guest_id"))
    hp = h["part"]
    f = next(x for x in hp["features"] if x["feature_id"] == j["feature_id"])
    local = h["cuts"][f["feature_id"]]
    world_engagement = intersect(h["world"], g["world"])
    if world_engagement is None:
        raise ValueError("validated joint missing raw overlap")
    base = hp["position_um"]
    axes = tuple("xyz".index(name) for name in hp["axis_permutation"])

    def in_host(x):
        return tuple(x[i] - base[i] for i in axes)

    g_lo, g_hi = map(in_host, g["world"])
    e_lo, e_hi = map(in_host, world_engagement)
    r = 0 if f["run_axis"] == "l" else 1
    c = 1 - r
    engage_run = e_hi[r] - e_lo[r]
    thick = e_hi[2] - e_lo[2]
    present = (f["kind"] != "rabbet" or local[0][c] != 0,
               f["kind"] != "rabbet" or local[1][c] != h["stock"][1][c], True)
    gaps = tuple(j[k] for k in ("side_clearance_low_um", "side_clearance_high_um", "bottom_clearance_um"))
    patch = (engage_run * thick, engage_run * thick, engage_run * (e_hi[c] - e_lo[c]))
    return dict(j, engagement_bounds_local_um=e_lo + e_hi, penetration_um=thick,
                engaged_run_um=engage_run, run_overhang_low_um=max(0, -g_lo[r]),
                run_overhang_high_um=max(0, g_hi[r] - h["stock"][1][r]),
                raw_overlap_volume_um3=str(volume(world_engagement)),
                finished_intersection_volume_um3="0",
                walls={key: dict(present=wall, gap_um=gap,
                                 contact_area_um2=area if wall and gap == 0 else 0)
                       for key, wall, gap, area in zip(("low", "high", "bottom"), present, gaps, patch)})


def mm(value):
    # No float formatting: every approved value is an exact multiple of 10 um.
    sign = "-" if value < 0 else ""
    whole, frac = divmod(abs(value) // 10, 100)
    return f"{sign}{whole}.{frac:02}"


def drawing_svg(parts):
    lane = max(450000, max(p[DIMS[0]] for p in parts)) + 45000
    y = 60000
    body = [f"<title>{SVG_TITLE}</title>",
            f'<text x="20.00" y="24.00">{SVG_TITLE}</text>']
    for part in parts:
        pid = part["part_id"]
        l, w, t = (part[k] for k in DIMS)
        body.append(f'<text data-part="{pid}" x="20.00" y="{mm(y-26000)}">'
                    f'{pid}: stock {mm(l)} x {mm(w)} x {mm(t)} mm; grain {part["grain_axis"]}</text>')
        count = 0
        for face, x in (("t_min", 20000), ("t_max", 20000+lane)):
            fs = [f for f in part["features"] if f["face"] == face]
            count = max(count, len(fs))
            body += [f'<g data-part="{pid}" data-face="{face}" transform="translate({mm(x)} {mm(y)})">',
                     f'<text x="0.00" y="-9.00">{face}: datum (0,0); +L right; +W down</text>',
                     f'<rect data-stock="blank" x="0.00" y="0.00" width="{mm(l)}" height="{mm(w)}"'
                     ' fill="none" stroke="#26384a"/>']
            for fi, f in enumerate(fs):
                fid = f["feature_id"]
                s, width, d = (f[k] for k in ("cross_start_um", "width_um", "depth_um"))
                if f["run_axis"] == "l":
                    xywh = 0, s, l, width
                else:
                    xywh = s, 0, width, w
                rect = " ".join(f'{key}="{mm(value)}"' for key, value in zip(("x","y","width","height"),xywh))
                body += [f'<rect data-feature="{fid}" {rect} fill="#b7d4e4" stroke="#26384a"/>',
                         f'<text data-feature="{fid}" x="0.00" y="{mm(w+15000+16000*fi)}">'
                         f'{fid}: start {mm(s)} mm; width {mm(width)} mm; depth {mm(d)} mm</text>']
            body.append("</g>")
        y += w + 80000 + 16000 * count
    root = (f'<svg xmlns="http://www.w3.org/2000/svg" data-unit="mm" '
            f'viewBox="0 0 {mm(2*lane+20000)} {mm(y+30000)}">')
    return "\n".join([root, *body, "</svg>"]) + "\n"


def emit(out, concept, concept_digest):
    import json

    def file(role):
        return out / ROLES[role][0]

    header = dict(schema_version=1, unit="um", coordinate_frame=FRAME, concept_sha256=concept_digest)

    def write_json(role, **data):
        with file(role).open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(dict(header, **data), stream, allow_nan=False, sort_keys=True, separators=(",", ":"))
            stream.write("\n")

    def write_csv(role, fields, rows):
        with file(role).open("x", encoding="utf-8", newline="\n") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(fields)
            writer.writerows(rows)

    parts = sorted((dict(p, features=sorted(p["features"],key=lambda f:f["feature_id"]))
                    for p in concept["parts"]), key=lambda p:p["part_id"])
    tools = {t["tool_id"]: t for t in sorted(concept["tools"], key=lambda t:t["tool_id"])}
    shapes, metadata, mesh, bom, cutlist, machining = {}, [], [], Counter(), [], []
    for part in parts:
        pid = part["part_id"]
        raw, cuts, world, faces = assembly_geometry(part)
        verts, triangles = canonical_mesh(faces)
        shapes[pid] = dict(part=part, stock=raw, cuts=cuts, world=world, planes=faces_by_plane(faces))
        stock_volume = volume(raw)
        removed = sum(map(volume, cuts.values()))
        extents = tuple(zip(*verts))
        finished_bounds = [min(axis) for axis in extents] + [max(axis) for axis in extents]
        rows = []
        for f in part["features"]:
            low, high = box = cuts[f["feature_id"]]
            rows.append(dict(f, local_cut_bounds_um=low+high, removed_volume_um3=str(volume(box))))
            tool = tools[f["tool_id"]]
            machining.append((pid, f["feature_id"], f["kind"], f["face"], f["run_axis"],
                *(mm(f[k]) for k in ("cross_start_um","width_um","depth_um")), f["tool_id"],
                tool["kind"], mm(tool["cut_width_um"]), mm(tool["max_depth_um"])))
        metadata.append(dict(part, features=rows, stock_bounds_um=world[0]+world[1],
                            finished_bounds_um=finished_bounds, stock_volume_um3=str(stock_volume),
                            removed_volume_um3=str(removed), finished_volume_um3=str(stock_volume-removed)))
        mesh.append(dict(part_id=pid, vertices_um=verts, triangles=triangles))
        stock_key = part["material_id"], *(part[k] for k in DIMS)
        bom[stock_key] += 1
        cutlist.append((pid, stock_key[0], *(mm(x) for x in stock_key[1:]),
                        part["grain_axis"], "".join(part["axis_permutation"])))
    pairs = []
    for a, b in combinations(shapes, 2):
        left, right = shapes[a], shapes[b]
        overlap = intersect(left["world"],right["world"])
        pairs.append(dict(part_ids=[a,b], raw_overlap_volume_um3=str(volume(overlap)) if overlap else "0",
                          finished_intersection_volume_um3="0",
                          finished_face_contact_area_um2=face_contact(left,right)))
    joints = [joined(j,shapes) for j in sorted(concept["joints"],key=lambda j:j["joint_id"])]
    write_json("joinery-parts", parts=metadata, tools=list(tools.values()))
    write_json("joinery-mesh", parts=mesh)
    write_json("joint-fit", joints=joints, pairs=pairs)
    write_csv("bom", BOM, [(mat,*(mm(x) for x in dim),bom[(mat,*dim)]) for mat,*dim in sorted(bom)])
    write_csv("cutlist", CUTLIST, cutlist)
    write_csv("machining", MACHINING, machining)
    with file("drawing").open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(drawing_svg(parts))
