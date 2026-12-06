"""Scoped drawing mutation tests; native profile fixtures are in hosted qualification."""
from pathlib import Path
import tempfile
import unittest
from xml.etree import ElementTree as ET
import csv
from io import StringIO

from design_factory.contracts import JobError
from design_factory.drawings import supporting_drawings
from design_factory.oracle import expect
from design_factory.units.ledger import Ledger
from design_factory.units.shop_drawing import (
    NS, drawings, safe_svg, verify_derived,
)

SPEC = {
    "schema_version": 1, "unit": "mm", "label": "Table",
    "top_width": 640, "top_depth": 400, "top_thickness": 22,
    "leg_width": 45, "leg_height": 380, "inset": 20,
    "top_material": "oak", "leg_material": "oak",
}
PROFILE = {"mode": "dual-fraction", "metric_unit": "cm", "metric_decimal_places": 3,
           "inch_decimal_places": 4, "fraction_denominator": 32}


class ShopDrawing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name).resolve()
        # The isolated fixture's original dimensions/marks are independent of display units.
        self.path = root / "drawing.svg"
        self.spec = SPEC
        geometry = [(k,tuple(b[i+3]-b[i] for i in range(3)),b[:3],m) for k,(b,m) in expect(SPEC).items()]
        supporting_drawings(root,SPEC,geometry)
        self.raw = self.path.read_bytes()
        self.model = {"concept": SPEC, "plan": None}

    def render(self):
        ledger = Ledger(PROFILE)
        out = drawings(1,{"drawing":self.path},self.model,ledger)
        return out,ledger

    def test_geometry_determinism_and_dimension_coverage(self):
        out,ledger = self.render()
        original = ET.fromstring(self.raw)
        new = ET.fromstring(out["drawing-shop.svg"])
        for a,b in zip(original.iter(),new.iter(),strict=True):
            self.assertEqual((a.tag,a.attrib,len(a)),(b.tag,b.attrib,len(b)))
            if a.tag!=NS+"text":
                self.assertEqual(a.text,b.text)
        rows = list(csv.DictReader(StringIO(out["drawing-dimensions.csv"].decode())))
        self.assertEqual(len(rows),8)
        self.assertEqual(rows[0]["canonical"],"640.000 mm")
        self.assertEqual(rows[0]["length_cm_display"],"64.000 cm")
        self.assertEqual(rows[3]["canonical"],"402.000 mm")
        self.assertEqual(len(ledger.records),len(rows))
        self.assertIn(b"D0008",out["drawing-legend.svg"])
        self.assertEqual(self.raw,self.path.read_bytes())
        self.assertEqual(self.render()[0],out)

    def test_denies_bad_text_and_unsafe_xml(self):
        self.path.write_bytes(self.raw.replace(b"640 mm",b"638 mm",1))
        with self.assertRaisesRegex(JobError,"MEASUREMENT_SOURCE_MISMATCH"):
            self.render()
        for raw in (b"<!DOCTYPE svg>"+self.raw,
                    self.raw.replace(b"<rect ",b'<rect onclick="run()" ',1),
                    self.raw.replace(b'<title>',b'<script>',1).replace(b'</title>',b'</script>',1)):
            with self.assertRaisesRegex(JobError,"UNSAFE_SVG"):
                safe_svg(raw,1)

    def test_derived_mutation_detected(self):
        a = ET.fromstring(self.raw)
        b = ET.fromstring(self.raw.replace(b'width="640"',b'width="630"',1))
        with self.assertRaisesRegex(JobError,"MEASUREMENT_DRAWING_VERIFY"):
            verify_derived(a,b,{})
