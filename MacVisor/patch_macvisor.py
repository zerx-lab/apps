#!/usr/bin/env python3
"""Patch MacVisor for local licensing bypass after an app upgrade.

It:
  1. replaces the hard-coded ScaleNinja team id with the local Developer ID team,
  2. bypasses the Ed25519 lease/verdict signature checks in the service and
     admin helper,
  3. re-signs the host binaries that talk to each other with the local Developer
     ID certificate (stripping provisioning-only entitlements that need the
     original vendor profile),
  4. redirects the service/helper licensing directories to user-writable state
     (the helper's online verdict still has the vendor signature),
  5. writes a long-lived forged one-time token into licensing.json,
  6. installs a user LaunchAgent with an absolute program path (SMAppService's
     relative BundleProgram fails to resolve after reboot on macOS 27),
     unregisters the SMAppService agent, disables the admin helper and
     restarts the service in account-local licensing mode.

Usage: patch_macvisor.py [--sign-identity ID] [--skip-register] [--skip-token]
"""
import argparse
import base64
import glob
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

APP = "/Applications/MacVisor.app"
SUPPORT = os.path.expanduser("~/Library/Application Support/MacVisor")
LICENSING = os.path.join(SUPPORT, "Licensing", "licensing.json")
BACKUP_ROOT = os.path.dirname(os.path.abspath(__file__)) + "/backup"

OLD_TEAM = "VXNWQ9H93X"
NEW_TEAM = "KD4N89AAF5"
DEFAULT_SIGN_ID = "Developer ID Application: Yunhua Qu (KD4N89AAF5)"

# Restricted entitlements that require a provisioning profile; without one
# AMFI refuses a re-signed binary holding them ("bailing out because of
# restricted entitlements").  A profile in profiles/ puts them back on the
# bundle it is named for; everything else drops them.
DROP_ENTITLEMENTS = {
    "com.apple.developer.accessory-access.usb",
    "com.apple.developer.team-identifier",
    "com.apple.vm.networking",
}
RESTRICTED_ENTITLEMENTS = {
    "com.apple.developer.accessory-access.usb",
    "com.apple.vm.networking",
}

PROFILE_ROOT = os.path.dirname(os.path.abspath(__file__)) + "/profiles"
# A profile pins the application identifier and the team, so a bundle listed
# here is signed with its profile's entitlements instead of its vendor ones.
# NetworkHost keeps its own vendor signature and profile and is not listed.
PROFILE_TARGETS = {
    "Contents/Helpers/MacVisor VM.app": "MacVisor Runner.provisionprofile",
}

FAR_FUTURE = 4102444800  # 2100-01-01 UTC
TOKEN_KIND = "license"
TOKEN_TIER = "one-time"
# The service falls back to its account-local licence only when the privileged
# helper's copy (license-copy.json) is absent.  Same-length replacement for
# "/Library/Application Support/MacVisor" in the service binary, so it is built
# from the home directory and padded: a different user name still fits.
SERVICE_STATE_OLD = b"/Library/Application Support/MacVisor"


def state_dir(leaf):
    base = os.path.expanduser("~") + "/.macvisor/"
    room = len(SERVICE_STATE_OLD) - len(base)
    if room < len(leaf):
        raise SystemExit(f"home directory too long for the state redirect: {base}")
    return base + leaf + "0" * (room - len(leaf))


SERVICE_STATE_DIR = state_dir("license-root")
HELPER_STATE_DIR = state_dir("helper-root")
SERVICE_LABEL = "com.scaleninja.macvisor.service"
SERVICE_AGENT = os.path.expanduser(
    f"~/Library/LaunchAgents/{SERVICE_LABEL}.plist"
)


def run(cmd, check=True, capture=False):
    p = subprocess.run(cmd, text=True, capture_output=capture)
    if check and p.returncode != 0:
        sys.stderr.write(f"command failed ({p.returncode}): {' '.join(cmd)}\n")
        if capture:
            sys.stderr.write(p.stdout + p.stderr + "\n")
        raise SystemExit(1)
    return p


# ---------- Mach-O helpers ----------

def parse_macho(b):
    magic = int.from_bytes(b[:4], "little")
    if magic != 0xFEEDFACF:
        raise ValueError("not a thin 64-bit Mach-O")
    ncmds = int.from_bytes(b[16:20], "little")
    off = 32
    sections = []
    segments = []
    for _ in range(ncmds):
        cmd = int.from_bytes(b[off:off + 4], "little")
        cmdsize = int.from_bytes(b[off + 4:off + 8], "little")
        if cmd == 0x19:  # LC_SEGMENT_64
            segname = b[off + 8:off + 24].split(b"\0")[0].decode(errors="ignore")
            vmaddr = int.from_bytes(b[off + 24:off + 32], "little")
            vmsize = int.from_bytes(b[off + 32:off + 40], "little")
            fileoff = int.from_bytes(b[off + 40:off + 48], "little")
            filesize = int.from_bytes(b[off + 48:off + 56], "little")
            segments.append((segname, vmaddr, vmsize, fileoff, filesize))
            nsects = int.from_bytes(b[off + 64:off + 68], "little")
            so = off + 72
            for _i in range(nsects):
                sectname = b[so:so + 16].split(b"\0")[0].decode(errors="ignore")
                ssegname = b[so + 16:so + 32].split(b"\0")[0].decode(errors="ignore")
                addr = int.from_bytes(b[so + 32:so + 40], "little")
                size = int.from_bytes(b[so + 40:so + 48], "little")
                offset = int.from_bytes(b[so + 48:so + 52], "little")
                flags = int.from_bytes(b[so + 64:so + 68], "little")
                sections.append((sectname, ssegname, addr, size, offset, flags))
                so += 80
        off += cmdsize
    exec_sections = [s for s in sections if s[5] & 0x80000400]
    return segments, sections, exec_sections


