"""Bounded tessellation of actual planar FreeCAD faces, not mesh-derived CAD."""
import json
from collections import Counter
from math import floor, isfinite

MAX_VERTICES = 4096
MAX_TRIANGLES = 16384
DEFLECTION_MM = .015


def quantize(point):
    v = [float(x) * 1000 for x in point]
    if not all(isfinite(x) and -.001 <= x <= 4096000.001 for x in v):
        raise ValueError("native mesh vertex outside world bounds")
    q = tuple(floor(x + .5) for x in v)
    # Squared Euclidean quantization distance from actual native triangle.
    if sum((x - y) ** 2 for x, y in zip(v, q)) > 1:
        raise ValueError("native mesh quantization exceeds 1 um")
    return q


def extract(shapes, plan):
    if set(shapes) != {p["id"] for p in plan["parts"]}:
        raise ValueError("native mesh part inventory")
    parts = []
    used_vertices = used_triangles = 0
    for pid, shape in sorted(shapes.items()):
        triangles = set()
        points = set()
        edges = Counter()
        for face in shape.Faces:
            if type(face.Surface).__name__ != "Plane":
                raise ValueError("native mesh surface is not planar")
            raw, facets = face.tessellate(DEFLECTION_MM)
            coords = [quantize(v) for v in raw]
            u0, u1, v0, v1 = face.ParameterRange
            outward = face.normalAt((u0 + u1) / 2, (v0 + v1) / 2)
            for ai, bi, ci in facets:
                a, b, c = (raw[i] for i in (ai, bi, ci))
                direction = (b - a).cross(c - a).dot(outward)
                if not isfinite(direction) or direction == 0:
                    raise ValueError("native tessellation is degenerate")
                inds = (ai, bi, ci) if direction > 0 else (ai, ci, bi)
                tri = tuple(coords[i] for i in inds)
                if len(set(tri)) != 3:
                    raise ValueError("quantization collapsed native triangle")
                a, b, c = tri
                ab, ac = [tuple(p[i] - a[i] for i in range(3)) for p in (b, c)]
                n = tuple(ab[(i + 1) % 3] * ac[(i + 2) % 3] -
                          ab[(i + 2) % 3] * ac[(i + 1) % 3] for i in range(3))
                if not any(n) or sum(x * y for x, y in zip(n, outward)) <= 0:
                    raise ValueError("quantization collapsed or inverted native triangle")
                k = tri.index(min(tri))
                tri = tri[k:] + tri[:k]
                if tri in triangles or (tri[0], tri[2], tri[1]) in triangles:
                    raise ValueError("duplicate native mesh triangle")
                triangles.add(tri)
                points.update(tri)
                for p, q in zip(tri, tri[1:] + tri[:1]):
                    edges[p, q] += 1
                if used_vertices + len(points) > MAX_VERTICES or used_triangles + len(triangles) > MAX_TRIANGLES:
                    raise ValueError("bounded native mesh inventory exceeded")
        if not triangles or any(count != 1 or edges[q, p] != 1 for (p, q), count in edges.items()):
            raise ValueError("native tessellation is not closed with opposite winding")
        used_vertices += len(points)
        used_triangles += len(triangles)
        vertices = sorted(points)
        lookup = {point: i for i, point in enumerate(vertices)}
        parts.append(dict(part_id=pid, vertices_um=vertices,
                          triangles=[tuple(lookup[p] for p in tri) for tri in sorted(triangles)]))
    return parts


def emit(shapes, plan, approved):
    raw = (json.dumps(dict(schema_version=1, unit="um", coordinate_frame="right-handed z-up",
                           concept_sha256=approved, parts=extract(shapes, plan)),
                      sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()
    if len(raw) > 4 << 20:
        raise ValueError("native mesh transport exceeds 4 MiB")
    return raw
