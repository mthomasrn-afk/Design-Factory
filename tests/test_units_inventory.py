"""Adversarial completeness tests for independently source-bound shop documents."""
from copy import deepcopy
import csv
from fractions import Fraction
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from design_factory.contracts import JobError
from design_factory.units.ledger import Ledger
from design_factory.units.numbers import ratio
from design_factory.units.shop_tables import tables, fit_cells, HEADERS
from design_factory.units.verification import verify_ledger

PROFILE=dict(mode="dual-fraction",fraction_denominator=32,inch_decimal_places=4,
             metric_decimal_places=3,metric_unit="mm")

def serialize(data):
    return (json.dumps(data,sort_keys=True,indent=2,ensure_ascii=True,allow_nan=False)+"\n").encode()

def strip_records(data, match):
    data["records"]=[r for r in data["records"] if not match(r["path"])]
    data["count"]=len(data["records"])
    for q in data["max_display_error"]:
        data["max_display_error"][q]=ratio(max((Fraction(int(d["absolute_error"]["numerator"]),
            int(d["absolute_error"]["denominator"])) for r in data["records"] if r["quantity"]==q
            for d in r["displays"]),default=Fraction()))

def changed_csv(raw, fn):
    rows=list(csv.reader(StringIO(raw.decode(),newline="")))
    fn(rows)
    out=StringIO(newline="")
    csv.writer(out,lineterminator="\n").writerows(rows)
    return out.getvalue().encode()

class TestInventory(unittest.TestCase):
    def check_faults(self,staged,docs,data,faults):
        docs={**docs,"display-ledger.json":serialize(data)}
        verify_ledger(data,docs,staged)
        for name,fn in faults.items():
            with self.subTest(name=name):
                d,files=deepcopy(data),dict(docs)
                fn(d,files)
                if name!="forged ledger bytes":
                    files["display-ledger.json"]=serialize(d)
                with self.assertRaises(JobError) as e:
                    verify_ledger(d,files,staged)
                self.assertEqual((e.exception.status,e.exception.code),("failed","DISPLAY_LEDGER_MISMATCH"))

    def test_bom_required_rows_cells_metadata_and_ledger(self):
        with TemporaryDirectory() as d:
            source=Path(d)/"bom.csv"
            source.write_text("id,quantity,x_mm,y_mm,z_mm,material\nTop,1,254,127,20,plywood\nLeg,4,40,40,700,oak\n")
            stage={"bom":source}; ledger=Ledger(PROFILE)
            docs=tables(1,stage,{},ledger); data=ledger.data()
            def omit(d,f):
                f["bom-shop.csv"]=changed_csv(f["bom-shop.csv"],lambda rows:rows.pop())
                strip_records(d,lambda p:p.startswith("/bom/1/"))
            def blank(d,f):
                f["bom-shop.csv"]=changed_csv(f["bom-shop.csv"],lambda r:r[1].__setitem__(slice(2,4),["",""]))
                strip_records(d,lambda p:p=="/bom/0/x_mm")
            self.check_faults(stage,docs,data,{
                "omitted row and ledger":omit,"omitted dimension":blank,
                "changed material":lambda d,f:f.update({"bom-shop.csv":f["bom-shop.csv"].replace(b"plywood",b"pine")}),
                "changed quantity":lambda d,f:f.update({"bom-shop.csv":f["bom-shop.csv"].replace(b"Leg,4,",b"Leg,3,")}),
                "relabelled column":lambda d,f:f.update({"bom-shop.csv":f["bom-shop.csv"].replace(b"material",b"species")}),
                "forged ledger bytes":lambda d,f:f.update({"display-ledger.json":b"{}\n"}),
            })

    def test_fit_complete_inventory_and_verdict(self):
        # Minimal synthetic fit branch; empty source tables exercise header proof
        # without conflating fit evidence with a native CAD job.
        fit={"claim":"nominal-no-positive-volume-intersection","joints":[{
            "joint_id":"dowel","kind":"dowel_fit","radial_clearance_um":[100,0],
            "tip_clearance_um":[200,200],"engagement_um":[11800,11800],
            "engagement_bounds_um":[[0,0,0,11800,8000,8000]],
            "finished_intersection_volume_um3":"0","contact":[{"id":"a","type":"disk",
                "gap_um":0,"area_um2":["0","16000000","1"]}]}],
            "pairs":[{"component_ids":["a","b"],"raw_overlap_bounds_um":None,
                       "finished_intersection_volume_um3":"0"}]}
        with TemporaryDirectory() as d:
            stage={}
            for role,header in HEADERS[5].items():
                p=Path(d)/(role+".csv");p.write_text(",".join(header)+"\n");stage[role]=p
            p=Path(d)/"practical-fit.json";p.write_text(json.dumps(fit));stage["practical-fit"]=p
            ledger=Ledger(PROFILE);docs=tables(5,stage,{"fit":fit,"plan":{"components":{}}},ledger);data=ledger.data()
            def omit(d,f):
                rows=list(csv.reader(StringIO(f["fit-shop.csv"].decode())))
                removed=rows[-1][3]
                f["fit-shop.csv"]=changed_csv(f["fit-shop.csv"],lambda r:r.pop())
                strip_records(d,lambda p:p==removed)
            self.check_faults(stage,docs,data,{
                "omitted fit row":omit,
                "changed verdict":lambda d,f:f.update({"fit-shop.csv":f["fit-shop.csv"].replace(b"nominal-no-positive-volume-intersection",b"fabrication-approved")}),
                "changed contact id":lambda d,f:f.update({"fit-shop.csv":f["fit-shop.csv"].replace(b"contact,dowel/a,",b"contact,dowel/b,")}),
            })
