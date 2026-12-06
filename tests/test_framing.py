"""Regression and adversarial coverage independent of native tool installs."""
import itertools
import json
import math
from pathlib import Path
import random
import tempfile
import unittest
import xml.etree.ElementTree as ET

from design_factory.contracts import validate_concept, JobError
from design_factory.framing import frame
from design_factory.drawings import supporting_drawings
from design_factory.oracle import expect, corners, validate_drawing, validate_preview

BASE=json.loads((Path(__file__).resolve().parents[1]/"examples/concept.json").read_text())
DIMS={"top_width":(200,1200),"top_depth":(150,900),"top_thickness":(10,64),
      "leg_width":(15,100),"leg_height":(100,900),"inset":(0,100)}


def valid_specs():
    for values in itertools.product(*DIMS.values()):
        spec={**BASE,**dict(zip(DIMS,values))}
        try:
            yield validate_concept(spec)
        except JobError:
            pass
    rng=random.Random(76101)
    count=0
    while count<512:
        spec={**BASE,**{k:rng.randint(*limits) for k,limits in DIMS.items()}}
        try:
            yield validate_concept(spec)
            count+=1
        except JobError:
            pass


def independent_projection(p,f):
    # Reconstruct viewing axes from camera position and target, not producer axes.
    dx,dy,dz=(a-b for a,b in zip(f["camera"],f["target"]))
    az=math.atan2(dy,dx)
    el=math.atan2(dz,math.hypot(dx,dy))
    x,y,z=(a-b for a,b in zip(p,f["target"]))
    return (.5+(-math.sin(az)*x+math.cos(az)*y)/f["scale"],
            .5+(-math.sin(el)*math.cos(az)*x-math.sin(el)*math.sin(az)*y+math.cos(el)*z)/(f["scale"]*360/480))


def geometry(spec):
    return [(name,tuple(b[j+3]-b[j] for j in range(3)),tuple(b[:3]),m) for name,(b,m) in expect(spec).items()]


class FramingTests(unittest.TestCase):
    def test_boundary_and_seeded_camera_framing(self):
        for spec in valid_specs():
            points=[p for bounds,_ in expect(spec).values() for p in corners(bounds)]
            fit=frame(points)
            projected=[independent_projection(p,fit) for p in points]
            for x,y in projected:
                self.assertTrue(.0599999<=x<=.9400001 and .0599999<=y<=.9400001,spec)
            spans=[max(v[i] for v in projected)-min(v[i] for v in projected) for i in (0,1)]
            self.assertAlmostEqual(max(spans),.88,places=7)
            self.assertAlmostEqual(fit["scale"],1000*frame([tuple(v/1000 for v in p) for p in points])["scale"],places=7)

    def test_boundary_and_seeded_drawing_and_preview(self):
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)
            for spec in valid_specs():
                supporting_drawings(out,spec,geometry(spec))
                validate_drawing(ET.parse(out/"drawing.svg").getroot(),spec)
                validate_preview(ET.parse(out/"preview.svg").getroot(),spec)

    def test_independent_validators_reject_tampering(self):
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)
            supporting_drawings(out,BASE,geometry(BASE))
            ns="{http://www.w3.org/2000/svg}"
            for tag,attr,new in [("rect","x","999"),("text","y","999"),("path","d","M0 0 h1"),("g","transform","translate(5)")]:
                drawing=ET.parse(out/"drawing.svg").getroot()
                next(drawing.iter(ns+tag)).set(attr,new)
                with self.subTest(tag=tag,attr=attr),self.assertRaises(ValueError):
                    validate_drawing(drawing,BASE)
            preview=ET.parse(out/"preview.svg").getroot()
            next(preview.iter(ns+"polygon")).set("points","-1,3 5,8 9,10 2,4")
            with self.assertRaises(ValueError):
                validate_preview(preview,BASE)

    def test_framing_input_errors(self):
        for points in ([],[(0,0,0)],[(float('nan'),0,0)]):
            with self.assertRaises(ValueError):
                frame(points)
