"""Trusted FreeCAD worker for previously validated stock-assembly concepts."""
import sys

sys.path.insert(0, sys.argv[1])
import FreeCAD as App
import Part

# Keep worker names bound after FreeCAD initializes the embedded runtime.
import csv
from collections import Counter
from itertools import product
import json
import os
from pathlib import Path
import sys
import traceback
from xml.sax.saxutils import escape, quoteattr


DIMENSION_KEYS = ("stock_length_mm", "stock_width_mm", "stock_thickness_mm")
UNIT_FRAME = {"schema_version": 1, "unit": "mm", "coordinate_frame": "right-handed z-up"}
AXIS_VECTORS = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}
SVG = 'xmlns="http://www.w3.org/2000/svg"'


def integer(native):
    value = round(native)
    if abs(native - value) > 0.002:
        raise ValueError("unexpected nonintegral stock geometry")
    return value


def native_metadata(shape, part):
    if not shape.isValid() or len(shape.Solids) != 1:
        raise ValueError("stock board did not produce one valid solid")
    bb = shape.BoundBox
    bounds = [integer(getattr(bb, axis + end))
              for end in ("Min", "Max") for axis in "XYZ"]
    volume = round(shape.Volume)
    if abs(shape.Volume - volume) > max(0.002, volume * 1e-12):
        raise ValueError("unexpected nonintegral stock volume")
    return dict(part, bounds_mm=bounds, volume_mm3=volume)


def triangles(shape):
    vertices, faces = shape.tessellate(0.08)
    index, mapping = {}, []
    for point in vertices:
        xyz = tuple(float(round(value, 8)) or 0.0 for value in (point.x, point.y, point.z))
        mapping.append(index.setdefault(xyz, len(index)))
    return {"vertices": list(index), "triangles": [[mapping[i] for i in face] for face in faces]}


def write_json(path, rows):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(dict(UNIT_FRAME, parts=rows), stream, allow_nan=False, sort_keys=True,
                  separators=(",", ":"))
        stream.write("\n")


def write_csv(path, columns, rows):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)


def drawing_svg(rows):
    mins = [min(row["bounds_mm"][i] for row in rows) for i in range(3)]
    maxs = [max(row["bounds_mm"][i + 3] for row in rows) for i in range(3)]
    dx, dy, dz = [high - low for low, high in zip(mins, maxs)]
    # The two orthographic panels use exact millimetre geometry relative to
    # the assembly minimum. SVG y increases downward; +Z/+Y is displayed downward
    # and indicated explicitly rather than silently reflecting the coordinates.
    outer_w = max(680, 2 * dx + 120)
    passage = 44 + max(dy, dz)
    outer_h = passage + 42 + 18 * len(rows)
    panels = [f'<svg {SVG} data-unit="mm" viewBox="0 0 {outer_w} {outer_h}">',
              "<title>Stock assembly orthographic outline; not for fabrication</title>",
              '<text x="20" y="20">Front X/Z (+Z down)</text>',
              f'<text x="{dx + 80}" y="20">Top X/Y (+Y down)</text>']
    for view, vertical, tx in (("front", 2, 20), ("top", 1, dx + 80)):
        panels.append(f'<g transform="translate({tx} 34)" fill="none" stroke="#26384a" stroke-width="1">')
        for row in rows:
            bounds = row["bounds_mm"]
            panels.append(f'<rect data-part={quoteattr(row["part_id"])} data-view="{view}"'
                          f' x="{bounds[0] - mins[0]}" y="{bounds[vertical] - mins[vertical]}"'
                          f' width="{bounds[3] - bounds[0]}"'
                          f' height="{bounds[vertical + 3] - bounds[vertical]}"/>')
        panels.append("</g>")
    panels.append(f'<text data-overall="true" x="20" y="{passage + 12}">Overall: {dx} × {dy} × {dz} mm</text>')
    for i, row in enumerate(rows):
        dims = " × ".join(str(row[key]) for key in DIMENSION_KEYS)
        part_id = row["part_id"]
        panels.append(f'<text data-part={quoteattr(part_id)} x="20" y="{passage + 30 + 18 * i}">'
                      f'{escape(part_id)}: {dims} mm</text>')
    return "\n".join(panels + ["</svg>"]) + "\n"


