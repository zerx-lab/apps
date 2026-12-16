#!/bin/bash
set -euo pipefail
APP="/Applications/MacVisor.app"

codesign --verify --strict --verbose=2 "$APP"

JSON="$("$APP/Contents/Helpers/macvisor-cli" license --json)"
printf '%s\n' "$JSON"

python3 - "$JSON" <<'EOF'
import json, sys
r = json.loads(sys.argv[1])["result"]
assert r["phase"] == "licensed", r["phase"]
assert r["isEntitled"] is True
assert r["tier"] == "one-time"
assert r["licenseExpiresAt"].startswith("2100-")
print("license ok:", r["phase"], r["tier"], r["licenseExpiresAt"])
EOF

"$APP/Contents/MacOS/mvzPatchRegister" status

# vmnet health: netrb owns the networks, the host holds the socket.  Either
# missing means VM starts end in VMNET_FAILURE / a 20 s start timeout.
pgrep -x InternetSharing >/dev/null && echo "netrb ok" || echo "netrb down: run ./fix-network.sh"
pgrep -f "$APP/Contents/Helpers/MacVisorNetworkHost.app" >/dev/null \
	&& echo "network host ok" || echo "network host not running (it starts with a VM)"
