#!/bin/bash
#
# install-mac.sh — set up nightly backups of the SenseCAP Weather Pi to this Mac.
#
# Run on the Mac, as yourself (not sudo), from a clone of this repo:
#   bash scripts/pi_backup/install-mac.sh
#
# What it does:
#   1. Installs sensecap-backup-archive.sh on the Pi as
#      /usr/local/sbin/sensecap-backup-archive (root-owned, 0755), over SSH.
#      This needs passwordless sudo for your SSH user on the Pi.
#   2. Copies pull-pi-backup.sh to
#      ~/Library/Application Support/SenseCAPPiBackup/, so the scheduled job
#      doesn't depend on this repo clone staying where it is.
#   3. Takes the first backup straight away.
#   4. Installs ~/Library/LaunchAgents/org.davemercer.sensecap-pi-backup.plist,
#      which runs it hourly (it takes a backup at most once every 20 hours),
#      and loads it.
#
# Re-running is safe: it replaces all three files with the current versions.
# Undo with uninstall-mac.sh (backups already taken are kept).
#
# Options:
#   --host NAME   SSH host of the Pi (default: dmercer-server-rpi-1)
set -euo pipefail

#: SSH host of the Pi; overridden with --host.
PI_HOST="dmercer-server-rpi-1"

while [[ $# -gt 0 ]]; do
    case "$1" in
        --host) PI_HOST="$2"; shift 2 ;;
        -h|--help) sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "Unknown option: $1" >&2; exit 1 ;;
    esac
done

#: This script's own directory, where the other files are.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

#: launchd job label, also the plist's file name.
LABEL="org.davemercer.sensecap-pi-backup"

#: Where the pull script is installed on this Mac.
APP_DIR="$HOME/Library/Application Support/SenseCAPPiBackup"

#: Where the launchd job is installed.
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

if [[ $EUID -eq 0 ]]; then
    echo "Run this as yourself, not with sudo: the backups and the scheduled job belong to your user." >&2
    exit 1
fi

echo "==> Installing sensecap-backup-archive on $PI_HOST ..."
scp -q "$SCRIPT_DIR/sensecap-backup-archive.sh" "$PI_HOST:/tmp/sensecap-backup-archive.sh"
ssh -o BatchMode=yes "$PI_HOST" \
    'sudo -n install -o root -g root -m 0755 /tmp/sensecap-backup-archive.sh /usr/local/sbin/sensecap-backup-archive && rm -f /tmp/sensecap-backup-archive.sh'

echo "==> Installing the pull script in $APP_DIR ..."
mkdir -p "$APP_DIR"
install -m 0755 "$SCRIPT_DIR/pull-pi-backup.sh" "$APP_DIR/pull-pi-backup.sh"

# The first backup is taken before the job is loaded, so the job's own
# at-load run finds a fresh backup and does nothing, rather than racing it.
echo "==> Taking the first backup ..."
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
PI_HOST="$PI_HOST" "$APP_DIR/pull-pi-backup.sh" --force

echo "==> Installing and loading $PLIST ..."
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
sed -e "s#@@SCRIPT@@#$APP_DIR/pull-pi-backup.sh#" \
    -e "s#@@PI_HOST@@#$PI_HOST#" \
    -e "s#@@LOG@@#$HOME/Library/Logs/sensecap-pi-backup.launchd.log#" \
    "$SCRIPT_DIR/$LABEL.plist" > "$PLIST"
launchctl bootstrap "gui/$(id -u)" "$PLIST"

echo
echo "Done. Backups go to ~/Backups/$PI_HOST, checked hourly, at most one per 20 hours, kept 30 days."
echo "Log: ~/Library/Logs/sensecap-pi-backup.log"
