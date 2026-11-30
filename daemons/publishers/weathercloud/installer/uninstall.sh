#!/usr/bin/env bash
#
# uninstall.sh — remove a SenseCAP Weathercloud Publisher install
# created by install.sh.
#
# What it does:
#   1. Stops and disables the sensecap-weathercloud-publisher systemd service, then
#      deletes its unit file.
#   2. Deletes this daemon's own code subtree
#      ($INSTALL_DIR/daemons/publishers/weathercloud).
#   3. Deletes weathercloud_publisher.ini (your Weathercloud credentials)
#      and this daemon's own log/status/state files.
#   4. Removes the "sensecap" system account (or whatever --service-user
#      it was installed with), unless --keep-service-user is given.
#
# Sharing a host with the poller: $INSTALL_DIR/daemons/include,
# $CONFIG_DIR (/etc/sensecap-weather), $LOG_DIR_PATH
# (/var/log/sensecap-weather), and the service account are all shared with
# every other SenseCAP Weather daemon that might be installed on this host
# (daemons/README.md) — unlike the resources this daemon owns outright
# (its own code subtree, its own config file, its own log/status/state
# files, all deleted unconditionally above), those shared resources are
# only torn all the way down if this turns out to be the *last* SenseCAP
# daemon installed (detected below by checking for any other
# "sensecap-*.service" systemd unit) — otherwise a sibling daemon (e.g.
# the poller) would be left with its config/logs/service account pulled
# out from under it. This never touches /var/tmp/SenseCAP.data or its
# status file — that file belongs to the poller, not this daemon.
#
# This asks for confirmation before deleting anything (skip with -y/--yes).
# Pass --keep-config PATH to save a copy of weathercloud_publisher.ini there first,
# in case you want your credentials back for a future reinstall.
#
# Usage:
#   sudo bash daemons/publishers/weathercloud/installer/uninstall.sh
#   sudo bash daemons/publishers/weathercloud/installer/uninstall.sh --keep-config ~/weathercloud_publisher.ini.bak -y
#
# Options:
#   --install-dir DIR        Where the app was deployed (default: /opt/sensecap-weather)
#   --service-user NAME       System account the daemon runs as (default: sensecap)
#   --keep-config PATH         Copy weathercloud_publisher.ini here before deleting it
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

SERVICE_UNIT_PATH="/etc/systemd/system/sensecap-weathercloud-publisher.service"
CONFIG_DIR="/etc/sensecap-weather"
CONFIG_FILE="$CONFIG_DIR/weathercloud_publisher.ini"
LOG_DIR_PATH="/var/log/sensecap-weather"
DAEMON_SUBTREE="$INSTALL_DIR/daemons/publishers/weathercloud"
STATUS_FILE="/var/tmp/sensecap-weathercloud-publisher.status.json"
STATE_FILE="/var/tmp/sensecap-weathercloud-publisher.published.json"
DAILY_RAIN_STATE_FILE="/var/tmp/sensecap-weathercloud-publisher.dailyrain.json"

# ---------------------------------------------------------------------------
# Detect whether any other SenseCAP daemon is still installed (see the
# header comment above for why this matters) — every daemon in this repo
# installs a "sensecap-<name>.service" unit, so this check generalizes to
# daemons added after this one without needing to name them here.
# ---------------------------------------------------------------------------
THIS_UNIT_NAME="$(basename "$SERVICE_UNIT_PATH")"
OTHER_UNITS=()
if [[ -d /etc/systemd/system ]]; then
    while IFS= read -r -d '' unit; do
        OTHER_UNITS+=("$(basename "$unit")")
    done < <(find /etc/systemd/system -maxdepth 1 -name 'sensecap-*.service' ! -name "$THIS_UNIT_NAME" -print0 2>/dev/null)
fi
LAST_DAEMON=1
[[ "${#OTHER_UNITS[@]}" -gt 0 ]] && LAST_DAEMON=0

INSTALL_DIR_EXISTS=0
[[ -d "$INSTALL_DIR" ]] && INSTALL_DIR_EXISTS=1
SERVICE_UNIT_EXISTS=0
[[ -e "$SERVICE_UNIT_PATH" ]] && SERVICE_UNIT_EXISTS=1

# ---------------------------------------------------------------------------
# Show what's about to happen and confirm
# ---------------------------------------------------------------------------
echo "This will:"
if [[ "$SERVICE_UNIT_EXISTS" -eq 1 ]]; then
    echo "  - Stop, disable, and delete the sensecap-weathercloud-publisher systemd service"
else
    echo "  - (no sensecap-weathercloud-publisher service found — nothing to stop)"
fi
if [[ -d "$DAEMON_SUBTREE" ]]; then
    echo "  - Delete $DAEMON_SUBTREE (this daemon's own code)"
