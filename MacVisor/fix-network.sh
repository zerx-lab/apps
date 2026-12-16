#!/bin/sh
# Recover MacVisor VM networking after macOS's netrb daemon died.
#
# vmnet networks belong to /usr/libexec/InternetSharing, the job
# system/com.apple.NetworkSharing.  When it aborts, the live
# MacVisorNetworkHost keeps a dead XPC connection and every custom-network
# reservation fails with VMNET_FAILURE; VM starts then time out or report
# "couldn't provide the network".  launchd starts netrb on demand, but only a
# fresh connection reaches it, so recycling the network host is the fix that
# needs no root (kickstarting the system job is denied by SIP without sudo).
#
# Usage: fix-network.sh [vm ...]    start those VMs once recovered
set -u
APP="/Applications/MacVisor.app"
CLI="$APP/Contents/Helpers/macvisor-cli"
SVC="gui/$(id -u)/com.scaleninja.macvisor.service"

if pgrep -f "$APP/Contents/Helpers/MacVisor VM.app/Contents/MacOS/MacVisorVMRunner" >/dev/null; then
	echo "note: a VM is running and loses its network until the host is back"
fi

if pgrep -x InternetSharing >/dev/null; then
	echo "netrb: running"
else
	echo "netrb: down (InternetSharing crashed or stopped)"
fi

if pgrep -f "$APP/Contents/Helpers/MacVisorNetworkHost.app" >/dev/null; then
	echo "recycling the network host"
	pkill -f "$APP/Contents/Helpers/MacVisorNetworkHost.app" || true
	sleep 2
fi
launchctl kickstart -k "$SVC" >/dev/null 2>&1 || true
sleep 2

for vm in "$@"; do
	echo "starting $vm"
	"$CLI" start "$vm"
done

if pgrep -x InternetSharing >/dev/null; then
	echo "netrb: running"
else
	echo "netrb: still down; start a VM to spawn it, else reboot"
fi
