"""Shop CSVs derived exclusively from authorized, independently verified CAD roles."""

import csv
from fractions import Fraction
import io
import json
import re

from ..contracts import JobError, unique
from .ledger import UNITS, pointer
from .numbers import views

STOCK_DIMS = ("stock_length_mm", "stock_width_mm", "stock_thickness_mm")
STOCK_BOM = ("material_id", *STOCK_DIMS, "quantity")
STOCK_CUT = ("part_id", "material_id", *STOCK_DIMS, "grain_axis")
PRACTICAL_DIMS = ("length_mm", "width_mm", "thickness_mm", "diameter_mm")
PRACTICAL_MACH = (
    "component_id", "feature_id", "pattern_id", "primitive_id", "feature_kind", "primitive_kind",
    "face", "datum", "u_mm", "v_mm", "width_mm", "height_mm", "diameter_mm", "pilot_diameter_mm",
    "mouth_diameter_mm", "depth_mm", "axial_start_mm", "recess_depth_mm", "included_angle_deg",
    "termination", "tool_id", "tool_kind", "tool_width_or_diameter_mm", "tool_max_depth_mm",
    "edit_parameters", "note",
)
JOINERY_MACH = ("part_id", "feature_id", "kind", "face", "run_axis", "cross_start_mm",
                "width_mm", "depth_mm", "tool_id", "tool_kind", "tool_cut_width_mm",
                "tool_max_depth_mm")
HEADERS = {
    1: {"bom": ("id", "quantity", "x_mm", "y_mm", "z_mm", "material")},
    2: {"bom": STOCK_BOM, "cutlist": STOCK_CUT},
    3: {"bom": STOCK_BOM, "cutlist": STOCK_CUT + ("axis_permutation",), "machining": JOINERY_MACH},
    5: {"bom": ("component_kind", "material_id", *PRACTICAL_DIMS, "quantity"),
        "cutlist": ("component_id", "component_kind", "material_id", *PRACTICAL_DIMS,
                    "grain_axis", "axis_permutation"),
        "machining": PRACTICAL_MACH},
}
TABLE_MEASURES = {
    1: {"bom": dict.fromkeys(("x_mm", "y_mm", "z_mm"), "length")},
    2: {k: dict.fromkeys(STOCK_DIMS, "length") for k in ("bom", "cutlist")},
    3: {**{k: dict.fromkeys(STOCK_DIMS, "length") for k in ("bom", "cutlist")},
        "machining": dict.fromkeys(("cross_start_mm", "width_mm", "depth_mm", "tool_cut_width_mm",
                                    "tool_max_depth_mm"), "length")},
    5: {**{k: dict.fromkeys(PRACTICAL_DIMS, "length") for k in ("bom", "cutlist")},
        "machining": {**dict.fromkeys(("u_mm", "v_mm", "width_mm", "height_mm", "diameter_mm",
                                      "pilot_diameter_mm", "mouth_diameter_mm", "depth_mm",
                                      "axial_start_mm", "recess_depth_mm", "tool_width_or_diameter_mm",
                                      "tool_max_depth_mm"), "length"), "included_angle_deg": "angle"}},
}
FIXED = re.compile(r"-?(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,3})?")
INTEGER = re.compile(r"-?(?:0|[1-9][0-9]{0,39})")
# The explicit field vectors below follow the accepted closed joint schemas.
V3_SCALARS = ("side_clearance_low_um", "side_clearance_high_um", "bottom_clearance_um",
             "engaged_run_um", "penetration_um", "run_overhang_low_um", "run_overhang_high_um")
V5_SCALARS = ("side_clearance_low_um", "side_clearance_high_um", "bottom_clearance_um",
              "tip_clearance_um", "gap_um")
V5_VECTORS = ("side_clearance_um", "radial_clearance_um", "tip_clearance_um", "engagement_um")
VOLUMES = ("finished_intersection_volume_um3", "raw_overlap_volume_um3")


def source_error():
    raise JobError("invalid_input", "MEASUREMENT_SOURCE_MISMATCH")


def text_cell(field):
    if (type(field) is not str or len(field) > 4096
            or any(ord(c) < 32 or ord(c) == 127 for c in field)
            or field.lstrip().startswith(("=", "+", "-", "@", "＝", "＋", "－", "＠"))):
        source_error()
    return field


def number(raw):
    if type(raw) is not str or FIXED.fullmatch(raw) is None:
        source_error()
    return Fraction(raw)


def integer(raw):
    if type(raw) is int:
        return raw
    if type(raw) is not str or INTEGER.fullmatch(raw) is None:
        source_error()
    return int(raw)


def symbolic(raw):
    # A zero pi term still passes through the numeric formatter (including precise zero).
    if type(raw) is not list or len(raw) != 3 or not all(type(x) is str for x in raw):
        source_error()
    a, b, den = map(integer, raw)
    if den <= 0:
        source_error()
    return (Fraction(a), Fraction(b, den)) if b else Fraction(a)


def encode(rows):
    target = io.StringIO(newline="")
    writer = csv.writer(target, lineterminator="\n")
    writer.writerows(rows)
    return target.getvalue().encode("utf-8")


def short_name(name):
    return name.removesuffix("_mm").removesuffix("_deg")


def formats(ledger, quantity):
    return views(ledger.profile, quantity)


def edited(raw, expected, base, ledger):
    from .ingress import feature_fields
    spec = json.loads(raw, object_pairs_hook=unique)
    if type(spec) is not dict or spec != expected or json.dumps(spec, sort_keys=True, separators=(",", ":")) != raw:
        source_error()
    fields = feature_fields(spec)
    out = {}
    for key, source in spec.items():
        if key not in fields:
            if type(source) is str:
                text_cell(source)
            out[key] = source
            continue
        path = pointer(base, key)
        quantity = fields[key]
        if type(source) is list:
            out[key] = [ledger.add(pointer(path, i), quantity, integer(value), str(value))
                        for i, value in enumerate(source)]
        else:
            out[key] = ledger.add(path, quantity, integer(source), str(source))
    return json.dumps(out, sort_keys=True, separators=(",", ":"), allow_nan=False)