fi
echo "  - Delete $CONFIG_FILE (your Weathercloud credentials)"
echo "  - Delete $LOG_DIR_PATH/sensecap-weathercloud-publisher*.log, $STATUS_FILE, $STATE_FILE, and $DAILY_RAIN_STATE_FILE"
if [[ "$LAST_DAEMON" -eq 1 ]]; then
    echo "  - No other SenseCAP daemon appears to be installed, so also:"
    [[ "$INSTALL_DIR_EXISTS" -eq 1 ]] && echo "      - Delete the rest of $INSTALL_DIR (shared code, e.g. daemons/include)"
    echo "      - Delete $CONFIG_DIR and $LOG_DIR_PATH entirely"
    [[ "$KEEP_SERVICE_USER" -ne 1 ]] && echo "      - Remove the '$SERVICE_USER' system account"
else
    echo "  - Other SenseCAP daemons are still installed (${OTHER_UNITS[*]}), so $INSTALL_DIR," \
         "$CONFIG_DIR, $LOG_DIR_PATH, and the '$SERVICE_USER' account will be left in place."
fi
[[ -n "$KEEP_CONFIG_PATH" && -f "$CONFIG_FILE" ]] && \
    echo "  - Back up weathercloud_publisher.ini to $KEEP_CONFIG_PATH first"
echo

if [[ "$ASSUME_YES" -ne 1 ]]; then
    read -rp "Proceed? [y/N] " REPLY
    [[ "$REPLY" =~ ^[Yy]$ ]] || { echo "Aborted — nothing was changed."; exit 0; }
fi

# ---------------------------------------------------------------------------
# Back up weathercloud_publisher.ini if requested
# ---------------------------------------------------------------------------
if [[ -n "$KEEP_CONFIG_PATH" && -f "$CONFIG_FILE" ]]; then
    log "Backing up weathercloud_publisher.ini to $KEEP_CONFIG_PATH ..."
    mkdir -p "$(dirname "$KEEP_CONFIG_PATH")"
    cp "$CONFIG_FILE" "$KEEP_CONFIG_PATH"
    chmod 600 "$KEEP_CONFIG_PATH" || true
fi

# ---------------------------------------------------------------------------
# Stop/disable/delete the systemd service
# ---------------------------------------------------------------------------
if command -v systemctl >/dev/null 2>&1; then
    log "Stopping and disabling sensecap-weathercloud-publisher ..."
    systemctl disable --now sensecap-weathercloud-publisher >/dev/null 2>&1 || true
fi
if [[ "$SERVICE_UNIT_EXISTS" -eq 1 ]]; then
    rm -f "$SERVICE_UNIT_PATH"
    systemctl daemon-reload >/dev/null 2>&1 || true
fi

# ---------------------------------------------------------------------------
# Delete this daemon's own code, config, logs, and runtime files —
# unconditionally safe regardless of what else is installed, since nothing
# else in this repo reads from any of these paths.
# ---------------------------------------------------------------------------
if [[ -d "$DAEMON_SUBTREE" ]]; then
    log "Removing $DAEMON_SUBTREE ..."
    rm -rf "$DAEMON_SUBTREE"
    rmdir "$INSTALL_DIR/daemons/publishers" 2>/dev/null || true
fi

log "Removing $CONFIG_FILE ..."
rm -f "$CONFIG_FILE"

log "Removing $LOG_DIR_PATH/sensecap-weathercloud-publisher*.log ..."
rm -f "$LOG_DIR_PATH"/sensecap-weathercloud-publisher.log "$LOG_DIR_PATH"/sensecap-weathercloud-publisher-*.log

log "Removing $STATUS_FILE, $STATE_FILE, and $DAILY_RAIN_STATE_FILE ..."
rm -f "$STATUS_FILE" "$STATE_FILE" "$DAILY_RAIN_STATE_FILE"

# ---------------------------------------------------------------------------
# Delete shared resources too, but only if this was the last SenseCAP
# daemon installed — see the header comment above.
# ---------------------------------------------------------------------------
if [[ "$LAST_DAEMON" -eq 1 ]]; then
    if [[ "$INSTALL_DIR_EXISTS" -eq 1 ]]; then
        log "No other SenseCAP daemon appears to be installed — removing the rest of $INSTALL_DIR ..."
        rm -rf "$INSTALL_DIR"
    fi

    log "Removing $CONFIG_DIR ..."
    rm -rf "$CONFIG_DIR"

    log "Removing $LOG_DIR_PATH ..."
    rm -rf "$LOG_DIR_PATH"

    if [[ "$KEEP_SERVICE_USER" -ne 1 ]] && id -u "$SERVICE_USER" >/dev/null 2>&1; then
        log "Removing system account '$SERVICE_USER' ..."
        userdel "$SERVICE_USER" >/dev/null 2>&1 || warn "Couldn't remove user '$SERVICE_USER' — remove it manually if desired."
    fi
else
    log "Other SenseCAP daemons are still installed (${OTHER_UNITS[*]}) — leaving" \
        "$INSTALL_DIR, $CONFIG_DIR, $LOG_DIR_PATH, and the '$SERVICE_USER' account in place."
fi

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
echo
log "Uninstall complete."
[[ -n "$KEEP_CONFIG_PATH" && -f "$KEEP_CONFIG_PATH" ]] && \
    echo "  Your weathercloud_publisher.ini was saved to: $KEEP_CONFIG_PATH"
