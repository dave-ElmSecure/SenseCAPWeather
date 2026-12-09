#!/usr/bin/env bash
#
# install.sh — install the SenseCAP ntfy Notifier daemon
# on Ubuntu 26 Server (or any systemd-based Debian/Ubuntu host).
#
# What it does:
#   1. Installs python3 (stdlib only — no pip packages needed, matching
#      the rest of this repo).
#   2. Syntax-checks daemons/include/src and
#      daemons/notifier/src.
#   3. Creates an unprivileged system account (default: "sensecap" — the
#      same default the SenseCAP Poller installer uses, since both
#      daemons are designed to share one host-wide account; see "Sharing
#      a host with the poller" below) that the daemon runs as.
#   4. Deploys a clean copy of the whole daemons/ tree to an install
#      directory (default /opt/sensecap-weather) — not just this
#      daemon's own subtree, same reasoning as
#      daemons/poller/installer/install.sh: this daemon's own
#      sys.path setup expects daemons/include to sit alongside it at a
#      fixed relative location.
#   5. Creates /etc/sensecap-weather/notifier.ini from the example
#      template, prompting for the ntfy topic/server/access token, the
#      stale-reading threshold and (optionally) the station position for
#      National Weather Service alerts, then locks the file down to be readable only
#      by the service account.
#   6. Creates /var/log/sensecap-weather, owned by the service account
#      (reused as-is if the poller has already created it).
#   7. Installs a systemd unit (sensecap-notifier.service), enables
#      it, and starts it.
#
# Re-running is safe — it re-syncs code changes without touching an
# already-configured notifier.ini, and without touching any of this
# daemon's own runtime state under /var/tmp either (the alert-state
# file) — only uninstall.sh deletes that, so a reinstall/upgrade doesn't
# re-send an alert already sent.
#
# If any step fails, everything this run created is undone (daemons/
# REQUIREMENTS.md: "A failed install will undo any changes made up to the
# failure") — see rollback() below.
#
# Sharing a host with the poller: /opt/sensecap-weather,
# /etc/sensecap-weather, and /var/log/sensecap-weather are host-wide,
# shared by every SenseCAP Weather daemon (daemons/README.md) — installing
# this daemon after the poller reuses what the poller's installer already
# created (service account, install dir, config dir, log dir) rather than
# creating a second, conflicting copy. Uninstalling is the corresponding
# concern uninstall.sh has to get right — see its own header comment.
#
# Usage (from a clone of this repo):
#   sudo bash daemons/notifier/installer/install.sh
#
# Options:
#   --install-dir DIR       Where to deploy the app (default: /opt/sensecap-weather)
#   --source-dir DIR        Local repo checkout to deploy from (default:
#                            auto-detected from this script's own location)
#   --repo-url URL          Instead of --source-dir, git clone this URL to
#                            use as the source (requires network/auth access)
#   --branch NAME            Branch to clone with --repo-url (default: main)
#   --service-user NAME       System account to run the daemon as (default: sensecap)
#   --topic NAME              ntfy topic to notify — skips its prompt
#   --server URL              ntfy server (default https://ntfy.sh) — skips its prompt
#   --token TOKEN             ntfy access token, for a protected topic — skips its prompt
#   --stale-minutes N         Minutes without a reading before alerting
#                              (min 15, default 30) — skips its prompt
#   --nws-latitude LAT        Station latitude, to turn on NWS alerts
#   --nws-longitude LON       Station longitude (both needed) — skip the prompt
#   --non-interactive                    Never prompt; leave any value not given
#                                         via the flags above as a placeholder
#   -h, --help                            Show this help
set -euo pipefail

# ---------------------------------------------------------------------------
# Defaults / argument parsing
# ---------------------------------------------------------------------------
INSTALL_DIR="/opt/sensecap-weather"
SOURCE_DIR=""
REPO_URL=""
BRANCH="main"
SERVICE_USER="sensecap"
NON_INTERACTIVE=0
TOPIC=""
SERVER=""
TOKEN=""
STALE_MINUTES=""
NWS_LATITUDE=""
NWS_LONGITUDE=""