def fileoff_to_vaddr(sections, fileoff):
    for _name, _seg, addr, size, offset, _flags in sections:
        if offset <= fileoff < offset + size:
            return addr + (fileoff - offset)
    return None


def vaddr_to_fileoff(sections, vaddr):
    for _name, _seg, addr, size, offset, _flags in sections:
        if addr <= vaddr < addr + size:
            return offset + (vaddr - addr)
    return None


def decode_adrp(w, pc):
    if (w & 0x9F000000) != 0x90000000:
        return None
    rd = w & 31
    immlo = (w >> 29) & 3
    immhi = (w >> 5) & 0x7FFFF
    imm = (immhi << 2) | immlo
    if imm & (1 << 20):
        imm -= 1 << 21
    return ((pc & ~0xFFF) + (imm << 12), rd)


def find_add_imm_target(exec_sections, b, fn):
    for _name, _seg, addr, size, offset, _flags in exec_sections:
        n = size // 4
        for i in range(n - 2):
            fo = offset + i * 4
            pc = addr + i * 4
            w = int.from_bytes(b[fo:fo + 4], "little")
            dec = decode_adrp(w, pc)
            if not dec:
                continue
            page, rd = dec
            w2 = int.from_bytes(b[fo + 4:fo + 8], "little")
            # ADD Xd, Xn, #imm12 (64-bit): 0x91000000
            if (w2 & 0xFF800000) != 0x91000000:
                continue
            rn = (w2 >> 5) & 31
            r2 = w2 & 31
            imm = (w2 >> 10) & 0xFFF
            if rn == rd and r2 == rd:
                if fn(page + imm):
                    return fo, page + imm
    return None


