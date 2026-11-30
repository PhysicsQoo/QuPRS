#!/usr/bin/env python3
"""Read-only binary inventory for an exact QuPRS wheel; not license approval."""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import platform
import subprocess
import tempfile
from zipfile import ZipFile

def sha(data):
    return hashlib.sha256(data).hexdigest()

def run(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT, timeout=120)

def inspect(wheel):
    native = []
    with ZipFile(wheel) as z, tempfile.TemporaryDirectory() as tmp:
        rows = z.infolist()
        if len(rows) != len({r.filename for r in rows}):
            raise ValueError("duplicate wheel member")
        for row in rows:
            p = PurePosixPath(row.filename)
            if p.is_absolute() or ".." in p.parts or "\\" in row.filename:
                raise ValueError("unsafe wheel member")
            if row.is_dir():
                continue
            with z.open(row) as f:
                magic = f.read(4)
            elf = magic == b"\x7fELF"
            macho = magic.hex() in {"feedface","feedfacf","cefaedfe","cffaedfe","cafebabe","bebafeca","cafebabf","bfbafeca"}
            if not elf and not macho:
                continue
            data = z.read(row)
            path = Path(tmp) / str(len(native))
            path.write_bytes(data)
            native.append({"member": row.filename, "sha256": sha(data),
                           "format": run("file", "-b", str(path)).strip(),
                           "dynamic_linkage": run("readelf", "-d", str(path)) if elf else run("otool", "-L", str(path))})
    extensions = [x for x in native if "_pathsum_rust" in x["member"]]
    if len(extensions) != 1:
        raise ValueError("missing or ambiguous native extension")
    return {"wheel": wheel.name, "sha256": sha(wheel.read_bytes()), "native": native}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--wheel-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    wheels = sorted(a.wheel_dir.glob("*.whl"))
    if not wheels:
        raise ValueError("no wheel")
    a.out.mkdir(parents=True, exist_ok=True)
    receipt = {"schema": 1, "status": "LINKAGE_INVENTORY_ONLY",
               "runner": platform.platform(), "arch": platform.machine(),
               "wheels": [inspect(wheel) for wheel in wheels]}
    (a.out / "native-linkage.json").write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n")
    print("QUPRS_WHEEL_LINKAGE_INVENTORY_PASS", len(wheels), flush=True)

if __name__ == "__main__":
    main()
