#!/usr/bin/env bash
#
# uninstall.sh — remove a SenseCAP Weather Poller install created by
# install.sh.
#
# What it does:
#   1. Stops and disables the sensecap-poller systemd service, then
#      deletes its unit file.
#   2. Deletes the deployed install directory (default /opt/sensecap-weather).
#   3. Deletes /etc/sensecap-weather (including poller.ini — your SenseCAP
#      credentials) and /var/log/sensecap-weather.
#   4. Deletes /var/tmp/SenseCAP.data and its status file, since they're
#      only meaningful while this daemon is installed.
#   5. Removes the "sensecap" system account (or whatever --service-user
#      it was installed with), unless --keep-service-user is given.
#
# This asks for confirmation before deleting anything (skip with -y/--yes).
# Pass --keep-config PATH to save a copy of poller.ini there first, in case
# you want your credentials back for a future reinstall.
#
# Usage:
#   sudo bash daemons/poller/installer/uninstall.sh
#   sudo bash daemons/poller/installer/uninstall.sh --keep-config ~/poller.ini.bak -y
#
# Options:
#   --install-dir DIR        Where the app was deployed (default: /opt/sensecap-weather)
#   --service-user NAME       System account the daemon runs as (default: sensecap)
#   --keep-config PATH         Copy poller.ini here before deleting it
#   --keep-service-user          Don't remove the system account
#   -y, --yes                      Don't prompt for confirmation
#   -h, --help                       Show this help
set -euo pipefail

# ---------------------------------------------------------------------------
# Defaults / argument parsing
# ---------------------------------------------------------------------------
INSTALL_DIR="/opt/sensecap-weather"
SERVICE_USER="sensecap"
KEEP_CONFIG_PATH=""
KEEP_SERVICE_USER=0
ASSUME_YES=0

usage() { awk '/^#!/{next} /^set -euo pipefail/{exit} {sub(/^# ?/,""); print}' "$0"; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --install-dir) INSTALL_DIR="$2"; shift 2 ;;
        --service-user) SERVICE_USER="$2"; shift 2 ;;
        --keep-config) KEEP_CONFIG_PATH="$2"; shift 2 ;;
        --keep-service-user) KEEP_SERVICE_USER=1; shift ;;
        -y|--yes) ASSUME_YES=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage; exit 1 ;;
    esac
done

log()  { echo -e "\033[1;32m==>\033[0m $*"; }
warn() { echo -e "\033[1;33m==> WARNING:\033[0m $*" >&2; }
die()  { echo -e "\033[1;31m==> ERROR:\033[0m $*" >&2; exit 1; }

# ---------------------------------------------------------------------------
# Sanity checks
# ---------------------------------------------------------------------------
if [[ $EUID -ne 0 ]]; then
    die "Must be run as root (try: sudo bash $0 ...)"
fi

SERVICE_UNIT_PATH="/etc/systemd/system/sensecap-poller.service"
CONFIG_DIR="/etc/sensecap-weather"
CONFIG_FILE="$CONFIG_DIR/poller.ini"
LOG_DIR_PATH="/var/log/sensecap-weather"
DATA_FILE="/var/tmp/SenseCAP.data"
STATUS_FILE="/var/tmp/sensecap-poller.status.json"

INSTALL_DIR_EXISTS=0
[[ -d "$INSTALL_DIR" ]] && INSTALL_DIR_EXISTS=1
SERVICE_UNIT_EXISTS=0
[[ -e "$SERVICE_UNIT_PATH" ]] && SERVICE_UNIT_EXISTS=1

# ---------------------------------------------------------------------------
# Show what's about to happen and confirm
# ---------------------------------------------------------------------------
echo "This will:"
if [[ "$SERVICE_UNIT_EXISTS" -eq 1 ]]; then
    echo "  - Stop, disable, and delete the sensecap-poller systemd service"
else
    echo "  - (no sensecap-poller service found — nothing to stop)"
fi
if [[ "$INSTALL_DIR_EXISTS" -eq 1 ]]; then
    echo "  - Delete $INSTALL_DIR (daemon code)"
else
    echo "  - (install directory $INSTALL_DIR not found — nothing to delete there)"
fi
echo "  - Delete $CONFIG_DIR (config, including your SenseCAP credentials)"
echo "  - Delete $LOG_DIR_PATH (logs)"
echo "  - Delete $DATA_FILE and $STATUS_FILE"
[[ -n "$KEEP_CONFIG_PATH" && -f "$CONFIG_FILE" ]] && \
    echo "  - Back up poller.ini to $KEEP_CONFIG_PATH first"
if [[ "$KEEP_SERVICE_USER" -ne 1 ]]; then
    echo "  - Remove the '$SERVICE_USER' system account"
fi
echo

if [[ "$ASSUME_YES" -ne 1 ]]; then
    read -rp "Proceed? [y/N] " REPLY
    [[ "$REPLY" =~ ^[Yy]$ ]] || { echo "Aborted — nothing was changed."; exit 0; }
fi

# ---------------------------------------------------------------------------
# Back up poller.ini if requested
# ---------------------------------------------------------------------------
if [[ -n "$KEEP_CONFIG_PATH" && -f "$CONFIG_FILE" ]]; then
    log "Backing up poller.ini to $KEEP_CONFIG_PATH ..."
    mkdir -p "$(dirname "$KEEP_CONFIG_PATH")"
    cp "$CONFIG_FILE" "$KEEP_CONFIG_PATH"
    chmod 600 "$KEEP_CONFIG_PATH" || true
fi

# ---------------------------------------------------------------------------
# Stop/disable/delete the systemd service
# ---------------------------------------------------------------------------
if command -v systemctl >/dev/null 2>&1; then
    log "Stopping and disabling sensecap-poller ..."
    systemctl disable --now sensecap-poller >/dev/null 2>&1 || true
fi
if [[ "$SERVICE_UNIT_EXISTS" -eq 1 ]]; then
    rm -f "$SERVICE_UNIT_PATH"
    systemctl daemon-reload >/dev/null 2>&1 || true
fi

# ---------------------------------------------------------------------------
# Delete deployed code, config, logs, and runtime files
# ---------------------------------------------------------------------------
if [[ "$INSTALL_DIR_EXISTS" -eq 1 ]]; then
    log "Removing $INSTALL_DIR ..."
    rm -rf "$INSTALL_DIR"
fi

log "Removing $CONFIG_DIR ..."
rm -rf "$CONFIG_DIR"

log "Removing $LOG_DIR_PATH ..."
rm -rf "$LOG_DIR_PATH"

log "Removing $DATA_FILE and $STATUS_FILE ..."
rm -f "$DATA_FILE" "$STATUS_FILE"

# ---------------------------------------------------------------------------
# Optional: remove the service account
# ---------------------------------------------------------------------------
if [[ "$KEEP_SERVICE_USER" -ne 1 ]] && id -u "$SERVICE_USER" >/dev/null 2>&1; then
    log "Removing system account '$SERVICE_USER' ..."
    userdel "$SERVICE_USER" >/dev/null 2>&1 || warn "Couldn't remove user '$SERVICE_USER' — remove it manually if desired."
fi

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
echo
log "Uninstall complete."
[[ -n "$KEEP_CONFIG_PATH" && -f "$KEEP_CONFIG_PATH" ]] && \
    echo "  Your poller.ini was saved to: $KEEP_CONFIG_PATH"
