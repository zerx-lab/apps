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

# The service must run from the user LaunchAgent with an absolute program path.
# A submitted SMAppService job stores BundleProgram relative to the app bundle
# and fails to resolve after reboot (launchd copy_bundle_path error 0x6f).
SERVICE_LABEL="com.scaleninja.macvisor.service"
SERVICE_PLIST="$HOME/Library/LaunchAgents/$SERVICE_LABEL.plist"
if launchctl print "gui/$(id -u)/$SERVICE_LABEL" 2>&1 | grep -q "path = $SERVICE_PLIST"; then
	echo "service: LaunchAgent $SERVICE_PLIST"
else
	echo "service: NOT running from $SERVICE_PLIST (run patch_macvisor.py)" >&2
	exit 1
fi

# vmnet health: netrb owns the networks, the host holds the socket.  Either
# missing means VM starts end in VMNET_FAILURE / a 20 s start timeout.
pgrep -x InternetSharing >/dev/null && echo "netrb ok" || echo "netrb down: run ./fix-network.sh"
pgrep -f "$APP/Contents/Helpers/MacVisorNetworkHost.app" >/dev/null \
	&& echo "network host ok" || echo "network host not running (it starts with a VM)"
