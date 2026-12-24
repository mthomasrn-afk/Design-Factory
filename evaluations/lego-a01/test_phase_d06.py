#!/usr/bin/env python3
"""D06 wheel phase proxy: negative at 0 deg, positive at 18 deg."""
import importlib.util, pathlib, sys, tempfile
folder=pathlib.Path(__file__).parent
sys.path.insert(0,str(folder.parent.parent/'tools'/'lego_pipeline'))
def load(name):
  spec=importlib.util.spec_from_file_location(name,folder/(name+'.py'))
  mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod
builder=load('rebuild_track_d05');phase=__import__('sprocket_phase_d06');fix=load('phase_sprockets_d06')
with tempfile.TemporaryDirectory() as td:
  p=pathlib.Path(td)/'fixture.mpd'
  lines=['0 FILE root.ldr','1 16 0 0 0 1 0 0 0 1 0 0 0 1 track_left.ldr',
    '1 16 0 0 0 1 0 0 0 1 0 0 0 1 track_right.ldr']
  for name,z in [('track_left.ldr',-145),('track_right.ldr',145)]:
    lines.append('0 FILE '+name)
    pts=builder.loop(180,-5,z)
    for i,p0 in enumerate(pts):lines.append(builder.tread_line('0',p0,pts[(i+1)%34]))
    for x in (-180,180):lines.append(f'1 16 {x} -5 {z} 1 0 0 0 1 0 0 0 1 57519.dat')
  lines.append('0 FILE supports.ldr')
  for x in (-180,180):
    for z in (-105,105):lines.append(f'1 16 {x} -5 {z} 0 0 -1 0 1 0 1 0 0 3707.dat')
  p.write_text('\n'.join(lines)+'\n')
  before=phase.audit(p)
  assert before['status']=='FAIL',before
  p.write_text(fix.run(p.read_text()))
  after=phase.audit(p)
  assert after['status']=='PASS',after
  print("PASS: 0-degree wheel phase rejected; 18-degree adjusted phase passes proxy; no real contact inferred")
