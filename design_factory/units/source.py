"""Verify the exact accepted metric CAD lineage before deriving shop documents.

Native CAD and STEP are never opened by this pure-Python boundary. Their
identities and upstream verification results are approved assertions. Every
required supplied nonnative CAD artifact is independently checked below.
"""
from __future__ import annotations

from copy import deepcopy
import math
import re
import xml.etree.ElementTree as ET

from .. import (contracts, framing, joinery_adapter, joinery_contract, joinery_oracle,
                oracle, practical_emit, practical_oracle, practical_verify_schedules,
                practical_wire, stock_contract, stock_oracle)
from ..joinery_scene import basename, digest, numeric, successful_process

OPS = {1: "freecad.build-table", 2: stock_contract.OP,
       3: joinery_contract.OP, 5: practical_wire.CAD_OP}
_KIB = 1 << 10
_MIB = 1 << 20
_LEGACY_MEDIA = {"native-cad": "application/x-freecad", "step": "model/step",
                 "bom": "text/csv", "cutlist": "text/csv", "drawing": "image/svg+xml",
                 "preview": "image/svg+xml", "mesh": "application/json",
                 "parts": "application/json", "parts-mesh": "application/json"}
_ARTIFACTS = {1: {r: (p, _LEGACY_MEDIA[r], None if r == "preview" else "mm")
                  for r, p in contracts.CAD.items()},
              2: {r: (p, _LEGACY_MEDIA[r], None if r == "preview" else "mm")
                  for r, p in stock_contract.DESCRIPTOR.assets.items()},
              3: joinery_contract.ROLES, 5: practical_wire.V5_ROLES}
ROLES = {k: {r: path for r, (path, _, _) in roles.items()
             if r not in {"native-cad", "step", "mesh"}}
         for k, roles in _ARTIFACTS.items()}
CAPS = {k: {"concept": 64 * _KIB, "cad-manifest": 2 * _MIB,
            **{r: (4 * _MIB if r in {"practical-mesh", "joinery-mesh"} else
                   _MIB if k in (3, 5) or r == "parts-mesh" else 64 * _KIB)
               for r in roles}}
        for k, roles in ROLES.items()}
MANIFEST = "cad-result.json"
_MISMATCH = "MEASUREMENT_LINEAGE_MISMATCH"
_SOURCE = "MEASUREMENT_SOURCE_MISMATCH"
_TABLE_CHECKS = ("bom-consistent", "drawing-consistent", "preview-framing",
                 "mesh-bounds-topology-volume", "native-reopened", "step-reopened",
                 "five-valid-solids", "dimensions-volume-placement", "top-plus-7mm-recomputed",
                 "edited-native-reopened", "edited-step-reopened")
_STOCK_CHECKS = ("stock-metadata", "stock-mesh-closed-volume", "stock-bom", "stock-cutlist",
                 "stock-drawing", "stock-preview", "stock-native-reopened", "stock-step-reopened",
                 "stock-native-parametric-ids", "stock-native-orientation-dimensions-material-grain",
                 "stock-valid-boxes", "stock-step-one-to-one-geometric-match")
_STOCK_EDIT_TAIL = ("stock-edited-native-reopened", "stock-edited-step-reopened",
                    "stock-other-parts-unchanged")
_STOCK_SHELF = "stock-shelf-z-reposition-recomputed-and-reopened"
_NS = "{http://www.w3.org/2000/svg}"
_V1_DRAW_ATTR = {
    "svg": {"width", "height", "viewBox", "data-width-mm", "data-depth-mm", "data-height-mm",
            "data-leg-width-mm", "data-leg-height-mm", "data-inset-mm"},
    "title": set(), "g": {"fill", "stroke", "stroke-width", "font-size", "font-family"},
    "rect": {"x", "y", "width", "height"}, "path": {"d"}, "text": {"x", "y"},
}
_V2_ATTR = {tag: set(keys) for tag, keys in {
    "svg": ("viewBox", "data-unit"), "title": (),
    "g": ("transform", "fill", "stroke", "stroke-width", "fill-opacity"),
    "rect": ("data-part", "data-view", "x", "y", "width", "height"),
    "text": ("x", "y", "data-overall", "data-part"), "polygon": ("data-part", "points"),
}.items()}
_V1_VIEW_ATTR = {
    "svg": {"viewBox"}, "title": set(), "polygon": {"data-part", "points", "fill", "stroke", "stroke-width"},
    "text": {"x", "y", "font-size", "font-family"},
}


