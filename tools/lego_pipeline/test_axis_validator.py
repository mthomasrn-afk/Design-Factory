#!/usr/bin/env python3
"""Confirm actual coordinate-frame logic rejects a perpendicular axle."""
import importlib.util, pathlib,tempfile
p=pathlib.Path(__file__).with_name('axis_validator.py')
s=importlib.util.spec_from_file_location('axis',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
with tempfile.TemporaryDirectory() as temp:
  path=pathlib.Path(temp)/'test.mpd'
  header='0 FILE test.ldr\n'
  sprocket='1 16 0 0 0 1 0 0 0 1 0 0 0 1 57519.dat\n'
  # Axle 3707 local X is world X by default, perpendicular to sprocket Z.
  path.write_text(header+sprocket+'1 16 0 0 0 1 0 0 0 1 0 0 0 1 3707.dat\n')
  d=m.run(path);assert d['axle_alignment']=='FAIL',d
  # Rotate axle local X to global Z, now collinear and within 8L.
  path.write_text(header+sprocket+'1 16 0 0 0 0 0 -1 0 1 0 1 0 0 3707.dat\n')
  d=m.run(path);assert d['axle_alignment']=='PASS',d
  # Rotated but offset outside axle cross-section should still fail
  path.write_text(header+sprocket+'1 16 10 0 0 0 0 -1 0 1 0 1 0 0 3707.dat\n')
  d=m.run(path);assert d['axle_alignment']=='FAIL',d
  print('PASS: axis rotation, centerline and offset are independently enforced')