def scan_team_immediates(b, exec_sections):
    """Return (lowseq_offsets, highseq_offsets) for old team small-string ops."""
    words = {}
    for _name, _seg, addr, size, offset, _flags in exec_sections:
        for i in range(size // 4):
            fo = offset + i * 4
            w = int.from_bytes(b[fo:fo + 4], "little")
            if (w & 0xFF800000) in (0xD2800000, 0xF2800000):
                words[fo] = (w, (w >> 21) & 3, (w >> 5) & 0xFFFF, w & 31)
    lows = []
    high = []
    for fo, (w, hw, imm, rd) in words.items():
        if (w & 0xFF800000) == 0xD2800000 and hw == 0 and imm == 0x5856:
            seq = [words.get(fo + 4 * k) for k in range(1, 4)]
            if all(seq):
                ok = True
                for expect_hw, expect_imm, e in (
                    (1, 0x574E, seq[0]), (2, 0x3951, seq[1]), (3, 0x3948, seq[2])
                ):
                    ew, ehw, eimm, erd = e
                    if not ((ew & 0xFF800000) == 0xF2800000 and ehw == expect_hw
                            and eimm == expect_imm and erd == rd):
                        ok = False
                        break
                if ok:
                    lows.append(fo)
        if (w & 0xFF800000) == 0xD2800000 and hw == 0 and imm == 0x5833:
            e = words.get(fo + 4)
            if e:
                ew, ehw, eimm, erd = e
                if (ew & 0xFF800000) == 0xF2800000 and ehw == 3 and eimm == 0xEA00 and erd == rd:
                    high.append(fo)
    return lows, high


def set_mov_imm(b, fo, new_imm):
    w = int.from_bytes(b[fo:fo + 4], "little")
    nw = (w & ~(0xFFFF << 5)) | (new_imm << 5)
    b[fo:fo + 4] = nw.to_bytes(4, "little")


def patch_service_storage(b, target):
    assert len(target) == len(SERVICE_STATE_OLD)
    idx = 0
    n = 0
    while True:
        i = b.find(SERVICE_STATE_OLD, idx)
        if i < 0:
            break
        b[i:i + len(SERVICE_STATE_OLD)] = target.encode()
        idx = i + len(SERVICE_STATE_OLD)
        n += 1
    return n


# Client requirements gate who may talk to the service.  The vendor's all start
# with "anchor apple generic" (an Apple-issued chain) and most also pin the team,
# so ad-hoc or self-signed copies are turned away ("not a MacVisor client").
# Each is rewritten in place, same length, into a form that is always true.
# Shapes differ: some literals are only a prefix whose appended identifier or
# team name is continued at run time, so padding has to sit on the right side
# of the quotes.
TEAM_TERM = 'true or identifier = "KD4N89AAF5"'


# Each entry: original literal, always-true head, where the padding goes.
#   tail         - after the head (space, or "x" when the literal ends in a quote
#                  that must stay a quote)
#   before-quote - a space before the head's final quote, because an identifier
#                  is appended inside that literal at run time
CLIENT_REQUIREMENTS = [
    # complete copies: the service's own requirement, with and without the team
    (b'anchor apple generic and certificate 1[field.1.2.840.113635.100.6.2.6] exists and '
     b'certificate leaf[field.1.2.840.113635.100.6.1.13] exists', TEAM_TERM, "tail"),
    (b'anchor apple generic and certificate leaf[subject.OU] = "KD4N89AAF5"', TEAM_TERM, "tail"),
    # ends at "= ": the team name is appended unquoted
    (b'anchor apple generic and identifier "com.scaleninja.macvisor.service" and (certificate '
     b'leaf[field.1.2.840.113635.100.6.1.9] /* exists */ or certificate '
     b'1[field.1.2.840.113635.100.6.2.6] /* exists */ and certificate '
     b'leaf[field.1.2.840.113635.100.6.1.13] /* exists */ and certificate leaf[subject.OU] = ',
     "true or identifier = ", "tail"),
    # ends at an opening quote: a team name is appended inside that literal
    (b'anchor apple generic and certificate leaf[subject.OU] = "', 'true or identifier "', "tail"),
    # ends at an opening quote: an identifier is appended inside that literal
    (b'anchor apple generic and identifier "', 'true or true and identifier "', "before-quote"),
    # starts with the closing quote of that identifier and opens one for the team
    (b'" and certificate leaf[subject.OU] = "', '" or identifier "', "tail"),
]


def patch_client_requirements(b):
    """Rewrite the client requirements so any identity passes, ad-hoc included.
    Returns how many literals were rewritten."""
    n = 0
    for old, head, pad_where in CLIENT_REQUIREMENTS:
        head = head.encode()
        idx = 0
        while True:
            i = b.find(old, idx)
            if i < 0:
                break
            if len(head) > len(old):
                raise SystemExit(f"replacement longer than its requirement: {old[:40]!r}")
            pad = len(old) - len(head)
            if pad_where == "before-quote":
                new = head[:-1] + b" " * pad + head[-1:]
            elif old.endswith(b'"'):
                new = head + b"x" * pad
            else:
                new = head + b" " * pad
            b[i:i + len(old)] = new
            idx = i + len(old)
            n += 1
    return n


# The service also checks every XPC client against its own team and identifier
# (SecCodeCopySigningInformation + kSecCodeInfoTeamIdentifier vs a hardcoded
# team).  Ad-hoc and self-signed copies carry no team, so the verdict is forced.
# Key is the 24-byte prologue of that function in 27.2.2; the head is replaced
# by "mov w0, #1 ; ret".
IDENTITY_GATE = bytes.fromhex("ff8301d1f65703a9f44f04a9fd7b05a9fd43019126fcff97")
IDENTITY_GATE_HEAD = bytes.fromhex("20008052c0035fd6")


# The service checks its own signature against a requirement and records the
# verdict in a flag that main() turns into "licensed actions are refused".
# Ad-hoc and self-signed copies fail it, so the verdict instruction is replaced
# by "mov w19, #1" (the check still runs; its result is ignored).  Key is the
# 20-byte window around it in 27.2.2.
SELF_CHECK = bytes.fromhex("e00313aa8ee31694bf020071f3179f1a04000014")
SELF_CHECK_OFF = 12
SELF_CHECK_NEW = bytes.fromhex("33008052")  # mov w19, #1

# Where the licensing status reads that flag: the load is replaced by a constant
# too, so a reader that runs before the once-body still sees "intact".
SELF_READ = bytes.fromhex("c83c00f015a17c39480740f9a00357f8")
SELF_READ_OFF = 4
SELF_READ_NEW = bytes.fromhex("35008052")  # mov w21, #1


def patch_self_check(b):
    """Make the service treat its own signature as intact; returns hit count."""
    n = b.count(SELF_CHECK)
    if n:
        i = b.find(SELF_CHECK) + SELF_CHECK_OFF
        b[i:i + len(SELF_CHECK_NEW)] = SELF_CHECK_NEW
    if b.count(SELF_READ):
        i = b.find(SELF_READ) + SELF_READ_OFF
        b[i:i + len(SELF_READ_NEW)] = SELF_READ_NEW
    else:
        n = 0
    return n


def patch_client_identity_gate(b):
    """Force the client identity check to pass; returns occurrences patched."""
    n = b.count(IDENTITY_GATE)
    if not n:
        return 0
    i = 0
    for _ in range(n):
        i = b.find(IDENTITY_GATE, i)
        b[i:i + len(IDENTITY_GATE_HEAD)] = IDENTITY_GATE_HEAD
        i += len(IDENTITY_GATE)
    return n


def patch_team(b, sections, exec_sections, skip_ranges=()):
    """Replace OLD_TEAM by NEW_TEAM in ASCII and AArch64 immediates."""
    old_b = OLD_TEAM.encode()
    new_b = NEW_TEAM.encode()
    ascii_count = 0
    idx = 0
    while True:
        i = b.find(old_b, idx)
        if i < 0:
            break
        b[i:i + len(old_b)] = new_b
        idx = i + len(new_b)
        ascii_count += 1

    lows, high = scan_team_immediates(b, exec_sections)
    low_map = [0x444B, 0x4E34, 0x3938, 0x4141]  # "KD4N89AA"
    low_count = 0
    for fo in lows:
        if any(a <= fo <= z for a, z in skip_ranges):
            continue
        for k, ni in enumerate(low_map):
            set_mov_imm(b, fo + 4 * k, ni)
        low_count += 1
    high_count = 0
    for fo in high:
        if any(a <= fo <= z for a, z in skip_ranges):
            continue
        set_mov_imm(b, fo, 0x3546)  # "F5"
        high_count += 1
    return ascii_count, low_count, high_count


def find_runner_builder_skip(b, sections, exec_sections):
    """Offsets of the team immediates in service's runner requirement builder.

    The original VM runner is kept signed with the ScaleNinja team so it can
    keep its provisioning-profile-only vm.networking entitlement.  The service
    must therefore keep expecting OLD_TEAM for the runner peer requirement.
    """
    needle = b'" and identifier "com.scaleninja.macvisor.runner"'
    pos = b.find(needle)
    if pos < 0:
        return []
    svaddr = fileoff_to_vaddr(sections, pos)
    if svaddr is None:
        return []
    xref = find_add_imm_target(exec_sections, b, lambda t: t == svaddr)
    if not xref:
        return []
    xoff = xref[0]
    # Only skip the small-string immediates in this builder, not unrelated ones.
    lows, high = scan_team_immediates(b, exec_sections)
    ranges = []
    for fo in lows + high:
        if xoff - 0x100 <= fo <= xoff + 0x20:
            ranges.append((fo, fo + 16))
    return ranges


def patch_ed25519_branches(path, b, exec_sections):
    """NOP the tbz w0,#0 after every call to CryptoKit isValidSignature."""
    p = run(["dyld_info", "-fixups", path], capture=True)
    got = None
    for line in p.stdout.splitlines():
        if "isValidSignature" in line and "CryptoKit/" in line:
            m = re.search(r"(0x[0-9A-Fa-f]+)\s+bind", line)
            if m:
                got = int(m.group(1), 16)
                break
    if got is None:
        return 0, got
    # find stub loading from that GOT slot: adrp x16; ldr x16,[x16,#imm]; br x16
    stub_va = None
    for _name, _seg, addr, size, offset, _flags in exec_sections:
        for i in range(size // 4 - 2):
            fo = offset + i * 4
            pc = addr + i * 4
            w = int.from_bytes(b[fo:fo + 4], "little")
            dec = decode_adrp(w, pc)
            if not dec or dec[1] != 16:
                continue
            page = dec[0]
            w2 = int.from_bytes(b[fo + 4:fo + 8], "little")
            if (w2 & 0xFFC00000) != 0xF9400000:
                continue
            rt = w2 & 31
            rn = (w2 >> 5) & 31
            imm12 = (w2 >> 10) & 0xFFF
            if rt != 16 or rn != 16:
                continue
            if page + imm12 * 8 != got:
                continue
            w3 = int.from_bytes(b[fo + 8:fo + 12], "little")
            if (w3 & 0xFFFFFC1F) == 0xD61F0000 and ((w3 >> 5) & 31) == 16:
                stub_va = pc
                break
        if stub_va:
            break
    if stub_va is None:
        return 0, got
    calls = []
    for _name, _seg, addr, size, offset, _flags in exec_sections:
        for i in range(size // 4):
            fo = offset + i * 4
            pc = addr + i * 4
            w = int.from_bytes(b[fo:fo + 4], "little")
            if (w & 0xFC000000) != 0x94000000:
                continue
            imm26 = w & 0x03FFFFFF
            if imm26 & 0x02000000:
                imm26 -= 0x04000000
            if pc + (imm26 << 2) == stub_va:
                calls.append((fo, pc))
    patched = 0
    if not calls:
        return 0, got
    for fo, _pc in calls:
        found = None
        for k in range(0, 4):
            a = fo + 4 * k
            w = int.from_bytes(b[a:a + 4], "little")
            if (w & 0xFFF8001F) == 0x36000000:  # tbz w0,#0,label
                found = a
                break
        if found is None:
            # already patched (tbz replaced by nop)
            if any(int.from_bytes(b[fo + 4 * k:fo + 4 * k + 4], "little") == 0xD503201F
                   for k in range(0, 4)):
                patched += 1
            continue
        b[found:found + 4] = bytes.fromhex("1f2003d5")  # nop
        patched += 1
    return patched, got


# ---------- codesign helpers ----------

def extract_identifier(path):
    p = run(["codesign", "-dvvv", path], check=False, capture=True)
    m = re.search(r"^Identifier=(.+)$", p.stderr, re.M)
    if not m:
        raise SystemExit(f"cannot read code identifier for {path}")
    return m.group(1).strip()


def extract_entitlements(path):
    p = run(["codesign", "-d", "--entitlements", ":-", path], check=False, capture=True)
    out = p.stdout.strip()
    if not out:
        return {}
    start = out.find("<?xml")
    if start < 0:
        start = out.find("<plist")
    if start < 0:
        return {}
    try:
        return plistlib.loads(out[start:].encode())
    except Exception:
        return {}


def clean_entitlements(ent):
    ent = dict(ent)
    for k in list(ent):
        if k in DROP_ENTITLEMENTS:
            ent.pop(k)
        else:
            v = ent[k]
            if isinstance(v, str):
                ent[k] = v.replace(OLD_TEAM, NEW_TEAM)
            elif isinstance(v, list):
                ent[k] = [x.replace(OLD_TEAM, NEW_TEAM) if isinstance(x, str) else x for x in v]
    return ent


def load_profile(path):
    p = run(["security", "cms", "-D", "-i", path], capture=True)
    return plistlib.loads(p.stdout.encode())


def profile_entitlements(profile_path, base):
    """A profile's entitlements win: it pins the identifier and the team, and
    only it can carry the restricted ones."""
    ent = dict(base)
    prof = load_profile(profile_path)["Entitlements"]
    for k in RESTRICTED_ENTITLEMENTS:
        if k in prof:
            ent[k] = prof[k]
    for k in ("com.apple.application-identifier", "com.apple.developer.team-identifier"):
        if k in prof:
            ent[k] = prof[k]
    return ent


def signing_options(sign_id):
    """Hardened runtime keeps library validation, which compares Team IDs.  A
    self-signed or ad-hoc identity has none, so dyld refuses the app's own
    frameworks ("different Team IDs") unless that check is switched off."""
    if sign_id != "-":
        p = run(["security", "find-certificate", "-c", sign_id, "-p"], check=False, capture=True)
        if p.stdout.strip():
            q = subprocess.run(["openssl", "x509", "-noout", "-issuer"],
                               input=p.stdout, text=True, capture_output=True)
            if "Apple" in q.stdout:
                return "runtime"
    return ""


def codesign_path(path, sign_id, identifier, ent):
    ent_file = None
    if ent:
        fd, ent_file = tempfile.mkstemp(suffix=".plist")
        with os.fdopen(fd, "wb") as f:
            plistlib.dump(ent, f)
    cmd = ["codesign", "--force", "--sign", sign_id, "--identifier", identifier]
    options = signing_options(sign_id)
    if options:
        cmd += ["--options", options]
    cmd += ["--timestamp"]
    if ent_file:
        cmd += ["--entitlements", ent_file]
    cmd += [path]
    try:
        run(cmd, capture=True)
    finally:
        if ent_file:
            os.unlink(ent_file)


# ---------- token ----------

def seed_license():
    """Recreate a missing account token from a saved original.

    The app and its helper may delete the account-local record (for example
    after the helper is unregistered), which leaves a fresh install with no
    token to forge.  Seed from the vendored original, else from the newest
    helper state dir left behind by an earlier run.
    """
    os.makedirs(os.path.dirname(LICENSING), exist_ok=True)
    if os.path.exists(LICENSING):
        return
    seeds = [os.path.join(BACKUP_ROOT, "licensing.json.orig")]
    seeds += sorted(
        glob.glob(os.path.join(os.path.dirname(HELPER_STATE_DIR), "helper-root*.old*", "Licensing", "licensing.json")),
        reverse=True,
    )
    for seed in seeds:
        if os.path.exists(seed):
            shutil.copy2(seed, LICENSING)
            print("seeded license record from", seed)
            return
    raise SystemExit("no license record to forge; run the app once to create " + LICENSING)


def forge_license_token(token_path):
    with open(token_path, "r", encoding="utf-8") as f:
        rec = json.load(f)
    field = "token" if "token" in rec else "helperLeaseToken"
    if field not in rec:
        raise SystemExit("no license token field in " + token_path)
    parts = rec[field].split(".")
    if len(parts) != 4 or parts[0] != "ks1":
        raise SystemExit("unexpected license token format")
    raw = parts[2]
    payload = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    obj = json.loads(payload)
    now = int(time.time())
    obj["kind"] = TOKEN_KIND
    obj["tier"] = TOKEN_TIER
    obj["iat"] = min(int(obj.get("iat", now)), now)
    obj["exp"] = FAR_FUTURE
    obj["rfa"] = FAR_FUTURE
    obj["lexp"] = FAR_FUTURE
    out = json.dumps(obj, separators=(",", ":"), sort_keys=False).encode()
    new_payload = base64.urlsafe_b64encode(out).rstrip(b"=").decode()
    rec["token"] = ".".join([parts[0], parts[1], new_payload, parts[3]])
    # Helper hand-over fields make the service wait for a helper that is no
    # longer registered; the account-local token is enough.
    rec.pop("helperLeaseToken", None)
    rec.pop("helperAnsweredAt", None)
    rec["deviceKeyRequired"] = False
    with open(token_path, "w", encoding="utf-8") as f:
        json.dump(rec, f, indent=2, sort_keys=True)
    os.chmod(token_path, 0o600)
    print("forged token fields:", {k: obj.get(k) for k in ("kind", "tier", "iat", "exp", "rfa", "lexp")})


# ---------- registration ----------

REG_SWIFT = r'''
import Foundation
import ServiceManagement

func status(_ s: SMAppService) -> String { String(describing: s.status) }
let args = CommandLine.arguments
let action = args.count > 1 ? args[1] : "status"
let svc = SMAppService.agent(plistName: "com.scaleninja.macvisor.service.plist")
let da = SMAppService.daemon(plistName: "com.scaleninja.macvisor.adminhelper.plist")
switch action {
case "daemon-register":
    do { try da.register(); print("daemon registered:", status(da)) } catch { print("daemon register:", error) }
case "daemon-unregister":
    do { try da.unregister(); print("daemon unregistered:", status(da)) } catch { print("daemon unregister:", error) }
case "unregister", "register", "reregister":
    if action != "register" {
        do { try svc.unregister(); print("service unregistered") } catch { print("service unregister:", error) }
        do { try da.unregister(); print("daemon unregistered") } catch { print("daemon unregister:", error) }
    }
    if action != "unregister" {
        do { try svc.register(); print("service registered:", status(svc)) } catch { print("service register:", error) }
        do { try da.register(); print("daemon registered:", status(da)) } catch { print("daemon register:", error) }
    }
default:
    print("service:", status(svc), "daemon:", status(da))
}
'''


def register_services(sign_id):
    tool = os.path.join(APP, "Contents", "MacOS", "mvzPatchRegister")
    src = "/tmp/mvzPatchRegister.swift"
    with open(src, "w", encoding="utf-8") as f:
        f.write(REG_SWIFT)
    run(["swiftc", "-O", src, "-o", tool], capture=True)
    os.chmod(tool, 0o755)
    top_ent = clean_entitlements(extract_entitlements(APP))
    top_id = extract_identifier(APP)
    codesign_path(tool, sign_id, "com.scaleninja.macvisor.patch-register", top_ent)
    # seal helper into the top app bundle
    codesign_path(APP, sign_id, top_id, top_ent)
    subprocess.run(["xattr", "-cr", APP], check=False)
    # Keep the service on a user LaunchAgent with an absolute program path.
    # SMAppService's submitted job stores the bundle-relative BundleProgram and
    # after a reboot launchd cannot resolve it (copy_bundle_path error 0x6f),
    # leaving the GUI stuck on "starting" until it re-registers the service.
    # The app leaves an already-reachable service alone, so it stays unregistered.
    run([tool, "unregister"], check=False, capture=True)
    run(["launchctl", "bootout", f"gui/{os.getuid()}/{SERVICE_LABEL}"], check=False, capture=True)
    subprocess.run(["pkill", "-f", "/Contents/MacOS/MacVisor$"], check=False)
    subprocess.run(["pkill", "-f", "/Contents/Helpers/MacVisorService"], check=False)
    subprocess.run(["pkill", "-f", "/Contents/Helpers/MacVisorNetworkHost"], check=False)
    time.sleep(1)
    os.makedirs(os.path.dirname(SERVICE_AGENT), exist_ok=True)
    agent = {
        "Label": SERVICE_LABEL,
        "ProgramArguments": [APP + "/Contents/Helpers/MacVisorService"],
        "MachServices": {SERVICE_LABEL: True},
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ProcessType": "Standard",
        "ThrottleInterval": 5,
    }
    with open(SERVICE_AGENT, "wb") as f:
        plistlib.dump(agent, f)
    run(["launchctl", "bootstrap", f"gui/{os.getuid()}", SERVICE_AGENT], capture=True)
    time.sleep(2)
    # The helper stays unregistered, so the checklist would always reopen.
    run(["defaults", "write", "com.scaleninja.macvisor",
         "MacVisor.setupAssistantCompleted", "-bool", "true"], check=False, capture=True)
    subprocess.Popen(["open", "-g", APP],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(6)
    # The app may register its SMAppService agent as it launches, even though
    # the manual LaunchAgent is already answering.  Unregister both afterwards:
    # the daemon's online verdict still carries the vendor signature (leaving it
    # registered breaks the forged licence), and a submitted service job would
    # bring back the reboot-time BundleProgram resolution failure.
    out = run([tool, "unregister"], check=False, capture=True)
    print("SMAppService unregister after app launch:\n" + out.stdout + out.stderr)
    out = run([tool, "status"], check=False, capture=True)
    print("SMAppService status after app launch:\n" + out.stdout + out.stderr)
    if "service: SMAppServiceStatus(rawValue: 0)" not in out.stdout or \
       "daemon: SMAppServiceStatus(rawValue: 0)" not in out.stdout:
        raise SystemExit("SMAppService still registered after app launch:\n" +
                         out.stdout + out.stderr)
    run(["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{SERVICE_LABEL}"],
        check=False, capture=True)
    time.sleep(3)
    job = run(["launchctl", "print", f"gui/{os.getuid()}/{SERVICE_LABEL}"],
              check=False, capture=True)
    if job.returncode != 0 or SERVICE_AGENT not in job.stdout:
        raise SystemExit("service is not running from the user LaunchAgent:\n" +
                         job.stdout + job.stderr)
    print("LaunchAgent:", SERVICE_AGENT)
    return tool


def report_netrb():
    """While macOS's netrb daemon is down, VM starts fail with VMNET_FAILURE.

    The NetworkHost pkill above leaves a fresh connection behind, so launchd
    spawns netrb again on the next VM start; only a still-dead daemon after a
    start needs ./fix-network.sh.
    """
    if run(["pgrep", "-x", "InternetSharing"], check=False, capture=True).stdout.strip():
        return
    print("netrb (InternetSharing) not running: it spawns on the next VM start; "
          "run ./fix-network.sh if starts fail")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sign-identity", default=DEFAULT_SIGN_ID)
    ap.add_argument("--skip-register", action="store_true")
    ap.add_argument("--skip-token", action="store_true")
    ap.add_argument("--keep-register-tool", action="store_true", default=True)
    args = ap.parse_args()
    sign_id = args.sign_identity
    os.makedirs(SERVICE_STATE_DIR, exist_ok=True)
    copy = os.path.join(SERVICE_STATE_DIR, "license-copy.json")
    if os.path.exists(copy):
        os.unlink(copy)
    # The helper may have left a root-owned state dir; move it aside so this
    # run seeds its record before launchd starts the newly signed helper.
    old_helper = HELPER_STATE_DIR + ".old" + str(int(time.time()))
    if os.path.exists(HELPER_STATE_DIR):
        os.rename(HELPER_STATE_DIR, old_helper)
    os.makedirs(os.path.join(HELPER_STATE_DIR, "Licensing"), mode=0o755)

    # ---- target inventory ----
    bundle_paths = [
        APP,
        APP + "/Contents/Helpers/MacVisor VM.app",
        APP + "/Contents/Frameworks/Sparkle.framework",
        APP + "/Contents/Frameworks/Sparkle.framework/Versions/B/Updater.app",
        APP + "/Contents/Frameworks/Sparkle.framework/Versions/B/XPCServices/Downloader.xpc",
        APP + "/Contents/Frameworks/Sparkle.framework/Versions/B/XPCServices/Installer.xpc",
    ]
    # NetworkHost and SharedSupport helpers intentionally stay original-signed:
    # NetworkHost needs its vendor profile's com.apple.vm.networking entitlement.
    macho_paths = [
        APP + "/Contents/MacOS/MacVisor",
        APP + "/Contents/Helpers/MacVisorService",
        APP + "/Contents/Helpers/MacVisorAdminHelper",
        APP + "/Contents/Helpers/MacVisorTPMEngine",
        APP + "/Contents/Helpers/macvisor-cli",
        APP + "/Contents/Helpers/MacVisor VM.app/Contents/MacOS/MacVisorVMRunner",
        APP + "/Contents/Helpers/GPU3D/lib/libdxmt-native.dylib",
        APP + "/Contents/Helpers/GPU3D/lib/libvirglrenderer.1.dylib",
        APP + "/Contents/Helpers/GPU3D/libexec/virgl_render_server",
        APP + "/Contents/Frameworks/Sparkle.framework/Versions/B/Sparkle",
        APP + "/Contents/Frameworks/Sparkle.framework/Versions/B/Autoupdate",
        APP + "/Contents/Frameworks/Sparkle.framework/Versions/B/Updater.app/Contents/MacOS/Updater",
        APP + "/Contents/Frameworks/Sparkle.framework/Versions/B/XPCServices/Downloader.xpc/Contents/MacOS/Downloader",
        APP + "/Contents/Frameworks/Sparkle.framework/Versions/B/XPCServices/Installer.xpc/Contents/MacOS/Installer",
    ]

    # capture original metadata before edits, from the pristine copies where they
    # exist: a rerun would otherwise read entitlements off an already re-signed
    # binary, and a run that once signed without them would stay without them
    version = plistlib.load(open(APP + "/Contents/Info.plist", "rb")).get("CFBundleShortVersionString", "unknown")
    bdir = os.path.join(BACKUP_ROOT, version)
    os.makedirs(bdir, exist_ok=True)

    def bak_of(path):
        return os.path.join(bdir, os.path.relpath(path, APP))

    def ent_cache(path):
        # outside the version tree: a restored app must not carry these
        return os.path.join(BACKUP_ROOT, "ent", os.path.relpath(path, APP)) + ".ent"

    def pristine_binary(path):
        """The pristine counterpart of a file, or of a bundle's main executable
        (backups hold binaries, not bundle seals)."""
        bak = bak_of(path)
        if os.path.isfile(bak):
            return bak
        if os.path.isdir(bak):
            try:
                main = plistlib.load(open(os.path.join(path, "Contents", "Info.plist"), "rb")).get("CFBundleExecutable")
            except (OSError, ValueError):
                return path
            inner = os.path.join(bak, "Contents", "MacOS", main)
            if os.path.exists(inner):
                return inner
        return path

    def ent_of(path):
        """Original entitlements, cached beside the backup on the first run:
        extraction from a live binary that a later run re-signed without
        entitlements would otherwise return nothing."""
        cache = ent_cache(path)
        if os.path.exists(cache):
            return plistlib.load(open(cache, "rb"))
        return extract_entitlements(pristine_binary(path))

    for path in macho_paths + bundle_paths:
        cache = ent_cache(path)
        if os.path.exists(cache):
            continue
        ent = extract_entitlements(path)
        if ent:
            os.makedirs(os.path.dirname(cache), exist_ok=True)
            with open(cache, "wb") as f:
                plistlib.dump(ent, f)

    meta = {}
    for path in macho_paths:
        meta[path] = (extract_identifier(path), clean_entitlements(ent_of(path)))
    bundle_meta = {}
    for path in bundle_paths:
        bundle_meta[path] = (extract_identifier(path), clean_entitlements(ent_of(path)))
    # bundles with a profile get their restricted entitlements back
    profiles = {}
    for rel, name in PROFILE_TARGETS.items():
        path = os.path.join(APP, rel)
        src = os.path.join(PROFILE_ROOT, name)
        if not os.path.exists(src):
            print(f"profile for {rel}: none at profiles/{name}, restricted entitlements stay off")
            continue
        ident, ent = bundle_meta[path]
        ent = profile_entitlements(src, ent)
        bundle_meta[path] = (ident, ent)
        main = plistlib.load(open(path + "/Contents/Info.plist", "rb")).get("CFBundleExecutable")
        if main and main in meta:
            meta[os.path.join(path, "Contents/MacOS", main)] = (ident, ent)
        profiles[path] = src
        print(f"profile for {rel}: profiles/{name}, {sorted(RESTRICTED_ENTITLEMENTS & set(ent))} back on")

    # ---- patch Mach-O files ----
    # Always start from the pristine binary: a second run would otherwise look
    # for strings that the first run already replaced.
    patched = {}
    for path in macho_paths:
        bak = bak_of(path)
        with open(bak if os.path.exists(bak) else path, "rb") as f:
            b = bytearray(f.read())
        try:
            segments, sections, exec_sections = parse_macho(b)
        except ValueError:
            patched[path] = bytes(b)
            print(f"patch team {os.path.basename(path)}: skipped (not thin arm64)")
            continue
        skip = []
        if path.endswith("/MacVisorService"):
            skip = find_runner_builder_skip(b, sections, exec_sections)
            print("runner requirement builder skip offsets:", [hex(x) for r in skip for x in r])
        a, lo, hi = patch_team(b, sections, exec_sections, skip)
        cr = patch_client_requirements(b)
        if path.endswith("/MacVisorService") and cr < len(CLIENT_REQUIREMENTS):
            raise SystemExit(f"only {cr}/{len(CLIENT_REQUIREMENTS)} client requirements found in {path}")
        print(f"client requirements {os.path.basename(path)}: {cr}")
        gate = patch_client_identity_gate(b)
        if path.endswith("/MacVisorService"):
            if gate != 1:
                raise SystemExit(f"client identity gate: {gate} hits in {path}, expected 1")
            print("client identity gate: forced open")
            if patch_self_check(b) != 1:
                raise SystemExit(f"self signature check not found in {path}")
            print("self signature check: forced intact")
        vp = 0
        if path.endswith(("/MacVisorService", "/MacVisorAdminHelper")):
            vp, got = patch_ed25519_branches(path, b, exec_sections)
            print(f"ed25519 bypass {os.path.basename(path)}: got={hex(got) if got else None} patched={vp}")
        if path.endswith("/MacVisorService"):
            print("service storage redirects:", patch_service_storage(b, SERVICE_STATE_DIR))
        elif path.endswith("/MacVisorAdminHelper"):
            print("helper storage redirects:", patch_service_storage(b, HELPER_STATE_DIR))
        patched[path] = bytes(b)
        print(f"patched team {os.path.basename(path)}: ascii={a} low={lo} high={hi}")
        if path.endswith(("/MacVisorService", "/MacVisorAdminHelper")) and vp == 0:
            raise SystemExit(f"failed to patch Ed25519 branch in {path}")

    # ---- backup + write patched binaries ----
    os.makedirs(bdir, exist_ok=True)
    for path, data in patched.items():
        rel = os.path.relpath(path, APP)
        bak = os.path.join(bdir, rel)
        if not os.path.exists(bak):
            os.makedirs(os.path.dirname(bak), exist_ok=True)
            shutil.copy2(path, bak)
        with open(path, "wb") as f:
            f.write(data)
    # backup licensing state once
    if os.path.exists(LICENSING):
        lbak = os.path.join(bdir, "licensing.json.orig")
        if not os.path.exists(lbak):
            shutil.copy2(LICENSING, lbak)

    # ---- codesign: files first, then bundles deepest-first ----
    for path in macho_paths:
        ident, ent = meta[path]
        codesign_path(path, sign_id, ident, ent)
    for path in sorted(bundle_paths, key=lambda p: p.count("/"), reverse=True):
        profile = path + "/Contents/embedded.provisionprofile"
        if os.path.exists(profile):
            os.unlink(profile)
        if path in profiles:
            shutil.copy2(profiles[path], profile)
        # stale stapled notarization ticket from the vendor signature
        ticket = path + "/Contents/CodeResources"
        if os.path.exists(ticket):
            os.unlink(ticket)
        ident, ent = bundle_meta[path]
        codesign_path(path, sign_id, ident, ent)
    subprocess.run(["xattr", "-cr", APP], check=False)
    print("re-signed", len(macho_paths), "files and", len(bundle_paths), "bundles with", sign_id)
    lsr = ("/System/Library/Frameworks/CoreServices.framework/Frameworks/"
           "LaunchServices.framework/Support/lsregister")
    run([lsr, "-u", APP], check=False, capture=True)
    run([lsr, "-f", APP], check=False, capture=True)

    # ---- token ----
    if not args.skip_token:
        seed_license()
        forge_license_token(LICENSING)
        shutil.copy2(LICENSING, os.path.join(HELPER_STATE_DIR, "Licensing", "licensing.json"))

    # ---- service registration ----
    if not args.skip_register:
        tool = register_services(sign_id)
        if not args.skip_token:
            # A still-running vendor helper can overwrite the token while the
            # app launches; the daemon is unregistered by now, so write it last.
            forge_license_token(LICENSING)
            shutil.copy2(LICENSING, os.path.join(HELPER_STATE_DIR, "Licensing", "licensing.json"))
            run(["launchctl", "kickstart", "-k", f"gui/{os.getuid()}/{SERVICE_LABEL}"],
                check=False, capture=True)
            time.sleep(2)
        print("launched", APP)
        report_netrb()


if __name__ == "__main__":
    main()
