#!/bin/bash
#
# uninstall-mac.sh — stop the nightly Pi backups set up by install-mac.sh.
#
# Unloads and deletes the launchd job and the installed pull script on this
# Mac, and deletes /usr/local/sbin/sensecap-backup-archive from the Pi.
# Backups already taken (~/Backups/<host>) and the log are kept; delete
# them yourself if you no longer want them.
#
# Usage: bash scripts/pi_backup/uninstall-mac.sh [--host NAME]
set -euo pipefail

#: SSH host of the Pi; overridden with --host.
PI_HOST="dmercer-server-rpi-1"
[[ "${1:-}" == "--host" ]] && PI_HOST="$2"

#: launchd job label, also the plist's file name.
LABEL="org.davemercer.sensecap-pi-backup"

launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist"
rm -f "$HOME/Library/Application Support/SenseCAPPiBackup/pull-pi-backup.sh"
rmdir "$HOME/Library/Application Support/SenseCAPPiBackup" 2>/dev/null || true
echo "Removed the scheduled job from this Mac."

if ssh -o BatchMode=yes -o ConnectTimeout=15 "$PI_HOST" 'sudo -n rm -f /usr/local/sbin/sensecap-backup-archive'; then
    echo "Removed sensecap-backup-archive from $PI_HOST."
else
    echo "Couldn't reach $PI_HOST; delete /usr/local/sbin/sensecap-backup-archive there yourself." >&2
fi
echo "Backups in ~/Backups/$PI_HOST were kept."