def _link(ok):
    contracts.require(ok, _MISMATCH)


def _src(ok):
    contracts.require(ok, _SOURCE)


def _passive_svg(raw, attrs):
    """Admission before a legacy verifier's XML parser sees the document."""
    decoded = raw.decode("utf-8")
    _src(not any(s in decoded for s in ("<!", "<?", "&", "\x00")))
    tree = ET.fromstring(decoded)
    _src(tree.tag == _NS + "svg")
    todo = [(tree, 1)]
    count = 0
    while todo:
        item, depth = todo.pop()
        count += 1
        _src(depth <= 32 and count <= 8192)
        tag = item.tag.removeprefix(_NS)
        _src(item.tag == _NS + tag and tag in attrs and set(item.attrib) <= attrs[tag] and
             not any(re.search(r"url[ \t\r\n]*\(", w, re.I) for w in item.attrib.values()))
        todo.extend((child, depth + 1) for child in item)
    return tree


def _legacy_volumes(actual, expected, *, table):
    _link(type(actual) is dict and set(actual) == {"native", "step"})
    for branch in actual.values():
        _link(type(branch) is dict and set(branch) == set(expected))
        for part_id, (bounds, volume) in expected.items():
            row = branch[part_id]
            if table:
                _link(type(row) is list and len(row) == 2)
                got, gvol = row
            else:
                _link(type(row) is dict and set(row) == {"bounds_mm", "volume_mm3"})
                got, gvol = row["bounds_mm"], row["volume_mm3"]
            _link(type(got) is list and len(got) == 6 and
                  all(numeric(a, b-oracle.XYZ_TOL, b+oracle.XYZ_TOL) for a, b in zip(got, bounds)) and
                  numeric(gvol, 0, 8192**3) and
                  math.isclose(gvol, volume, rel_tol=oracle.REL_VOL, abs_tol=oracle.ABS_VOL))


def _table_volumes(model):
    return {name: (b, math.prod(b[i+3]-b[i] for i in range(3))) for name, (b, _) in model.items()}


def _stock_volumes(rows):
    return {r["part_id"]: (r["bounds_mm"], r["volume_mm3"]) for r in rows}


def _table_assertions(m, spec, plan, pin):
    _link(type(m) is dict and set(m) == {"tool_version", "before", "after", "checks"} and
          m["tool_version"] == pin and m["checks"] == list(_TABLE_CHECKS[4:]))
    _legacy_volumes(m["before"], _table_volumes(plan), table=True)
    _legacy_volumes(m["after"], _table_volumes(oracle.expect(spec, 7)), table=True)


def _stock_assertions(m, spec, plan, checks, pin):
    _link(type(m) is dict and set(m) == {"tool_version", "before", "controlled_edit",
                                       "shelf_reposition", "checks"} and
          m["tool_version"] == pin and m["checks"] == checks[6:])
    _legacy_volumes(m["before"], _stock_volumes(plan), table=False)
    for key in ("controlled_edit", "shelf_reposition"):
        edit = m[key]
        if key == "shelf_reposition" and edit is None:
            _link(_STOCK_SHELF not in checks)
            continue
        _link(type(edit) is dict and set(edit) == {"part_id", "field", "axis", "delta_mm", "after"})
        pid, field, axis, delta = (edit[k] for k in ("part_id", "field", "axis", "delta_mm"))
        _link(type(pid) is str and type(axis) is int and 0 <= axis < 3 and type(delta) is int and delta in (-1, 1))
        edited = deepcopy(spec)
        matches = [p for p in edited["parts"] if p["part_id"] == pid]
        _link(len(matches) == 1)
        if key == "shelf_reposition":
            _link(_STOCK_SHELF in checks and pid.lower() == "shelf" and field == "position_mm" and axis == 2)
        if field == "position_mm":
            if key == "controlled_edit":
                _link(checks[12] == "stock-unit-reposition-recomputed")
            matches[0]["position_mm"][axis] += delta
        else:
            _link(key == "controlled_edit" and checks[12] == "stock-single-dimension-recomputed" and
                  field == stock_contract.DIMS[axis] and delta == -1)
            matches[0][field] += delta
        _legacy_volumes(edit["after"], _stock_volumes(stock_oracle.expected(stock_contract.validate(edited))),
                        table=False)


