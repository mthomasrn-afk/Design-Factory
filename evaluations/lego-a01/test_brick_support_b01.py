#!/usr/bin/env python3
"""Check low-cost study stays within explicit minimal component envelope."""
from pathlib import Path
import collections,sys
s=Path(sys.argv[1]).read_text()
counts=collections.Counter(line.split()[-1].lower() for line in s.splitlines() if line.startswith("1 "))
assert counts["3707.dat"]==4,counts
assert counts["3700.dat"]==8,counts
assert counts["57518.dat"]==68 and counts["57519.dat"]==4,counts
assert "BLADE_PHASE2_PLACEHOLDER.ldr" in s
assert "SPROCKET_SUPPORT_STUDY.ldr" in s
assert "PROVISIONAL" in s
print("PASS: limited-support study; mechanical fit and cost NOT qualified")
