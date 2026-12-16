#!/usr/bin/env python3
"""Bypass GotEmail's first-launch paid activation screen.

Patches the arm64 slice of /Applications/GotEmail.app/Contents/MacOS/GotEmail
(version 1.6.6, build 103) and re-signs the bundle ad-hoc.

Patches (arm64 virtual addresses):
  0x1001af0c8  LicenseManager.access  -> always LicenseAccess.full (0, 1)
  0x1001b4230  LicenseManager init    -> write _status = .active (0, 1)
  0x100caa278  onboarding license UI  -> unconditional active branch

Usage: patch_gotemail.py [--app /Applications/GotEmail.app]
                         [--sign-identity -] [--restore]
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys
import tempfile

APP_DEFAULT = "/Applications/GotEmail.app"
BUNDLE_ID = "com.voprex.gotemail"
BACKUP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "backup")
ORIG_BIN = os.path.join(BACKUP_DIR, "GotEmail.orig")

# (virtual address, original bytes, patched bytes, description)
# Instructions were derived from the arm64 slice of GotEmail 1.6.6 build 103.
PATCHES = [
    (
        0x1001AF0C8,
        bytes.fromhex("ff4301d1f85f01a9f65702a9"),
        bytes.fromhex("000080d221008052c0035fd6"),  # mov x0,#0; mov w1,#1; ret
        "LicenseManager.access -> .full",
    ),
    (
        0x1001B4230,
        bytes.fromhex("f36a00f9"),
        bytes.fromhex("ffd209a9"),  # stp xzr,x20,[x23,#0x98]
        "LicenseManager._status -> .active",
    ),
    (
        0x100CAA278,
        bytes.fromhex("41200054"),
        bytes.fromhex("1f2003d5"),  # nop: always take active branch
        "Onboarding license step -> active view",
    ),
]


def run(cmd):
    p = subprocess.run(cmd, text=True, capture_output=True)
    if p.returncode != 0:
        sys.stderr.write(p.stdout + p.stderr)
        raise SystemExit(f"command failed: {' '.join(cmd)}")
    return p


def parse_arm64_slice(data):
    """Return (slice_offset, vmaddr, fileoff) for the arm64 slice."""
    magic = struct.unpack_from(">I", data, 0)[0]
    if magic == 0xCAFEBABE:
        nfat = struct.unpack_from(">I", data, 4)[0]
        for i in range(nfat):
            cputype, _sub, off, size, _align = struct.unpack_from(">iiIII", data, 8 + i * 20)
            if cputype == 0x0100000C:
                return slice_info(data, off, off + size)
        raise SystemExit("no arm64 slice in GotEmail")
    if magic == 0xFEEDFACF:
        cputype = struct.unpack_from("<I", data, 4)[0]
        if cputype != 0x0100000C:
            raise SystemExit("GotEmail binary is not arm64")
        return slice_info(data, 0, len(data))
    raise SystemExit(f"unexpected Mach-O magic: {magic:#x}")


def slice_info(data, start, end):
    ncmds = struct.unpack_from("<I", data, start + 16)[0]
    off = start + 32
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", data, off)
        if cmd == 0x19:  # LC_SEGMENT_64
            name = data[off + 8:off + 24].split(b"\0")[0]
            if name == b"__TEXT":
                vmaddr, _vmsize, fileoff = struct.unpack_from("<QQQ", data, off + 24)
                return start, vmaddr, fileoff
        off += cmdsize
    raise SystemExit("no __TEXT segment in arm64 slice")


def vaddr_to_file(data, addr):
    slice_off, vmaddr, fileoff = parse_arm64_slice(data)
    file_off = slice_off + fileoff + (addr - vmaddr)
    if not (slice_off <= file_off < len(data)):
        raise SystemExit(f"address {addr:#x} outside arm64 slice")
    return file_off


def backup_original(binary):
    if not os.path.isfile(ORIG_BIN):
        os.makedirs(BACKUP_DIR, exist_ok=True)
        shutil.copy2(binary, ORIG_BIN)
        print(f"backup: {ORIG_BIN}")


def patch_binary(binary, data):
    changed = False
    for addr, old, new, label in PATCHES:
        off = vaddr_to_file(data, addr)
        cur = data[off:off + len(old)]
        if cur == new:
            print(f"ok (already patched): {label}")
            continue
        if cur != old:
            raise SystemExit(
                f"unexpected bytes at {addr:#x} ({label}): expected {old.hex()}, got {cur.hex()}\n"
                "Is this GotEmail 1.6.6 build 103? Restore from backup first if needed."
            )
        data[off:off + len(new)] = new
        changed = True
        print(f"patched {addr:#x}: {label}")
    if changed:
        with open(binary, "wb") as f:
            f.write(data)
    return changed


def sign(app, binary, identity):
    # Read current entitlements from the app on each run; nothing personal is
    # stored in the repository.  Works on both original and already-patched app.
    p = subprocess.run(["codesign", "-d", "--entitlements", ":-", app],
                       capture_output=True)
    ent = None
    if p.returncode == 0 and p.stdout.strip():
        fd, ent = tempfile.mkstemp(prefix="goemail-ent-", suffix=".plist")
        with os.fdopen(fd, "wb") as f:
            f.write(p.stdout)
    try:
        for target in (binary, app):
            cmd = ["codesign", "--force", "--sign", identity, "--identifier", BUNDLE_ID]
            if ent:
                cmd += ["--entitlements", ent]
            cmd.append(target)
            run(cmd)
    finally:
        if ent:
            os.unlink(ent)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default=APP_DEFAULT)
    ap.add_argument("--sign-identity", default="-")
    ap.add_argument("--restore", action="store_true")
    args = ap.parse_args()

    app = os.path.abspath(args.app)
    binary = os.path.join(app, "Contents/MacOS/GotEmail")
    if not os.path.isfile(binary):
        raise SystemExit(f"GotEmail binary not found: {binary}")

    if args.restore:
        if not os.path.isfile(ORIG_BIN):
            raise SystemExit(f"backup not found: {ORIG_BIN}")
        run(["ditto", ORIG_BIN, binary])
        run(["codesign", "--verify", "--strict", "--verbose=2", app])
        print("restored original binary")
        return

    backup_original(binary)
    data = bytearray(open(binary, "rb").read())
    patch_binary(binary, data)
    sign(app, binary, args.sign_identity)
    run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", app])
    print("signature ok")


if __name__ == "__main__":
    main()