MIN_STALE_MINUTES=15

usage() { awk '/^#!/{next} /^set -euo pipefail/{exit} {sub(/^# ?/,""); print}' "$0"; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --install-dir) INSTALL_DIR="$2"; shift 2 ;;
        --source-dir) SOURCE_DIR="$2"; shift 2 ;;
        --repo-url) REPO_URL="$2"; shift 2 ;;
        --branch) BRANCH="$2"; shift 2 ;;
        --service-user) SERVICE_USER="$2"; shift 2 ;;
        --topic) TOPIC="$2"; shift 2 ;;
        --server) SERVER="$2"; shift 2 ;;
        --token) TOKEN="$2"; shift 2 ;;
        --stale-minutes) STALE_MINUTES="$2"; shift 2 ;;
        --nws-latitude) NWS_LATITUDE="$2"; shift 2 ;;
        --nws-longitude) NWS_LONGITUDE="$2"; shift 2 ;;
        --non-interactive) NON_INTERACTIVE=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage; exit 1 ;;
    esac
done

log()  { echo -e "\033[1;32m==>\033[0m $*"; }
warn() { echo -e "\033[1;33m==> WARNING:\033[0m $*" >&2; }
die()  { echo -e "\033[1;31m==> ERROR:\033[0m $*" >&2; exit 1; }

# ---------------------------------------------------------------------------
# Rollback bookkeeping — daemons/REQUIREMENTS.md: "A failed install will
# undo any changes made up to the failure." Each step below flips one of
# these flags only once it has actually made a change, so rollback() only
# undoes what this run really did — in particular, if the poller (or any
# other SenseCAP daemon) already created the shared service account/
# install dir/config dir/log dir, the corresponding *_PREEXISTED flag below
# ends up 1 and rollback leaves that shared resource alone.
# ---------------------------------------------------------------------------
CREATED_SERVICE_USER=0
INSTALL_DIR_PREEXISTED=0
CONFIG_DIR_PREEXISTED=0
LOG_DIR_PREEXISTED=0
INSTALLED_SERVICE_UNIT=0
ENABLED_SERVICE=0
INSTALL_SUCCEEDED=0

SERVICE_UNIT_PATH="/etc/systemd/system/sensecap-notifier.service"
CONFIG_DIR="/etc/sensecap-weather"
CONFIG_FILE="$CONFIG_DIR/notifier.ini"
LOG_DIR_PATH="/var/log/sensecap-weather"

rollback() {
    [[ "$INSTALL_SUCCEEDED" -eq 1 ]] && return
    warn "Install failed — undoing changes made so far ..."

    if [[ "$ENABLED_SERVICE" -eq 1 ]]; then
        systemctl disable --now sensecap-notifier >/dev/null 2>&1 || true
    fi
    if [[ "$INSTALLED_SERVICE_UNIT" -eq 1 ]]; then
        rm -f "$SERVICE_UNIT_PATH"
        systemctl daemon-reload >/dev/null 2>&1 || true
    fi
    if [[ "$LOG_DIR_PREEXISTED" -eq 0 ]]; then
        rm -rf "$LOG_DIR_PATH"
    fi
    if [[ "$CONFIG_DIR_PREEXISTED" -eq 0 ]]; then
        rm -rf "$CONFIG_DIR"
    fi
    if [[ "$INSTALL_DIR_PREEXISTED" -eq 0 ]]; then
        rm -rf "$INSTALL_DIR"
    fi
    if [[ "$CREATED_SERVICE_USER" -eq 1 ]]; then
        userdel "$SERVICE_USER" >/dev/null 2>&1 || true
    fi
    warn "Rollback complete — the host should be back to its pre-install state."
}
trap rollback EXIT

# ---------------------------------------------------------------------------
# Sanity checks
# ---------------------------------------------------------------------------
if [[ $EUID -ne 0 ]]; then
    die "Must be run as root (try: sudo bash $0 ...)"
fi

if ! command -v apt-get >/dev/null 2>&1; then
    die "This script targets Debian/Ubuntu (needs apt-get)."
fi

if ! command -v systemctl >/dev/null 2>&1; then
    die "This script requires systemd (needs systemctl)."
