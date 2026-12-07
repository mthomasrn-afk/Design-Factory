"""B-03-A pure boundary, formatting, and full-coverage failure tests."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from design_factory.angled_emit import build_documents, exchange
from design_factory.angled_oracle import derive
from design_factory.contracts import JobError
from design_factory.units import angled_presentation as u
from design_factory.units.angled_values import format_values, proof
from design_factory.units.ingress import V2_OP, canonical, normalize, verify_normalization
from design_factory.units.numbers import MODES, ratio

ROOT=Path(__file__).resolve().parents[1]


def fixture(n):
    return json.loads((ROOT/"examples"/"angled"/f"a{n:02d}.json").read_bytes())


def normalize_request(c, rounding=None):
    return dict(schema_version=2,request_id="probe",target_operation=V2_OP,target_task_schema_version=7,
                rounding=rounding or {"mode":"exact","max_error_um":0},concept=c)


def profile(mode="dual-fraction"):
    return dict(mode=mode,metric_unit="mm",fraction_denominator=32,metric_decimal_places=3,inch_decimal_places=4)


def expect_code(test,code,fun,*args):
    with test.assertRaises(JobError) as cm:
        fun(*args)
    test.assertEqual(cm.exception.code,code)


class AngledNormalization(unittest.TestCase):
    def test_exact_alias_and_inherited_capabilities(self):
        case=fixture(3)
        aliased=deepcopy(case)
        aliased["specification"].update(thickness_um="3/4 in",outer_side_um="0.2 m",member_width_um="2.5 cm")
        req=normalize_request(aliased)
        original,_=normalize(normalize_request(case))
        result,report=normalize(req)
        self.assertEqual(original,result)
        self.assertTrue(verify_normalization(req,result,report))
        self.assertEqual({r["source_unit"] for r in report["records"]},{"in","m","cm","um"})
        self.assertEqual(report["rounded_count"],0)
        caps1=json.loads(subprocess.check_output([sys.executable,"-B","-m","design_factory.units","capabilities"],cwd=ROOT))
        caps2=json.loads(subprocess.check_output([sys.executable,"-B","-m","design_factory.units","capabilities-v2"],cwd=ROOT))
        self.assertEqual([r["task_schema_version"] for r in caps1["targets"]],[1,2,3,5])
        self.assertEqual(caps2["targets"],[dict(operation=V2_OP,task_schema_version=7)])

    def test_explicit_round_budget_full_geometry(self):
        case=fixture(3)
        case["specification"]["origin_um"][0]="13 1/16 in"
        expect_code(self,"NONREPRESENTABLE_DIMENSION",normalize,normalize_request(case))
        expect_code(self,"ROUNDING_LIMIT",normalize,normalize_request(case,dict(mode="nearest-grid",max_error_um=2)))
        req=normalize_request(case,dict(mode="nearest-grid",max_error_um=3))
        result,report=normalize(req)
        self.assertEqual(json.loads(result)["specification"]["origin_um"][0],331790)
        r=next(x for x in report["records"] if x["rounded"])
        self.assertEqual(r["path"],"/specification/origin_um/0")
        self.assertEqual(r["error"],ratio(Fraction(5,2)))
        self.assertTrue(verify_normalization(req,result,report))
        r["rounded"]=False
        expect_code(self,"NORMALIZATION_RECEIPT_MISMATCH",verify_normalization,req,result,report)
        case["specification"]["member_width_um"]="200 mm"
        expect_code(self,"NORMALIZED_CONCEPT_INVALID",normalize,req)

    def test_scope_schema_and_inputs(self):
        case=fixture(9)
        req=normalize_request(case)
        for mutations,code in [
            ({"clearance_um":"1/16 in"},"MEASUREMENT_RANGE"),
            ({"width_um":"nominal 2x4"},"INVALID_MEASUREMENT"),
            ({"pin_thickness_um":True},"INVALID_MEASUREMENT"),
            ({"slope_denominator":"6 mm"},"NORMALIZED_CONCEPT_INVALID"),
            ({"tail_count":"3 in"},"NORMALIZED_CONCEPT_INVALID"),
            ({"clearance_um":200,"invented_um":"2 in"},"NORMALIZED_CONCEPT_INVALID"),
        ]:
            bad=deepcopy(req)
            bad["concept"]["specification"].update(mutations)
            with self.subTest(mutations=mutations):
                expect_code(self,code,normalize,bad)
        req["schema_version"]=1
        expect_code(self,"UNSUPPORTED_MEASUREMENT_TARGET",normalize,req)
        req["schema_version"]=2
        req["target_task_schema_version"]=5
        expect_code(self,"UNSUPPORTED_MEASUREMENT_TARGET",normalize,req)

    def test_cli_is_atomic_and_native_free(self):
        with TemporaryDirectory() as folder:
            root=Path(folder)
            i,o=root/"inputs",root/"outputs"
            i.mkdir()
            o.mkdir()
            p=i/"req.json"
            req=normalize_request(fixture(7))
            p.write_bytes(canonical(req))
            def invoke():
                raw=p.read_bytes()
                return subprocess.run([sys.executable,"-B","-m","design_factory.units","normalize","--request","req.json",
                    "--input-root",str(i),"--output-root",str(o),"--approved-request",sha256(raw).hexdigest()],
                    cwd=ROOT,capture_output=True,check=False)
            req["concept"]["specification"]["parts"][0]["ends"]["min"]["at_zero_um"]="1000 m"
            p.write_bytes(canonical(req))
            denied=invoke()
            self.assertEqual(denied.returncode,2)
            self.assertEqual(json.loads(denied.stdout)["processes"],[])
            self.assertEqual(list(o.iterdir()),[])
            p.write_bytes(canonical(normalize_request(fixture(7))))
            before=p.read_bytes()
            success=invoke()
            self.assertEqual(success.returncode,0,success.stdout)
            receipt=json.loads(success.stdout)
            self.assertEqual(receipt["processes"],[])
            self.assertEqual(receipt["schema_version"],2)
            self.assertEqual(json.loads((o/"probe"/"normalization.json").read_bytes()),receipt)
            self.assertEqual(before,p.read_bytes())


class AngledPresent(unittest.TestCase):
    def source(self,n,folder):
        concept=fixture(n)
        plan=derive(concept)
        content=build_documents(concept,plan)|exchange(concept,plan,"0"*64)
        staged={r:Path(folder)/r for r in (*u.TABLES,"angled-fit","drawing")}
        for role,path in staged.items():
            path.write_bytes(content[role])
        tables={r:u._csv(content[r]) for r in u.TABLES}
        u._model_roster(plan,tables)
        u._reference_tables(plan,tables)
        shape=u._passive_svg(content["drawing"],u.SVG_ALLOWED)
        refs={}
        for node in shape.iter():
            if ref:=node.attrib.get("data-ref"):
                refs[ref]=node.text or refs.get(ref,ref)
        return staged,u.Validated(plan,tables,json.loads(content["angled-fit"]),content["drawing"],tuple(refs.items()))

    def test_profiles_and_bounds(self):
        with TemporaryDirectory() as d:
            for n in (3,4,6,9,10):
                staged,model=self.source(n,d)
                for name in MODES:
                    with self.subTest(fixture=n,profile=name):
                        p=profile(name)
                        docs,ledger=u.render(model,p)
                        self.assertEqual(u.verify_outputs(ledger,docs,staged,model,p)["count"],ledger["count"])
                        self.assertEqual(docs["drawing-shop.svg"],staged["drawing"].read_bytes())
                        self.assertGreater(ledger["count"],0)
                        if n==4:
                            self.assertTrue(any(r["quantity"]=="angle" and r["canonical"]==ratio(Fraction(45,2))
                                                for r in ledger["records"]))
                            self.assertTrue(any(r["quantity"]=="length" and "lo" in r["canonical"]
                                                for r in ledger["records"]))

    def test_conservative_uncertainty_and_small_nonzero(self):
        f=Fraction
        for q,kind in (
            ({"lo":ratio(f(1,1000)),"hi":ratio(f(11,10000)),"method":"outward-rational-24","source":"/a"},"length"),
            ({"lo":ratio(f(20000004,10000000)),"hi":ratio(f(20000006,10000000)),"method":"outward-rational-24","source":"/a"},"angle"),
            (ratio(f(-45,2)),"angle"),
        ):
            p=profile("inch-fraction")
            views=format_values(q,kind,p)
            largest,_=proof(q,kind,p,views)
            self.assertGreaterEqual(largest,0)
            if kind=="length":
                self.assertIn("nonzero-before-rounding",views[0]["text"])
            if kind=="angle" and "lo" not in q:
                self.assertIn("-22.500000 deg",views[0]["text"])
            forged=deepcopy(views)
            forged[0]["max_absolute_error"]=ratio(99)
            expect_code(self,"DISPLAY_LEDGER_MISMATCH",proof,q,kind,p,forged)

    def test_direct_coherent_omission_and_metadata_faults(self):
        with TemporaryDirectory() as d:
            staged,model=self.source(6,d)
            p=profile()
            baseline,ledger=u.render(model,p)
            before={r:sha256(f.read_bytes()).hexdigest() for r,f in staged.items()}
            for fault in ("row","coherent","angle-sign","fit-metadata","source-pointer","forged-error",
                          "omitted-ledger","geometry","svg-legend","material","duplicate"):
                with self.subTest(fault=fault):
                    v,docs=deepcopy(ledger),dict(baseline)
                    if fault in ("row","coherent"):
                        lines=docs["machining-shop.csv"].splitlines(keepends=True)
                        docs["machining-shop.csv"]=b"".join(lines[:1]+lines[2:])
                        if fault=="coherent":
                            v["records"]=[r for r in v["records"] if not r["path"].startswith("/machining/0/")]
                            v["count"]=len(v["records"])
                    elif fault in ("angle-sign","source-pointer","forged-error"):
                        a=next(r for r in v["records"] if r["quantity"]=="angle")
                        if fault=="angle-sign":
                            a["displays"][0]["text"]="~81 deg"
                        elif fault=="source-pointer":
                            a["source_pointer"]="/other"
                        else:
                            a["displays"][0]["max_absolute_error"]=ratio(0)
                    elif fault=="fit-metadata":
                        docs["fit-shop.csv"]=docs["fit-shop.csv"].replace(b"independent",b"fabricated")
                    elif fault=="omitted-ledger":
                        del docs["display-ledger.json"]
                    elif fault=="geometry":
                        docs["drawing-shop.svg"]=docs["drawing-shop.svg"].replace(b'points="',b'points="1,1 ',1)
                    elif fault=="svg-legend":
                        docs["drawing-legend.svg"]=docs["drawing-legend.svg"].replace(b"1400",b"1401",1)
                    elif fault=="material":
                        lines=docs["bom-shop.csv"].splitlines(keepends=True)
                        h,rows=u._csv(docs["bom-shop.csv"])
                        rows[0][h.index("material_id")]="forged"
                        docs["bom-shop.csv"]=u._ctable(h,rows)
                    else:
                        v["records"].insert(0,deepcopy(v["records"][0]))
                        v["count"]+=1
                    if fault!="omitted-ledger":
                        docs["display-ledger.json"]=canonical(v)
                    expect_code(self,"DISPLAY_LEDGER_MISMATCH",u.verify_outputs,v,docs,staged,model,p)
                    self.assertEqual(before,{r:sha256(f.read_bytes()).hexdigest() for r,f in staged.items()})


if __name__=="__main__":
    unittest.main()
