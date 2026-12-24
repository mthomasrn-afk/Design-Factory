#!/usr/bin/env python3
"""Regression: displaced / turned bearings must fail, correctly positioned pair passes."""
import importlib.util,pathlib,tempfile
base=pathlib.Path(__file__).parent
s=importlib.util.spec_from_file_location("bearing",base/"bearing_validator.py")
b=importlib.util.module_from_spec(s);s.loader.exec_module(b)
# Need four shafts and eight supports to meet strict four-station qualification.
shaft="1 16 {x} -5 {z} 0 0 -1 0 1 0 1 0 0 3707.dat\n"
brick="1 14 {x} {y} {z} 1 0 0 0 1 0 0 0 1 3700.dat\n"
with tempfile.TemporaryDirectory() as td:
 p=pathlib.Path(td)/"model.mpd"
 def make(y):
  lines=["0 FILE model.ldr"]
  for x in (-192,192):
   for z in (-105,105):
    lines.append(shaft.format(x=x,z=z))
    for offset in (-10,10):
     lines.append(brick.format(x=x,y=y,z=z+offset))
  p.write_text("\n".join(lines))
 make(-5);assert b.analyze(p)["status"]=="FAIL"
 make(-15);a=b.analyze(p);assert a["status"]=="PASS",a
 print("PASS: displaced bearings rejected, correctly centered bearing axes accepted")