fi

if [[ -r /etc/os-release ]]; then
    . /etc/os-release
    if [[ "${ID:-}" != "ubuntu" && "${ID_LIKE:-}" != *debian* ]]; then
        warn "This doesn't look like Ubuntu/Debian (\$ID=${ID:-unknown}) — continuing anyway."
    fi
fi

if [[ -n "$STALE_MINUTES" && "$STALE_MINUTES" -lt "$MIN_STALE_MINUTES" ]]; then
    die "--stale-minutes must be at least $MIN_STALE_MINUTES."
fi

# A decimal number, optionally signed: what [nws] latitude/longitude take
# (config.py range-checks them when the daemon starts).
COORDINATE_RE='^-?[0-9]+(\.[0-9]+)?$'
if [[ -n "$NWS_LATITUDE$NWS_LONGITUDE" ]]; then
    [[ "$NWS_LATITUDE" =~ $COORDINATE_RE && "$NWS_LONGITUDE" =~ $COORDINATE_RE ]] \
        || die "--nws-latitude and --nws-longitude must both be given, as decimal degrees."
fi

# ---------------------------------------------------------------------------
# Resolve the source tree to deploy from
# ---------------------------------------------------------------------------
if [[ -n "$REPO_URL" ]]; then
    [[ -n "$SOURCE_DIR" ]] && die "Use either --repo-url or --source-dir, not both."
    command -v git >/dev/null 2>&1 || { apt-get update -qq && apt-get install -y -qq git; }
    CLONE_DIR="$(mktemp -d)"
    log "Cloning $REPO_URL (branch $BRANCH) into $CLONE_DIR ..."
    git clone --depth 1 --branch "$BRANCH" "$REPO_URL" "$CLONE_DIR"
    SOURCE_DIR="$CLONE_DIR"
elif [[ -z "$SOURCE_DIR" ]]; then
    # Auto-detect: this script lives at
    # <repo>/daemons/notifier/installer/install.sh
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    SOURCE_DIR="$(cd "$SCRIPT_DIR/../../.." && pwd)"
fi

[[ -f "$SOURCE_DIR/daemons/notifier/src/notifier.py" ]] || \
    die "Couldn't find daemons/notifier/src/notifier.py under '$SOURCE_DIR' — pass --source-dir or --repo-url."

log "Deploying from: $SOURCE_DIR"
log "Deploying to:   $INSTALL_DIR"

# ---------------------------------------------------------------------------
# Install packages
# ---------------------------------------------------------------------------
log "Installing python3 + rsync ..."
apt-get update -qq
apt-get install -y -qq python3 rsync

