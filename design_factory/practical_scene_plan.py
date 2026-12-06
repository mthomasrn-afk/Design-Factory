"""V6 display metadata: FreeCAD dimensional truth and a distinct faceted proxy."""
from .joinery_scene import grid

OP = "blender.render-practical-joinery-assembly"
TRACE = ("concept_sha256", "cad_manifest_sha256", "cad_task_sha256",
         "practical_parts_sha256", "practical_mesh_sha256", "practical_fit_sha256",
         "native_cad_sha256", "step_sha256")
POLICY = {"cad_authority": "FreeCAD", "proxy": "faceted-not-dimensional",
          "max_chord_um": 50, "max_transfer_um": 5}
STATES = ("assembled", "exploded")
CHECKS = tuple("practical-scene-" + x for x in (
    "lineage-verified", "exchange-geometry-certified", "upstream-native-step-assertions",
    "render-headers", "two-native-scenes-reopened", "identities-materials-features-and-lineage",
    "translation-units-topology-mesh-volume", "exploded-grid-separation",
    "camera-center-and-six-percent-frame", "studio-and-fixed-renderer",
    "two-rgb-pngs-independent-rerender", "scratch-camera-edit-and-explosion-inverse",
    "inputs-and-artifacts-immutable"))


def shift(values, delta):
    return [v + delta[i % 3] for i, v in enumerate(values)]


def bounds(points):
    return ([min(p[d] for p in points) for d in range(3)] +
            [max(p[d] for p in points) for d in range(3)])


def catalog_for(plan, mesh, certificate):
    """Derive records solely from trusted canonical geometry and its certificate."""
    components = plan["components"]
    geom = {c["part_id"]: c for c in mesh["parts"]}
    records = {}
    for pid in sorted(components):
        component = components[pid]
        source = component["row"]
        is_pin = component["kind"] == "pin"
        b = component["stock_bounds_um"]
        proof = certificate["components"][pid]
        records[pid] = dict(
            part_id=pid, kind=component["kind"], material_id=source["material_id"],
            original_position_um=source["start_center_um"] if is_pin else source["position_um"],
            axis_permutation=None if is_pin else source["axis_permutation"],
            grain_axis=None if is_pin else source["grain_axis"],
            stock_bounds_um=b, finished_bounds_um=component["finished_bounds_um"],
            mesh_bounds_um=bounds(geom[pid]["vertices_um"]),
            pivot_um=[(b[k] + b[k+3]) // 2 for k in range(3)],
            stock_volume=component["stock_volume"], volume=component["volume"],
            cuts=component["cuts"], joint_ids=component["joint_ids"],
            pin=source if is_pin else None,
            cad_volume_interval_um3=proof["cad_volume_um3"],
            mesh_volume_um3="/".join(proof["mesh_volume_um3"]),
            mesh_deviation_um=proof["max_deviation_um"],
            mesh_allowed_volume_difference_um3=proof["allowed_volume_difference_um3"],
        )
    return records


def placements(catalog, moves, state):
    items = []
    for row in catalog.values():
        pid = row["part_id"]
        delta = moves[pid] if state == "exploded" else [0, 0, 0]
        items.append(dict(part_id=pid, position_um=shift(row["original_position_um"], delta),
                          displacement_um=delta, inverse_displacement_um=[-d for d in delta],
                          finished_bounds_um=shift(row["finished_bounds_um"], delta),
                          mesh_bounds_um=shift(row["mesh_bounds_um"], delta)))
    return items


def transport(plan, mesh, trace, certificate):
    records = catalog_for(plan, mesh, certificate)
    layout, moves = grid({pid: row["stock_bounds_um"] for pid, row in records.items()})
    # No patch data is needed to make the Blender mesh; the CLI and independent
    # verifier each bind the actual full upstream file and recompute its certificate.
    visual_mesh = {"parts": [{k: row[k] for k in ("part_id", "vertices_um", "triangles")}
                             for row in sorted(mesh["parts"], key=lambda x: x["part_id"])]}
    return dict(trace=trace, layout=layout, parts=list(records.values()), mesh=visual_mesh,
                states={s: placements(records, moves, s) for s in STATES})
