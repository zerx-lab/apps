#!/usr/bin/env python3
"""Apply / restore the vMix 30 activation bypass patch.

Usage:
  python3 patch_vmix30.py [--restore] <vMix app dir>

<vMix app dir> is the installed vMix directory (default in the Windows VM:
C:\\Program Files (x86)\\vMix) or an innoextract app/ directory.
"""
import argparse
import hashlib
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
PATCHED = HERE / "patched"
BACKUP = HERE / "backup"
TARGETS = {
    "vMix64.exe": "vMix64.exe",
    "plr64.dat": "plr64.dat",
}
SHA = {
    "vMix64.exe": "71233fd89f2797207f3b85cbef872e7be090104875483a9e7b04045aad88d81f",
    "plr64.dat": "2a8ceb209e0f4526be234a4a144168e3a2135c23491a2a98612a5af21c316041",
}


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("target", help="vMix app directory")
    ap.add_argument("--restore", action="store_true", help="restore original files")
    args = ap.parse_args()
    target = Path(args.target)
    if not target.is_dir():
        ap.error(f"not a directory: {target}")

    if args.restore:
        for name in ("vMix64.exe", "plr64.dat"):
            src = BACKUP / (name + ".orig")
            if not src.exists():
                print(f"missing backup: {src}")
                return 1
            shutil.copy2(src, target / name)
            print(f"restored {name}: {sha256(target / name)}")
        if (target / "vMix.exe").exists():
            shutil.copy2(BACKUP / "vMix64.exe.orig", target / "vMix.exe")
            print(f"restored vMix.exe: {sha256(target / 'vMix.exe')}")
        return 0

    for name, dest in TARGETS.items():
        src = PATCHED / name
        got = sha256(src)
        if got != SHA[name]:
            print(f"checksum mismatch for {src}: {got}")
            return 1
        shutil.copy2(src, target / dest)
        got2 = sha256(target / dest)
        if got2 != SHA[name]:
            print(f"verify failed for {target / dest}: {got2}")
            return 1
        print(f"patched {dest}: {got2}")
    # vMix.exe (32-bit launcher) is byte-identical to vMix64.exe in vMix 30.
    v32 = target / "vMix.exe"
    if v32.exists():
        shutil.copy2(PATCHED / "vMix64.exe", v32)
        print(f"patched vMix.exe: {sha256(v32)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
