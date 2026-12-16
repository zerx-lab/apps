#!/bin/bash
set -euo pipefail
APP="${1:-/Applications/GotEmail.app}"
BIN="$APP/Contents/MacOS/GotEmail"

codesign --verify --deep --strict --verbose=2 "$APP"

TMP="$(mktemp /tmp/gotemail-arm64.XXXXXX)"
trap 'rm -f "$TMP"' EXIT
lipo "$BIN" -thin arm64 -output "$TMP" >/dev/null

python3 - "$TMP" <<'EOF'
import sys
d = open(sys.argv[1], "rb").read()
expected = {
    0x1af0c8: ("000080d221008052c0035fd6", "LicenseManager.access"),
    0x1b4230: ("ffd209a9", "LicenseManager._status"),
    0xcaa278: ("1f2003d5", "Onboarding license step"),
}
for off, (hexdata, name) in expected.items():
    got = d[off:off + len(bytes.fromhex(hexdata))].hex()
    assert got == hexdata, f"{name} @ {off:#x}: got {got}, want {hexdata}"
    print(f"{name}: ok")
EOF

codesign -dv --verbose=2 "$APP" 2>&1 | grep -E 'Identifier=|Format=|Signature=' || true
echo "GotEmail patch verified"