def _manifest(version, staged, identities, concept_digest):
    doc = contracts.json_load(staged["cad-manifest"], CAPS[version]["cad-manifest"])
    keys = set(practical_wire.ENVELOPE)
    if version < 3:
        keys.remove("task_sha256")  # v1/v2 cannot assert a task-file digest.
    _link(type(doc) is dict and set(doc) == keys)
    # v1 still admits its original pinned Ubuntu FreeCAD 0.19.2 producer;
    # this does not extend current campaign native qualification to that pin.
    pin = doc["tool_version"]
    allowed_pin = (practical_wire.CAD_PIN, "0.19.2") if version == 1 else (practical_wire.CAD_PIN,)
    _link(type(doc["schema_version"]) is int and doc["schema_version"] == version and
          basename(doc["task_id"]) and doc["operation"] == OPS[version] and
          doc["status"] == "success" and doc["code"] == "OK" and
          doc["concept_sha256"] == concept_digest and pin in allowed_pin and
          (version < 3 or digest(doc["task_sha256"])))
    proc = doc["processes"]
    _link(type(proc) is list and len(proc) == 2 and all(successful_process(p) for p in proc))
    checks = doc["checks"]
    if version == 2:
        _link(type(checks) is list and len(checks) in (16, 17) and checks[:12] == list(_STOCK_CHECKS) and
              checks[12] in ("stock-single-dimension-recomputed", "stock-unit-reposition-recomputed") and
              checks[13:16] == list(_STOCK_EDIT_TAIL) and (len(checks) == 16 or checks[16] == _STOCK_SHELF))
    else:
        wanted = _TABLE_CHECKS if version == 1 else joinery_contract.CHECKS if version == 3 else practical_wire.CAD_CHECKS
        _link(checks == list(wanted))
    ins = doc["inputs"]
    _link(type(ins) is list and len(ins) == 1)
    row = ins[0]
    _link(type(row) is dict and set(row) == {"role", "path", "sha256", "size"} and row["role"] == "concept" and
          basename(row["path"]) and type(row["size"]) is int and
          (row["sha256"], row["size"]) == identities["concept"])
    artifacts = _ARTIFACTS[version]
    rows = doc["artifacts"]
    _link(type(rows) is list and len(rows) == len(artifacts))
    by_role = {}
    for row in rows:
        _link(type(row) is dict and set(row) == {"role", "path", "sha256", "size", "media_type", "unit"})
        r = row["role"]
        _link(type(r) is str and r in artifacts and r not in by_role and
              (row["path"], row["media_type"], row["unit"]) == artifacts[r] and digest(row["sha256"]) and
              type(row["size"]) is int and 0 < row["size"] <= CAPS[version].get(r, 64 * _MIB))
        by_role[r] = row
    _link(sum(r["size"] for r in rows) <= 64 * _MIB and
          all(identities[r] == (by_role[r]["sha256"], by_role[r]["size"]) for r in ROLES[version]))
    return doc


def _table_source(staged, spec, plan):
    draw = _passive_svg(contracts.bounded(staged["drawing"], 64 * _KIB), _V1_DRAW_ATTR)
    _passive_svg(contracts.bounded(staged["preview"], 64 * _KIB), _V1_VIEW_ATTR)
    _src([child.tag for child in draw] == [_NS + "title", _NS + "g", _NS + "g"])
    title, detail, notes = draw
    _src(title.text == "Orthographic elevations at 1:1 mm. Synthetic, not for fabrication." and
         not title.attrib and len(title) == 0 and
         detail.attrib == {"fill": "none", "stroke": "#202936", "stroke-width": "1"} and
         notes.attrib == {"font-family": "sans-serif", "font-size": "9"})
    _src([x.tag for x in detail] == [_NS + "rect"] * 4 + [_NS + "path"] and
         [x.tag for x in notes] == [_NS + "text"] * 5 and
         all(len(x) == 0 for group in (detail, notes) for x in group))
    oracle.supporting_files(staged["drawing"].parent, spec)
    # Existing preview oracle checks framing; independently reconstructed box
    # positions also bind the exact accepted pure preview geometry.
    geo = [(name, tuple(b[i+3]-b[i] for i in range(3)), b[:3], material)
           for name, (b, material) in plan.items()]
    _src(contracts.bounded(staged["preview"], 64 * _KIB) == framing.preview_svg(geo, spec).encode("utf-8"))


