"""Approved v7 planar mesh transport to the v8 visualizer."""
from fractions import Fraction
from math import ceil, floor

from .angled_oracle import bounds, quantity
from .joinery_scene import grid

OP = "blender.render-angled-woodworking-assembly"
TRACE = ("concept_sha256", "cad_manifest_sha256", "cad_task_sha256",
         "angled_parts_sha256", "angled_mesh_sha256", "angled_fit_sha256",
         "native_cad_sha256", "step_sha256")
POLICY = {"cad_authority": "FreeCAD", "proxy": "planar-quantized-not-dimensional",
          "max_quantization_um": 1, "max_transfer_um": 5}
STATES = ("assembled", "exploded")
CHECKS = tuple("angled-scene-" + x for x in (
    "lineage-verified", "exchange-geometry-certified", "upstream-native-step-assertions",
    "render-headers", "two-native-scenes-reopened", "identities-materials-features-and-lineage",
    "translation-units-topology-mesh-volume", "exploded-grid-separation",
    "camera-center-and-six-percent-frame", "studio-and-fixed-renderer",
    "two-rgb-pngs-independent-rerender", "scratch-camera-edit-and-explosion-inverse",
    "inputs-and-artifacts-immutable"))


def shift(values, delta):
    return [v + delta[i % 3] for i, v in enumerate(values)]


def box(points):
    return ([min(p[d] for p in points) for d in range(3)] +
            [max(p[d] for p in points) for d in range(3)])


def raw_box(part):
    """Outward envelope of a transformed raw rectangular blank, integer μm.

    Each axis-aligned interval is evaluated over the exact eight local
    corners. Computing each displaced-axis contribution independently is
    equivalent because the extremal choices of the three local coordinates
    are independent on each world axis.
    """
    ends = []
    for d in range(3):
        lo, hi = bounds(part["origin"][d])
        for k in range(3):
            a, b = bounds(part["axes"][k][d])
            u, v = bounds(part["size"][k])
            corners = (a*u, a*v, b*u, b*v)
            lo += min(0, *corners)
            hi += max(0, *corners)
        ends.append((floor(lo), ceil(hi)))
    return [e[0] for e in ends] + [e[1] for e in ends]


def catalog_for(plan, mesh, certificate):
    geom = {p["part_id"]: p for p in mesh["parts"]}
    catalog = {}
    for part in sorted(plan["parts"], key=lambda r: r["id"]):
        pid = part["id"]
        b = raw_box(part)
        mv = Fraction(*map(int, certificate["components"][pid]["mesh_volume_um3"]))
        catalog[pid] = dict(
            part_id=pid, material_id=part["material"], grain_axis=part["grain"],
            origin_um=[quantity(x) for x in part["origin"]],
            axes=[[quantity(x) for x in a] for a in part["axes"]],
            stock_size_um=[quantity(x) for x in part["size"]], stock_bounds_um=b,
            mesh_bounds_um=box(geom[pid]["vertices_um"]),
            pivot_um=[(b[k]+b[k+3])//2 for k in range(3)],
            cad_volume_um3=quantity(part["volume"]),
            mesh_volume_um3=f"{mv.numerator}/{mv.denominator}",
            feature_ids=[cut["id"] for cut in part["cuts"]],
        )
    return catalog


def placements(catalog, moves, state):
    return [dict(part_id=pid, displacement_um=(delta:=moves[pid] if state=="exploded" else [0,0,0]),
                 inverse_displacement_um=[-d for d in delta],
                 mesh_bounds_um=shift(row["mesh_bounds_um"],delta))
            for pid,row in catalog.items()]


def transport(plan, mesh, trace, certificate):
    catalog = catalog_for(plan,mesh,certificate)
    layout,moves = grid({pid:r["stock_bounds_um"] for pid,r in catalog.items()})
    return dict(trace=trace,layout=layout,parts=list(catalog.values()),
                mesh={"parts":sorted(mesh["parts"],key=lambda p:p["part_id"])},
                states={state:placements(catalog,moves,state) for state in STATES})