# ---------------------------------------------------------------------------
# Syntax-check before doing anything else
# ---------------------------------------------------------------------------
log "Syntax-checking daemon code ..."
python3 -m py_compile \
    "$SOURCE_DIR"/daemons/include/src/*.py \
    "$SOURCE_DIR"/daemons/notifier/src/*.py

# ---------------------------------------------------------------------------
# Service account
# ---------------------------------------------------------------------------
if id -u "$SERVICE_USER" >/dev/null 2>&1; then
    log "Service account '$SERVICE_USER' already exists — reusing it."
else
    log "Creating unprivileged system account '$SERVICE_USER' ..."
    useradd --system --no-create-home --shell /usr/sbin/nologin "$SERVICE_USER"
    CREATED_SERVICE_USER=1
fi

# ---------------------------------------------------------------------------
# Deploy code
#
# The whole daemons/ tree is synced (not just daemons/notifier and
# daemons/include) — same reasoning as
# daemons/poller/installer/install.sh: it's harmless (and, if the poller
# is also installed here, brings it up to date too) since it's always the
# same source tree either installer would sync.
# ---------------------------------------------------------------------------
[[ -d "$INSTALL_DIR" ]] && INSTALL_DIR_PREEXISTED=1
mkdir -p "$INSTALL_DIR"
log "Syncing daemons/ tree ..."
rsync -a --delete "$SOURCE_DIR/daemons/" "$INSTALL_DIR/daemons/"

chown -R root:root "$INSTALL_DIR"
find "$INSTALL_DIR" -type d -exec chmod 755 {} +
find "$INSTALL_DIR" -type f -exec chmod 644 {} +
chmod 755 \
    "$INSTALL_DIR"/daemons/notifier/src/*.py \
    "$INSTALL_DIR"/daemons/notifier/scripts/*.sh

# ---------------------------------------------------------------------------
# Config file — create from template, then prompt for (or take from flags)
# the ntfy topic/server/token and stale threshold, and write them in.
# ---------------------------------------------------------------------------
[[ -d "$CONFIG_DIR" ]] && CONFIG_DIR_PREEXISTED=1

if [[ ! -f "$CONFIG_FILE" ]]; then
    log "Creating $CONFIG_FILE from template ..."
    mkdir -p "$CONFIG_DIR"
    cp "$INSTALL_DIR/daemons/notifier/installer/config.ini.example" "$CONFIG_FILE"

    if [[ "$NON_INTERACTIVE" -eq 0 && -t 0 ]]; then
        echo
        echo "Enter the ntfy topic to send alerts to. Subscribe to the same topic in"
        echo "the ntfy app (https://ntfy.sh). On ntfy.sh anyone who knows an open"
        echo "topic's name can read it, so pick a long, hard-to-guess name."
        [[ -z "$TOPIC" ]] && read -rp "  Topic: " TOPIC
        [[ -z "$SERVER" ]] && read -rp "  Server (default https://ntfy.sh): " SERVER
        [[ -z "$TOKEN" ]] && read -rp "  Access token (blank for an open topic): " TOKEN
        if [[ -z "$STALE_MINUTES" ]]; then
            while true; do
                read -rp "  Minutes without a new reading before alerting (minimum $MIN_STALE_MINUTES, default 30): " STALE_MINUTES
                [[ -z "$STALE_MINUTES" ]] && STALE_MINUTES="30" && break
                if [[ "$STALE_MINUTES" =~ ^[0-9]+$ ]] && [[ "$STALE_MINUTES" -ge "$MIN_STALE_MINUTES" ]]; then
                    break
                fi
                echo "    Must be a whole number >= $MIN_STALE_MINUTES."
                STALE_MINUTES=""
            done
        fi
        if [[ -z "$NWS_LATITUDE" ]]; then
            echo
            echo "National Weather Service alerts (US only): enter the station's position to be"
            echo "notified of watches, warnings and advisories there. Leave blank to skip."
            while true; do
                read -rp "  Station latitude (e.g. 47.6062, blank to skip): " NWS_LATITUDE
                [[ -z "$NWS_LATITUDE" ]] && break
                read -rp "  Station longitude (e.g. -122.3321): " NWS_LONGITUDE
                [[ "$NWS_LATITUDE" =~ $COORDINATE_RE && "$NWS_LONGITUDE" =~ $COORDINATE_RE ]] && break
                echo "    Both must be decimal degrees."
                NWS_LATITUDE=""
                NWS_LONGITUDE=""
            done
        fi
    fi
    [[ -z "$STALE_MINUTES" ]] && STALE_MINUTES="30"
    if [[ "$STALE_MINUTES" -lt "$MIN_STALE_MINUTES" ]]; then
        warn "Stale threshold $STALE_MINUTES is below the minimum — using $MIN_STALE_MINUTES instead."
        STALE_MINUTES="$MIN_STALE_MINUTES"
    fi

    log "Writing settings into $(basename "$CONFIG_FILE") ..."
    NTFY_TOPIC="$TOPIC" NTFY_SERVER="$SERVER" NTFY_TOKEN="$TOKEN" NTFY_STALE_MINUTES="$STALE_MINUTES" \
        NWS_LATITUDE="$NWS_LATITUDE" NWS_LONGITUDE="$NWS_LONGITUDE" python3 - "$CONFIG_FILE" <<'PYEOF'
import os
import sys

path = sys.argv[1]
with open(path) as f:
    content = f.read()

replacements = {
    "topic = YOUR_TOPIC": f"topic = {os.environ.get('NTFY_TOPIC', '')}" if os.environ.get("NTFY_TOPIC") else "",
    "server = https://ntfy.sh": f"server = {os.environ.get('NTFY_SERVER', '')}" if os.environ.get("NTFY_SERVER") else "",
    "token =\n": f"token = {os.environ.get('NTFY_TOKEN', '')}\n" if os.environ.get("NTFY_TOKEN") else "",
    "stale_minutes = 30": f"stale_minutes = {os.environ.get('NTFY_STALE_MINUTES', '30')}",
}
if os.environ.get("NWS_LATITUDE") and os.environ.get("NWS_LONGITUDE"):
    replacements["enabled = no\n"] = "enabled = yes\n"
    replacements["latitude =\n"] = f"latitude = {os.environ['NWS_LATITUDE']}\n"
    replacements["longitude =\n"] = f"longitude = {os.environ['NWS_LONGITUDE']}\n"
for placeholder, value in replacements.items():
    if value:
        content = content.replace(placeholder, value)

with open(path, "w") as f:
    f.write(content)
PYEOF

    if [[ -z "$TOPIC" ]]; then
        warn "No topic was given — edit $CONFIG_FILE to set one, then run: systemctl restart sensecap-notifier"
    fi
else
    log "$CONFIG_FILE already exists — leaving it untouched."
    if [[ -n "$TOPIC$SERVER$TOKEN$STALE_MINUTES" ]]; then
        warn "Ignoring topic/server/token/threshold flags: $CONFIG_FILE already exists." \
             "Edit it directly, or delete it and re-run this script to be prompted again."
    fi
fi

chown root:"$SERVICE_USER" "$CONFIG_DIR" "$CONFIG_FILE"
chmod 750 "$CONFIG_DIR"
chmod 640 "$CONFIG_FILE"

# ---------------------------------------------------------------------------
# Log directory
# ---------------------------------------------------------------------------
[[ -d "$LOG_DIR_PATH" ]] && LOG_DIR_PREEXISTED=1
log "Creating $LOG_DIR_PATH ..."
mkdir -p "$LOG_DIR_PATH"
chown "$SERVICE_USER:$SERVICE_USER" "$LOG_DIR_PATH"
chmod 750 "$LOG_DIR_PATH"

# ---------------------------------------------------------------------------
# systemd unit
# ---------------------------------------------------------------------------
log "Installing sensecap-notifier.service ..."
sed -e "s#@@SERVICE_USER@@#$SERVICE_USER#g" \
    -e "s#@@SERVICE_GROUP@@#$SERVICE_USER#g" \
    -e "s#@@CONFIG_PATH@@#$CONFIG_FILE#g" \
    -e "s#@@INSTALL_DIR@@#$INSTALL_DIR#g" \
    "$INSTALL_DIR/daemons/notifier/installer/sensecap-notifier.service" > "$SERVICE_UNIT_PATH"
INSTALLED_SERVICE_UNIT=1

systemctl daemon-reload

log "Enabling and starting sensecap-notifier ..."
systemctl enable sensecap-notifier >/dev/null
ENABLED_SERVICE=1
systemctl restart sensecap-notifier

sleep 1
if ! systemctl is-active --quiet sensecap-notifier; then
    journalctl -u sensecap-notifier --no-pager -n 30 || true
    die "sensecap-notifier did not start — see the journal output above."
fi

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
INSTALL_SUCCEEDED=1
echo
log "Install complete."
echo "  Daemon directory: $INSTALL_DIR/daemons"
echo "  Config file:      $CONFIG_FILE  (edit this if you haven't already, then: systemctl restart sensecap-notifier)"
echo "  Test it:          sudo -u $SERVICE_USER SENSECAP_NOTIFIER_CONFIG=$CONFIG_FILE python3 $INSTALL_DIR/daemons/notifier/src/notifier.py --test"
echo "  Log file:         $LOG_DIR_PATH/sensecap-notifier.log"
echo "  Watching:         /var/tmp/SenseCAP.data (written by the SenseCAP Poller — install it too if you haven't)"
echo "  Status:            bash $INSTALL_DIR/daemons/notifier/scripts/notifier-status.sh"
