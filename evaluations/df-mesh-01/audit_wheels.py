"""Audit exact downloaded binary wheels without redistributing them.
Records package metadata, wheel digest and bundled native-library filenames.
License and corresponding-source disposition remains a separate engineering review.
"""
import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import zipfile

DIRECT = ("numpy==2.3.5", "trimesh==5.2.6", "python-fcl==0.7.0.11", "scipy==1.16.3", "Cython==3.3.2")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=pathlib.Path, required=True)
    args = p.parse_args()
    inventory = []
    with tempfile.TemporaryDirectory() as scratch:
        subprocess.run([sys.executable, "-m", "pip", "download",
                        "--only-binary=:all:", "--no-deps", "--dest", scratch, *DIRECT],
                       check=True)
        for path in sorted(pathlib.Path(scratch).glob("*.whl")):
            raw = path.read_bytes()
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
                metadata_files = [n for n in names if n.endswith(".dist-info/METADATA")]
                if len(metadata_files) != 1:
                    raise ValueError("ambiguous wheel metadata")
                metadata = z.read(metadata_files[0]).decode("utf-8", "replace")
                licenses = [n for n in names if "/licenses/" in n.lower() or
                            pathlib.PurePosixPath(n).name.lower().startswith(("license", "copying", "notice"))]
                natives = [n for n in names if n.lower().endswith((".dll", ".so", ".pyd", ".dylib", ".a"))
                           or ".so." in n.lower()]
                fields = {}
                for line in metadata.splitlines():
                    for key in ("Name", "Version", "License", "License-Expression"):
                        if line.startswith(key + ":") and key not in fields:
                            fields[key] = line[len(key) + 1:].strip()[:250]
                inventory.append({
                    "filename": path.name,
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "size_bytes": len(raw),
                    "metadata": fields,
                    "license_files": [{"path": n, "sha256": hashlib.sha256(z.read(n)).hexdigest()}
                                      for n in licenses],
                    "native_binaries": natives,
                    "wheel_contents_count": len(names),
                    "note": "Wheel inventory only; source correspondence and license legal obligations not automatically closed.",
                })
    if len(inventory) != len(DIRECT):
        raise ValueError("missing wheel for a direct pinned dependency")
    output = {"schema": "df-mesh-01-wheel-audit-v1", "platform": sys.platform,
              "python": sys.version.split()[0], "wheels": inventory,
              "redistribution_accepted": False}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"wheel_count": len(inventory), "platform": sys.platform,
                      "native_library_count": sum(len(i["native_binaries"]) for i in inventory)}))


if __name__ == "__main__":
    main()
