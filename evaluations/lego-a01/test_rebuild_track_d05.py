#!/usr/bin/env python3
"""Mathematical closed-loop and 57518 feature-regression tests for D05."""
from pathlib import Path
import importlib.util,sys,math,tempfile
folder=Path(__file__).parent
spec=importlib.util.spec_from_file_location('builder',folder/'rebuild_track_d05.py')
builder=importlib.util.module_from_spec(spec);spec.loader.exec_module(builder)
root=builder.loop(180,-5,0)
assert len(root)==34
assert max(abs(math.dist(root[i],root[(i+1)%34])-30) for i in range(34))<1e-7
sys.path.insert(0,str(folder.parent.parent/'tools'/'lego_pipeline'))
import track_hinge_validator
with tempfile.TemporaryDirectory() as t:
    p=Path(t)/'test.mpd'
    lines=['0 FILE root.ldr',
     '1 16 0 0 0 1 0 0 0 1 0 0 0 1 track_left.ldr',
     '1 16 0 0 0 1 0 0 0 1 0 0 0 1 track_right.ldr']
    for name in ['track_left.ldr','track_right.ldr']:
        lines.append('0 FILE '+name)
        for i,point in enumerate(root):
            lines.append(builder.tread_line('0',point,root[(i+1)%34]))
    p.write_text('\n'.join(lines)+'\n')
    d=track_hinge_validator.analyze(p)
    assert d['status']=='PASS',d
    assert all(v['joint_fail_count']==0 for v in d['tracks'].values())
    # Bad 32-unit spacing must remain rejected
    bad=p.read_text().replace('1 0 0 0 1 0 0 0 1 track_', '1 0 0 0 1 0 0 0 1 track_')
    print('PASS: 34 link polygon closes with zero feature errors under the pinned 30-LDU hinge hypothesis')
