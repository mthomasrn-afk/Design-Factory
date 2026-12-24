#!/usr/bin/env python3
"""Recover candidate from explicitly pinned public fixture, verify its SHA-256."""
import base64, gzip, hashlib, pathlib, sys
source,dest=map(pathlib.Path,sys.argv[1:3])
s=source.read_text().strip()
expected="592c9c83b0162c30bc77733df482cd41fcb4fd132214c27291de644a443f4824"
candidates=[s] if len(s)%4==0 else (s[:i]+s[i+1:] for i in range(len(s)))
for candidate in candidates:
    try:
        data=gzip.decompress(base64.b64decode(candidate,validate=True))
    except Exception:
        continue
    if hashlib.sha256(data).hexdigest()==expected:
        dest.write_bytes(data)
        print("Verified Phase 3 MPD digest:",expected)
        break
else:
    raise SystemExit("FAIL_CLOSED: candidate digest mismatch")
