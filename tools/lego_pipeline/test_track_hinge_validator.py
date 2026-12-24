#!/usr/bin/env python3
"""Negative and positive track closure feature regressions."""
import importlib.util,pathlib,tempfile
p=pathlib.Path(__file__).with_name("track_hinge_validator.py")
sp=importlib.util.spec_from_file_location("hinge",p);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m)
# loop of three link placements cannot be physically closed in straight line,
# so ensure fail closed; complementary feature distances can nonetheless be exact.
with tempfile.TemporaryDirectory() as td:
  path=pathlib.Path(td)/"t.mpd"
  def write(pitch):
    lines=["0 FILE root.ldr","1 16 0 0 0 1 0 0 0 1 0 0 0 1 track_left.ldr",
    "1 16 0 0 0 1 0 0 0 1 0 0 0 1 track_right.ldr","0 FILE track_left.ldr"]
    for i in range(3):lines.append(f"1 16 0 0 {pitch*i} 1 0 0 0 1 0 0 0 1 57518.dat")
    lines+=["0 FILE track_right.ldr"]
    for i in range(3):lines.append(f"1 16 0 0 {pitch*i} 1 0 0 0 1 0 0 0 1 57518.dat")
    path.write_text("\n".join(lines)+"\n")
  write(32)
  result=m.analyze(path);assert result["status"]=="FAIL"
  assert result["tracks"]["track_left.ldr"]["joint_fail_count"]>=1
  write(30)
  result=m.analyze(path);assert result["status"]=="FAIL" # impossible final closure
  j=result["tracks"]["track_left.ldr"]["all_joints"]
  assert any(e["hinge_distance_ldu"]==0 for e in j),j
  print("PASS: 32-LDU straight-spacing mismatch rejected; nominal 30-LDU adjacent features coincide; open loop rejected")