def verify(version, staged, identities, approved_concept, approved_cad_manifest):
    """Validate all verified source roles; return canonical plan/fit for derivation.

    'identities' are measured source SHA/size pairs, not claimed request hashes.
    The caller retains transaction ownership and rechecks originals on commit.
    """
    contracts.require(type(version) is int and version in OPS, "INVALID_MEASUREMENT_REQUEST")
    limits = CAPS[version]
    _link(set(staged) == set(identities) == set(limits))
    _link(len({p.parent for p in staged.values()}) == 1 and
          all(staged[r].name == name for r, name in ROLES[version].items()) and
          len(set(staged.values())) == len(staged))
    contracts.require(digest(approved_concept) and approved_concept == identities["concept"][0],
                      "UNAPPROVED_CONCEPT")
    contracts.require(digest(approved_cad_manifest) and approved_cad_manifest == identities["cad-manifest"][0],
                      "UNAPPROVED_CAD_MANIFEST")
    _link(all(contracts.sha(staged[r], cap) == identities[r] for r, cap in limits.items()))
    try:
        manifest = _manifest(version, staged, identities, approved_concept)
    except (contracts.JobError, TypeError, KeyError, ValueError, ArithmeticError) as exc:
        code = exc.code if isinstance(exc, contracts.JobError) and exc.code in {
            "DUPLICATE_FIELD", "INVALID_JSON", "INVALID_NUMBER"} else _MISMATCH
        raise contracts.JobError("invalid_input", code) from None
    try:
        spec = contracts.json_load(staged["concept"], limits["concept"])
        folder = staged["drawing"].parent
        fit = None
        if version == 1:
            contracts.validate_concept(spec)
            plan = oracle.expect(spec)
            _table_source(staged, spec, plan)
        elif version == 2:
            stock_contract.validate(spec)
            for r in ("drawing", "preview"):
                _passive_svg(contracts.bounded(staged[r], limits[r]), _V2_ATTR)
            stock_oracle.verify_exchange(folder, spec)
            # The complete inherited oracle above has certified these rows
            # against the concept. Carry them rather than recomputing the plan.
            plan = contracts.json_load(staged["parts"], limits["parts"])["parts"]
        elif version == 3:
            plan = joinery_oracle.evaluate(joinery_contract.validate(spec))
            expected = joinery_oracle.preflight(plan, approved_concept)
            # UTF-16 never reaches the legacy XML parser.
            _src("\x00" not in contracts.bounded(staged["drawing"], limits["drawing"]).decode("utf-8"))
            joinery_oracle.verify_exchange(folder, expected, plan)
            fit = contracts.json_load(staged["joint-fit"], limits["joint-fit"])
        else:
            plan = practical_oracle.evaluate(spec)
            expected = practical_oracle.exchange(plan, approved_concept)
            _src(all(contracts.bounded(staged[r], limits[r]) == b for r, b in expected.items()))
            mesh = contracts.json_load(staged["practical-mesh"], limits["practical-mesh"])
            cert = practical_wire.validate_certificate(mesh, plan, approved_concept)
            fit = contracts.json_load(staged["practical-fit"], limits["practical-fit"])
            raw = contracts.bounded(staged["drawing"], limits["drawing"])
            _passive_svg(raw, practical_verify_schedules.ALLOWED)
            practical_verify_schedules.check_schedules(folder, plan, spec)
            # Independent verifier binds model geometry; regenerate accepted
            # labels and layout over that same model to reject text/transforms
            # outside the legacy verifier's native-qualification assertions.
            _src(raw == practical_emit.schedules(plan, spec)["drawing"])
    except (contracts.JobError, ET.ParseError, OSError, TypeError, KeyError, ValueError, ArithmeticError, StopIteration):
        raise contracts.JobError("invalid_input", _SOURCE) from None
    try:
        m = manifest["measurements"]
        pin = manifest["tool_version"]
        if version == 1:
            _table_assertions(m, spec, plan, pin)
        elif version == 2:
            _stock_assertions(m, spec, plan, manifest["checks"], pin)
        elif version in (3, 5):
            _link(type(m) is dict and type(m.get("complexity")) is dict and
                  all(type(v) is int for v in m["complexity"].values()) and
                  m["complexity"] == plan["counts"])
            if version == 3:
                joinery_adapter.assess({k:v for k,v in m.items() if k != "complexity"}, plan)
            else:
                _link(numeric(m.get("preflight_seconds"), 0, 90))
                practical_wire.native_assess({k:v for k,v in m.items() if k not in {"complexity", "preflight_seconds"}},
                                             plan, cert)
    except (contracts.JobError, TypeError, KeyError, ValueError, ArithmeticError):
        raise contracts.JobError("invalid_input", _MISMATCH) from None
    return {"concept": spec, "plan": plan, "fit": fit, "manifest": manifest}
