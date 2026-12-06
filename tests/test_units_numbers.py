"""Independent U01/U02 and display arithmetic anchors (stdlib, no native worker)."""
from fractions import Fraction as F
import math
import unittest

from design_factory.contracts import JobError
from design_factory.units.numbers import convert, display, nearest, parse, profile, ratio, views


def profile_input(mode="metric", denom=32, inch=4, metric=3, unit="mm"):
    return {"mode": mode, "fraction_denominator": denom, "inch_decimal_places": inch,
            "metric_decimal_places": metric, "metric_unit": unit}


def read(r):
    n, d = int(r["numerator"]), int(r["denominator"])
    assert d > 0 and math.gcd(n, d) == 1
    return F(n,d)


def reference_grid(value, grid):
    # Different from production's abs quotient/remainder: compare signed distances.
    bottom = math.floor(value / grid) * grid
    top = bottom + grid
    return min((bottom, top), key=lambda x:(abs(value-x),-abs(x)))


class TestMeasurementNumbers(unittest.TestCase):
    def deny(self, code, action):
        with self.assertRaises(JobError) as caught:
            action()
        self.assertEqual((caught.exception.status,caught.exception.code),("invalid_input",code))

    def test_u01_equal_length_forms(self):
        for token in ("3/4 in","6/8 in","0.75 in",'3/4"', "19050 um","19.050 mm","1.905 cm","0.01905 m",
                      "1/16 ft", "+3/4 in"):
            with self.subTest(token=token):
                self.assertEqual(parse(token), F(19050))
        for token in ("1 5/8 in",'1-5/8"', "13/8 in", "1.625 in"):
            self.assertEqual(parse(token), F(41275))
        for token in ("5 ft 3 1/2 in", '5\' 3 1/2"', "63.5 in", "1612.9 mm"):
            self.assertEqual(parse(token), F(1612900))
        self.assertEqual(parse('-5\' 3 1/2"'), F(-1612900))
        self.assertEqual(parse("+0 ft"), F(0))
        self.assertEqual(ratio(parse("-0 mm")), {"numerator":"0","denominator":"1"})

    def test_u01_dimensions_and_exact_unit_powers(self):
        self.assertEqual(convert(F(3,4), "in2", "area"), F(483870000))
        self.assertEqual(convert(F(3,4), "in3", "volume"), F(12290298000000))
        self.assertEqual(convert(F(1,2), "ft3", "volume"), F(14158423296000000))
        self.assertEqual(parse("90 deg","angle"),F(90))
        self.deny("DIMENSION_MISMATCH",lambda:parse("90 deg","length"))
        self.deny("DIMENSION_MISMATCH",lambda:parse("90 in","angle"))
        self.deny("DIMENSION_MISMATCH",lambda:convert(F(2),"mm2","volume"))
        self.deny("DIMENSION_MISMATCH",lambda:convert(F(2),"mm","angle"))

    def test_u02_grid_signed_half_ties_and_budget_anchors(self):
        cases = [("1/16 in",10,1590,F(5,2)),("1/32 in",10,790,F(-15,4)),
                 ("1/64 in",10,400,F(25,8)),("3/4 in",20,19060,F(10)),
                 ("1/4 in",20,6360,F(10)),("12 in",1000,305000,F(200))]
        for token,grid,want,err in cases:
            for sign in (1,-1):
                s = ("-" if sign < 0 else "") + token
                with self.subTest(token=s,grid=grid):
                    value = parse(s)
                    self.assertEqual(nearest(value,grid), sign*want)
                    self.assertEqual(nearest(value,grid)-value, sign*err)
        for grid in (1,10,20,1000):
            for n in range(-801,802,37):
                value = F(n,8)
                self.assertEqual(nearest(value,grid),reference_grid(value,grid))
        self.assertEqual(parse("100 m"),F(100000000))
        self.assertEqual(parse("-100 m"),F(-100000000))
        self.deny("MEASUREMENT_RANGE",lambda:parse("100.000000001 m"))
        self.deny("MEASUREMENT_RANGE",lambda:parse("999999999 ft"))

    def test_u09_malformed_grammar_denies(self):
        invalid = (False,None,0.75,3,"3","3/4","1-2"," 1 mm","1 mm ","1\tmm","1  mm","1 mm\n",
                   "3/0 in","1/4097 in","1 5/4 in","1-4/4 in","1.2 1/2 in","3/4 cm",
                   ".75 in","1. in","1e3 mm","1,234 mm","01 mm","1000000000 um","1.1234567891 um",
                   "１ mm","3 −2/3 in","3／4 in","3”","--3 in","+-3 in","5'-3\"","5' 12\"",
                   "5 ft -1 in","5.0 ft 2 in","5' 1 in","5 ft 3\"","5 ft  3 in","5 ft 1 ft",
                   "5 ft 3 in mm","2x4","3 km","000000000000000000000000000000000000000000000000000000000000000000 in")
        for text in invalid:
            with self.subTest(text=text):
                self.deny("INVALID_MEASUREMENT",lambda:parse(text))
        self.deny("INVALID_MEASUREMENT",lambda:parse("90.0 deg","angle"))

    def test_profile_validation_exactly_typed(self):
        for kwargs in ({"mode":"unknown"},{"unit":"in"},{"denom":True},{"denom":8},{"inch":1},{"metric":7}):
            self.deny("INVALID_MEASUREMENT_REQUEST",lambda:profile(profile_input(**kwargs)))
        p=profile_input()
        self.deny("INVALID_MEASUREMENT_REQUEST",lambda:profile({**p,"extra":1}))
        self.assertEqual(profile(p),p)

    def test_five_display_modes_and_number_provenance(self):
        v=F(19050)
        expected={"metric":["19.050 mm"],"inch-fraction":["3/4 in"],
                  "inch-decimal":["0.7500 in"],"dual-fraction":["3/4 in","19.050 mm"],
                  "dual-decimal":["0.7500 in","19.050 mm"]}
        for mode,labels in expected.items():
            with self.subTest(mode=mode):
                p=profile_input(mode)
                obs=display(v,"length",p)
                self.assertEqual([r["text"] for r in obs],labels)
                self.assertEqual([r["suffix"] for r in obs],[r["suffix"] for r in views(p)])
                for r in obs:
                    self.assertEqual(read(r["displayed"]),v)
                    self.assertEqual(read(r["error"]),0)
                    self.assertFalse(r["approximate"])
        self.assertEqual(display(v,"length",profile_input(unit="cm"))[0]["text"],"1.905 cm")
        self.assertEqual(display(F(19000),"length",profile_input(unit="m"))[0]["text"],"0.019 m")
        self.assertEqual(display(-38100,"length",profile_input("inch-fraction"))[0]["text"],"-1 1/2 in")
        self.assertEqual(display(F(25350),"length",profile_input("inch-fraction"))[0]["text"],"~1 in")
        self.assertEqual(display(90,"angle",profile_input("dual-fraction"))[0]["text"],"90 deg")

    def test_display_approximation_no_false_zero_or_equality(self):
        for v in (10,-10):
            out=display(v,"length",profile_input("dual-fraction"))
            self.assertEqual(read(out[0]["displayed"]),0)
            self.assertEqual(read(out[0]["error"]),-v)
            self.assertEqual(read(out[0]["absolute_error"]),abs(v))
            self.assertIn("~0 in (exact ",out[0]["text"])
            self.assertIn("nonzero-before-rounding",out[0]["warnings"])
            self.assertIn("tight-display",out[0]["warnings"])
            self.assertFalse(out[1]["warnings"])
            self.assertEqual(read(out[1]["displayed"]),v)
        exact=display(0,"length",profile_input("inch-fraction"))[0]
        self.assertEqual(exact["text"],"0 in")
        self.assertEqual(exact["warnings"],[])

    def test_exact_symbolic_or_numeric_area_and_volume(self):
        q=display((F(2_000_000),F(-3_000_000,2)),"area",profile_input())[0]
        self.assertEqual(q["text"],"2 - 3/2*pi mm2")
        self.assertEqual(read(q["displayed"]["constant"]),F(2))
        self.assertEqual(read(q["displayed"]["pi"]),F(-3,2))
        self.assertFalse(q["approximate"])
        q=display((F(640_000_000_000),F(0)),"volume",profile_input())[0]
        self.assertEqual(q["text"],"640.000 mm3")
        q=display(F(645160000),"area",profile_input("inch-fraction"))[0]
        self.assertEqual(q["text"],"1.0000 in2")
        for qtype,power in (("area",2),("volume",3)):
            v=F(25400**power,8)
            q=display(v,qtype,profile_input("dual-decimal"))[0]
            self.assertEqual(q["text"],f"0.1250 in{power}")
            self.assertEqual(read(q["displayed"]),v)
