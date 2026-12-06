"""Pure source admission tests. Synthetic CAD receipts are not native evidence."""
from copy import deepcopy
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from design_factory import contracts, drawings, oracle
from design_factory.units import source


class ApprovedTableSource(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        sandbox = directory.name
        self.root = Path(sandbox).resolve()
        self.files = {k: self.root/v for k, v in
                      {"concept": "concept.json", "cad-manifest": "cad-result.json",
                       **source.ROLES[1]}.items()}
        self.spec = {"schema_version": 1, "label": "Table fixture", "unit": "mm",
                     "top_material": "Maple", "leg_material": "Oak", "top_width": 400,
                     "top_depth": 300, "top_thickness": 20, "leg_width": 30,
                     "leg_height": 280, "inset": 15}
        self.files["concept"].write_text(json.dumps(self.spec), encoding="utf-8")
        boxes = oracle.expect(self.spec)
        geo = [(name, [b[i+3]-b[i] for i in range(3)], b[:3], material)
               for name, (b, material) in boxes.items()]
        drawings.supporting_drawings(self.root, self.spec, geo)
        with self.files["bom"].open("w", newline="", encoding="utf-8") as f:
            rows = csv.writer(f, lineterminator="\n")
            rows.writerow(("id", "quantity", "x_mm", "y_mm", "z_mm", "material"))
            rows.writerows((n, 1, *dimensions, material) for n, dimensions, _, material in geo)
        def stage(edit):
            outputs = {n: [b, (b[3]-b[0])*(b[4]-b[1])*(b[5]-b[2])]
                       for n, (b, _) in oracle.expect(self.spec, edit).items()}
            return {"native": outputs, "step": deepcopy(outputs)}
        covers = list(source._TABLE_CHECKS)
        self.manifest = {"schema_version": 1, "task_id": "unit-source", "operation": source.OPS[1],
                         "status": "success", "code": "OK", "checks": covers,
                         "tool_version": "26.3.0", "processes": [
                             {"exit": 0, "log": "", "log_at_limit": False, "peak_rss_kib": 100,
                              "seconds": 0.1, "timed_out": False} for _ in range(2)],
                         "measurements": {"tool_version": "26.3.0", "before": stage(0), "after": stage(7),
                                          "checks": covers[4:]}}
        chash, csize = contracts.sha(self.files["concept"])
        self.manifest["inputs"] = [{"role": "concept", "path": "reviewed.json", "sha256": chash, "size": csize}]
        self.manifest["concept_sha256"] = chash
        self.context = {}
        self.rehash()

    def rehash(self):
        self.manifest["artifacts"] = []
        for role, (name, mime, unit) in source._ARTIFACTS[1].items():
            h, n = contracts.sha(self.files[role]) if role in self.files else ("e"*64, 100)
            self.manifest["artifacts"].append({"role": role, "path": name, "media_type": mime, "unit": unit,
                                               "sha256": h, "size": n})
        self.save()

    def save(self):
        self.files["cad-manifest"].write_text(json.dumps(self.manifest), encoding="utf-8")
        self.context = {k:contracts.sha(p) for k,p in self.files.items()}

    def verify(self, *, concept=None, manifest=None):
        return source.verify(1, self.files, self.context,
                             concept or self.context["concept"][0], manifest or self.context["cad-manifest"][0])

    def deny(self, code, **kwargs):
        with self.assertRaisesRegex(contracts.JobError, "^" + code + "$"):
            self.verify(**kwargs)

    def test_accepted_wire_and_unapproved_digest(self):
        self.assertEqual(self.verify()["concept"], self.spec)
        self.assertEqual(self.verify()["plan"], oracle.expect(self.spec))
        self.deny("UNAPPROVED_CONCEPT", concept="3"*64)
        self.deny("UNAPPROVED_CAD_MANIFEST", manifest="3"*64)

    def test_manifest_digest_is_not_semantic_validation(self):
        self.manifest["measurements"]["before"]["native"]["Top"][0][3] += 1
        self.save()
        self.deny("MEASUREMENT_LINEAGE_MISMATCH")

    def test_source_binding_and_role_unit(self):
        self.files["bom"].write_text("id,quantity\nLeg1,44\n", encoding="utf-8")
        self.save()
        self.deny("MEASUREMENT_LINEAGE_MISMATCH")
        self.rehash()
        self.deny("MEASUREMENT_SOURCE_MISMATCH")

    def test_forged_but_rehashed_label_geometry_and_active_xml(self):
        p = self.files["drawing"]
        accepted = p.read_bytes()
        for mutation in (accepted.replace(b"400 mm</text>", b"401 mm</text>", 1),
                         accepted.replace(b'width="400" height="20"', b'width="401" height="20"', 1),
                         accepted.replace(b"</svg>", b'<script>alert(1)</script></svg>'),
                         accepted.decode().encode("utf-16")):
            with self.subTest(mutation=mutation[:32]):
                p.write_bytes(mutation)
                self.rehash()
                self.deny("MEASUREMENT_SOURCE_MISMATCH")

    def test_duplicate_and_non_ascii_hash(self):
        self.deny("UNAPPROVED_CAD_MANIFEST", manifest="é"*64)
        p = self.files["cad-manifest"]
        p.write_bytes(p.read_bytes().replace(b'{', b'{"code":"OK",', 1))
        self.context["cad-manifest"] = contracts.sha(p)
        self.deny("DUPLICATE_FIELD")