def emit_table(version, role, location, model, ledger):
    header = HEADERS[version][role]
    kinds = TABLE_MEASURES[version][role]
    view_map = {k: formats(ledger, v) for k, v in kinds.items()}
    public_header = []
    for field in header:
        if field == "edit_parameters":
            public_header.append("edit_parameters_display_json")
        elif field in kinds:
            public_header.extend(short_name(field) + v["suffix"] for v in view_map[field])
        else:
            public_header.append(field)
    output = [public_header]
    sources = {}
    if "edit_parameters" in header:
        sources = {(ident, p["id"]): p["source"] for ident, item in model["plan"]["components"].items()
                   for p in item["cuts"]}
    with location.open("r", encoding="utf-8", newline="") as f:
        reader = csv.reader(f, strict=True)
        if next(reader, None) != list(header):
            source_error()
        for i, row in enumerate(reader):
            if len(row) != len(header) or i >= 1024:
                source_error()
            current = []
            for field, value in zip(header, row):
                path = pointer(pointer("/" + role, i), field)
                if field == "edit_parameters":
                    item = sources.get((row[0], row[3]))
                    current.append(edited(value, item, path, ledger))
                elif field not in kinds:
                    current.append(text_cell(value))
                elif value:
                    q = kinds[field]
                    v = number(value)
                    current.extend(ledger.add(path, q, v * (1000 if q == "length" else 1),
                                              value + (" mm" if q == "length" else " deg")))
                else:
                    current.extend([""] * len(view_map[field]))
            output.append(current)
    return encode(output)


def fit_cells(fit, version, ledger):
    """Yield stable rows from explicitly known fit branches, not field suffixes."""
    width = len(formats(ledger, "length"))
    rows = [["record_type", "record_id", "joint_or_contact_kind", "source_pointer", "quantity",
             "exact_canonical", "canonical_unit", "source_verdict", "primary_display"]
            + (["secondary_display"] if width == 2 else [])]
    claim = fit.get("claim", "nominal fit; unchanged")

    def emit(group, ident, kind, path, quantity, raw, is_symbolic=False):
        value = symbolic(raw) if is_symbolic else integer(raw)
        source = json.dumps(raw, separators=(",", ":")) if is_symbolic else str(raw)
        displays = ledger.add(path, quantity, value, source)
        rows.append([group, ident, kind, path, quantity, source, UNITS[quantity], claim,
                     *displays, *([""] * (width-len(displays)))])

    def walk(group, ident, kind, base, value):
        def scalar(key, quantity="length", is_symbolic=False):
            if key in value and value[key] is not None and type(value[key]) is not list:
                emit(group, ident, kind, pointer(base, key), quantity, value[key], is_symbolic)

        def vector(key, dimensions):
            if key not in value or value[key] is None or type(value[key]) is not list:
                return
            def at(f, p, d):
                if d:
                    if type(f) is not list:
                        source_error()
                    for i, item in enumerate(f):
                        at(item, pointer(p, i), d-1)
                else:
                    emit(group, ident, kind, p, "length", f)
            at(value[key], pointer(base, key), dimensions)

        if group == "joint":
            for key in V3_SCALARS if version == 3 else V5_SCALARS:
                scalar(key)
            if version == 3:
                vector("engagement_bounds_local_um", 1)
            else:
                for key in V5_VECTORS:
                    vector(key, 1)
                vector("engagement_bounds_um", 2)
            for name, wall in sorted(value.get("walls", {}).items()):
                p = pointer(pointer(base, "walls"), name)
                emit("wall", ident, name, pointer(p, "gap_um"), "length", wall["gap_um"])
                emit("wall", ident, name, pointer(p, "contact_area_um2"), "area", wall["contact_area_um2"])
            if version == 5:
                for i, contact in enumerate(value["contact"]):
                    p = pointer(pointer(base, "contact"), i)
                    ckind = text_cell(contact["type"])
                    record_id = ident + "/" + text_cell(contact["id"])
                    emit("contact", record_id, ckind, pointer(p, "gap_um"), "length", contact["gap_um"])
                    emit("contact", record_id, ckind, pointer(p, "area_um2"),
                         "area", contact["area_um2"], True)
        else:
            if version == 3:
                scalar("finished_face_contact_area_um2", "area")
            else:
                vector("raw_overlap_bounds_um", 1)
        for key in VOLUMES:
            scalar(key, "volume")

    prefix = "/joint-fit" if version == 3 else "/practical-fit"
    for i, joint in enumerate(fit["joints"]):
        walk("joint", text_cell(joint["joint_id"]), text_cell(joint.get("kind", "dado/rabbet")),
             pointer(prefix+"/joints", i), joint)
    for i, pair in enumerate(fit["pairs"]):
        ids = pair["part_ids" if version == 3 else "component_ids"]
        walk("pair", "/".join(text_cell(v) for v in ids), "assembly",
             pointer(prefix+"/pairs", i), pair)
    return encode(rows)


def tables(version, staged, model, ledger):
    try:
        result = {r+"-shop.csv": emit_table(version, r, staged[r], model, ledger) for r in HEADERS[version]}
        if version in (3, 5):
            result["fit-shop.csv"] = fit_cells(model["fit"], version, ledger)
        return result
    except (ValueError, csv.Error, TypeError, KeyError, OverflowError):
        source_error()
