"""Controlled native edit validation helper; never writes the approved source.

Usage: pinned FreeCAD Python, this script, FreeCAD lib, original result dir,
original concept, independently prepared edited concept, fresh scratch dir,
scratch metrics path. Run angled_verify on the saved scratch outputs as a
separate process before treating this diagnostic as native qualification.
"""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path[:0] = [sys.argv[1], str(Path(__file__).resolve().parents[1])]

import FreeCAD as App
import Part
from pathlib import Path
import sys

from hashlib import sha256
from shutil import copyfile

from design_factory.angled_build import VERSION, mesh_from_committed_native, part_placement, sketch_geometry
from design_factory.angled_oracle import derive
from design_factory.angled_verify import contacts, inspect_native
from design_factory.contracts import bounded, json_load, write_json


def hashes(root):
    return {p.name: sha256(p.read_bytes()).hexdigest() for p in sorted(root.iterdir()) if p.is_file()}


def apply_edit(doc, before, after):
    source = sorted(before["parts"], key=lambda p: p["id"])
    edited = sorted(after["parts"], key=lambda p: p["id"])
    if [p["id"] for p in source] != [p["id"] for p in edited]:
        raise ValueError("scratch edit cannot replace native group identities")
    changed = []
    for i, (a, b) in enumerate(zip(source, edited), 1):
        if a == b:
            continue
        if tuple(a[x] for x in ("id", "material", "grain")) != tuple(b[x] for x in ("id", "material", "grain")):
            raise ValueError("scratch edit cannot relabel the native objects")
        if [c["id"] for c in a["cuts"]] != [c["id"] for c in b["cuts"]]:
            raise ValueError("scratch edit must preserve existing cut feature identities")
        group = doc.getObject(f"Board{i:03}")
        stock = doc.getObject(f"Stock{i:03}")
        if (a["axes"], a["origin"]) != (b["axes"], b["origin"]):
            group.Placement = part_placement(b)
        if a["size"] != b["size"]:
            stock.Length, stock.Width, stock.Height = (float(x) / 1000 for x in b["size"])
        for j, (u, v) in enumerate(zip(a["cuts"], b["cuts"]), 1):
            if u == v:
                continue
            if u["axis"] != v["axis"]:
                raise ValueError("scratch edit cannot change the existing cut plane family")
            name = f"{i:03}_{j:03}"
            profile = doc.getObject(f"Profile{name}")
            cutter = doc.getObject(f"Cutter{name}")
            # Keep the original object and both links intact, modifying its
            # actual underlying native sketch segments in place.
            if u["profile"] != v["profile"] or u["start"] != v["start"]:
                for k in reversed(range(profile.GeometryCount)):
                    profile.delGeometry(k)
                sketch_geometry(profile, v)
            if u["depth"] != v["depth"]:
                cutter.LengthFwd = float(v["depth"]) / 1000
        changed.append(a["id"])
    if not changed:
        raise ValueError("scratch edit did not alter any actual part")
    doc.recompute()
    return changed


def main(root, original, edited, output, metrics):
    if ".".join(filter(None, App.Version()[:3])) != VERSION:
        raise SystemExit(64)
    if not output.is_dir() or any(output.iterdir()) or output.resolve().is_relative_to(root.resolve()):
        raise ValueError("scratch output must be a fresh separate directory")
    approved = sha256(bounded(edited, 65536)).hexdigest()
    source_concept = sha256(bounded(original, 65536)).hexdigest()
    prior, updated = [derive(json_load(p, 65536)) for p in (original, edited)]
    initial = hashes(root)
    copy = output / "editable-copy.FCStd"
    copyfile(root / "assembly.FCStd", copy)
    doc = App.openDocument(str(copy))
    inventory = tuple(o.Name for o in doc.Objects)
    try:
        old, _, _ = inspect_native(doc, prior)
        changed = apply_edit(doc, prior, updated)
        new, solids, _ = inspect_native(doc, updated)
        if tuple(o.Name for o in doc.Objects) != inventory:
            raise ValueError("scratch edit regenerated native document objects")
        proofs = contacts(solids)
        unchanged = sorted(set(new) - set(changed))
        if any(new[pid] != old[pid] for pid in unchanged):
            raise ValueError("scratch edit altered a nonparticipant")
        if not any(new[pid] != old[pid] for pid in changed):
            raise ValueError("scratch edit did not alter native geometry")
        doc.saveAs(str(output / "assembly.FCStd"))
        Part.Compound(list(solids.values())).exportStep(str(output / "assembly.step"))
    finally:
        App.closeDocument(doc.Name)
    (output / "angled-mesh.json").write_bytes(mesh_from_committed_native(output, updated, approved))
    copy.unlink()
    if hashes(root) != initial or sha256(bounded(original, 65536)).hexdigest() != source_concept:
        raise ValueError("original approved contents changed")
    write_json(metrics, dict(source_immutable=True, original_hashes=initial, edited_hashes=hashes(output),
                             original_concept_sha256=source_concept, edited_concept_sha256=approved,
                             edited_parts=changed, nonparticipants_unchanged=unchanged,
                             document_objects=len(inventory), before=old, after=new, contacts=proofs))


if __name__ == "__main__":
    main(*map(Path, sys.argv[2:7]))
