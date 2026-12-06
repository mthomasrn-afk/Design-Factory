"""Nearest-display shop tables remain dimensionally typed and source-preserving."""

import csv
from fractions import Fraction
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from design_factory.contracts import JobError
from design_factory.units.ledger import Ledger
from design_factory.units.shop_tables import fit_cells, tables


def chosen(mode, inch=4, metric=3):
    return dict(mode=mode, fraction_denominator=32, inch_decimal_places=inch,
                metric_decimal_places=metric, metric_unit="mm")


def read(raw):
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8"), newline="")))


class TestUnitsTables(unittest.TestCase):
    def test_legacy_bom_aliases_and_exact_canonical_ledger(self):
        source = b"id,quantity,x_mm,y_mm,z_mm,material\nTop,1,254,127,20,plywood\n"
        want = {
            "metric": {"x_mm_display": "254.000 mm"},
            "inch-fraction": {"x_in_fraction": "10 in"},
            "inch-decimal": {"x_in_decimal": "10.0000 in"},
            "dual-fraction": {"x_in_fraction": "10 in", "x_mm_display": "254.000 mm"},
            "dual-decimal": {"x_in_decimal": "10.0000 in", "x_mm_display": "254.000 mm"},
        }
        with TemporaryDirectory() as d:
            path = Path(d) / "bom.csv"
            path.write_bytes(source)
            for mode, pairs in want.items():
                with self.subTest(mode=mode):
                    ledger = Ledger(chosen(mode))
                    output, = read(tables(1, {"bom": path}, {}, ledger)["bom-shop.csv"])
                    self.assertEqual(path.read_bytes(), source)
                    self.assertEqual({k: output[k] for k in pairs}, pairs)
                    self.assertEqual([output[x] for x in ("id", "quantity", "material")], ["Top", "1", "plywood"])
                    first, *_ = ledger.data()["records"]
                    self.assertEqual(first["canonical"], {"numerator": "254000", "denominator": "1"})
                    self.assertEqual(first["path"], "/bom/0/x_mm")
                    self.assertEqual(ledger.summary()["count"], 3)

    def test_tiny_positive_gap_and_symbolic_area_are_not_false_zero(self):
        fit = {"claim": "nominal-no-positive-volume-intersection", "joints": [{
            "joint_id": "dowel", "kind": "dowel_fit", "radial_clearance_um": [100, 0],
            "tip_clearance_um": [200, 200], "engagement_um": [11800, 11800],
            "engagement_bounds_um": [[0, 0, 0, 11800, 8000, 8000]],
            "finished_intersection_volume_um3": "0",
            "contact": [{"id": "a", "type": "disk", "gap_um": 0,
                         "area_um2": ["0", "16000000", "1"]}],
        }], "pairs": [{"component_ids": ["a", "b"], "raw_overlap_bounds_um": None,
                       "finished_intersection_volume_um3": "0"}]}
        ledger = Ledger(chosen("dual-fraction"))
        rows = read(fit_cells(fit, 5, ledger))
        gap = next(r for r in rows if r["source_pointer"].endswith("/radial_clearance_um/0"))
        self.assertIn("~0 in", gap["primary_display"])
        self.assertIn("exact 0.1 mm", gap["primary_display"])
        area = next(r for r in rows if r["quantity"]=="area")
        self.assertEqual(area["secondary_display"], "0 + 16*pi mm2")
        record = next(x for x in ledger.records if x["path"]==area["source_pointer"])
        self.assertEqual(record["displays"][0]["error"], {"numerator":"0","denominator":"1"})
        inch_coefficient = Fraction(16_000_000, 25_400**2)
        self.assertIn(str(inch_coefficient) + "*pi in2", area["primary_display"])
        self.assertTrue(all(r["source_verdict"] == fit["claim"] for r in rows))

    def test_negative_source_text_and_duplicate_pointer_deny(self):
        ledger = Ledger(chosen("metric"))
        with TemporaryDirectory() as d:
            p = Path(d) / "f.csv"
            p.write_bytes(b"id,quantity,x_mm,y_mm,z_mm,material\nTop,1,254,127,20,@unsafe\n")
            with self.assertRaisesRegex(JobError, "MEASUREMENT_SOURCE_MISMATCH"):
                tables(1, {"bom": p}, {}, ledger)
        ledger.add("/drawing/0", "length", Fraction(1))
        with self.assertRaisesRegex(JobError, "DISPLAY_LEDGER_MISMATCH"):
            ledger.add("/drawing/0", "length", Fraction(1))

    def test_v5_schedule_preserves_empty_cells_and_projects_known_edit_fields(self):
        from design_factory.units.shop_tables import PRACTICAL_MACH, HEADERS, encode
        primitive = {"feature_id": "c", "kind": "countersink", "face": "t_max", "center_um": [25400, 100],
                     "pilot_diameter_um": 4000, "mouth_diameter_um": 8000, "included_angle_deg": 90,
                     "termination": "through", "tool_id": "drill", "recess_tool_id": "sink"}
        parameters = json.dumps(primitive, sort_keys=True, separators=(",", ":"))
        row = dict(component_id="panel", feature_id="c", primitive_id="c-p01", feature_kind="countersink",
                   primitive_kind="cone", face="t_max", datum="0,0", u_mm="25.400", v_mm="0.100",
                   diameter_mm="8.000", included_angle_deg="90", termination="through", tool_id="sink",
                   tool_kind="countersink_bit", font="unused", edit_parameters=parameters, note="nominal")
        model = {"plan":{"components":{"panel":{"cuts":[{"id":"c-p01","source":primitive}]}}},
                 "fit":{"joints":[],"pairs":[]}}
        with TemporaryDirectory() as d:
            staged = {k:Path(d)/(k+".csv") for k in HEADERS[5]}
            for k,h in HEADERS[5].items():
                staged[k].write_bytes(encode([h, [row.get(x,"") for x in h]] if k=="machining" else [h]))
            ledger = Ledger(chosen("dual-decimal"))
            data = tables(5, staged, model, ledger)
            converted, = read(data["machining-shop.csv"])
            self.assertEqual(converted["datum"], "0,0")
            self.assertEqual(converted["included_angle_deg_display"], "90 deg")
            self.assertEqual(converted["width_in_decimal"], "")
            nested = json.loads(converted["edit_parameters_display_json"])
            self.assertEqual(nested["center_um"][0], ["1.0000 in", "25.400 mm"])
            self.assertEqual(nested["included_angle_deg"], ["90 deg"])
            self.assertEqual(nested["tool_id"], "drill")


if __name__ == "__main__":
    unittest.main()