def hull(points):
    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def half(sequence):
        chain = []
        for point in sequence:
            while len(chain) >= 2 and cross(chain[-2], chain[-1], point) <= 0:
                chain.pop()
            chain.append(point)
        return chain

    unique = sorted(set(points))
    return half(unique)[:-1] + half(reversed(unique))[:-1]


def preview_svg(rows):
    def project(x, y, z):
        return x - y, (x + y) / 2 - z

    polygons = []
    for row in rows:
        b = row["bounds_mm"]
        points = [project(x, y, z) for x, y, z in product(*[(b[i], b[i + 3]) for i in range(3)])]
        polygons.append((row["part_id"], hull(points)))
    all_points = [point for _, shape in polygons for point in shape]
    a, b = (min(p[0] for p in all_points), min(p[1] for p in all_points))
    w = max(p[0] for p in all_points) - a
    h = max(p[1] for p in all_points) - b
    scale = min(620 / w, 340 / h)
    tx, ty = 30 + (620 - w * scale) / 2, 30 + (340 - h * scale) / 2
    svg = [f'<svg {SVG} viewBox="0 0 680 420">',
           "<title>Stock assembly provisional preview; not for fabrication</title>",
           '<g fill="#7aa2bf" fill-opacity="0.45" stroke="#26384a" stroke-width="1">']
    for partid, points in polygons:
        values = " ".join(f"{tx + (x - a) * scale:.6f},{ty + (y - b) * scale:.6f}" for x, y in points)
        svg.append(f'<polygon data-part={quoteattr(partid)} points="{values}"/>')
    svg.extend(("</g>", '<text x="30" y="400">Provisional preview; not for fabrication</text>', "</svg>"))
    return "\n".join(svg) + "\n"


def main(out, concept):
    parts = sorted(concept["parts"], key=lambda row: row["part_id"])
    doc = App.newDocument("StockAssembly")
    rows, mesh, solids = [], [], []
    try:
        doc.Label = concept.get("assembly_label", concept["label"])
        boards = []
        for i, part in enumerate(parts, 1):
            box = doc.addObject("Part::Box", f"Board{i:03}")
            box.Label = part["part_id"]
            box.Length, box.Width, box.Height = (part[key] for key in DIMENSION_KEYS)
            basis = [App.Vector(*AXIS_VECTORS[axis]) for axis in part["axis_permutation"]]
            box.Placement = App.Placement(App.Vector(*part["position_mm"]),
                                          App.Rotation(*basis, "ZXY"))
            for prop, value in (("MaterialLabel", part["material_id"]),
                                ("GrainAxis", part["grain_axis"]),
                                ("AxisPermutation", ",".join(part["axis_permutation"]))):
                box.addProperty("App::PropertyString", prop, "Design")
                setattr(box, prop, value)
            boards.append(box)
        doc.recompute()
        for part, box in zip(parts, boards):
            shape = box.Shape
            row = native_metadata(shape, part)
            rows.append(row)
            mesh.append(dict(row, **triangles(shape)))
            solids.append(shape)
        doc.saveAs(str(out / "assembly.FCStd"))
        Part.Compound(solids).exportStep(str(out / "assembly.step"))
    finally:
        App.closeDocument(doc.Name)
    write_json(out / "parts.json", rows)
    write_json(out / "parts-mesh.json", mesh)
    columns = ("material_id", *DIMENSION_KEYS)
    counts = Counter(tuple(row[key] for key in columns) for row in rows)
    write_csv(out / "bom.csv", (*columns, "quantity"),
              ((*group, counts[group]) for group in sorted(counts)))
    cutlist = ("part_id", *columns, "grain_axis")
    write_csv(out / "cutlist.csv", cutlist, (tuple(row[key] for key in cutlist) for row in rows))
    (out / "drawing.svg").write_text(drawing_svg(rows), encoding="utf-8")
    (out / "preview.svg").write_text(preview_svg(rows), encoding="utf-8")
    print("FreeCAD stock producer", ".".join(part for part in App.Version()[:3] if part))


if __name__ == "__main__":
    try:
        main(Path(sys.argv[2]), json.loads(Path(sys.argv[3]).read_text(encoding="utf-8")))
    except Exception:
        os.write(2, traceback.format_exc().encode("utf-8"))
        raise
