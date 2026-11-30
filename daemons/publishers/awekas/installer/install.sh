#!/usr/bin/env bash
#
# install.sh — install the SenseCAP AWEKAS Publisher daemon
# on Ubuntu 26 Server (or any systemd-based Debian/Ubuntu host).
#
# What it does:
#   1. Installs python3 (stdlib only — no pip packages needed, matching
#      the rest of this repo).
#   2. Syntax-checks daemons/include/src and
#      daemons/publishers/awekas/src.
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
#   5. Creates /etc/sensecap-weather/awekas_publisher.ini from the example
#      template, prompting for the AWEKAS username/password, the
#      station position and the check interval, then locks the file down to be readable only
#      by the service account.
#   6. Creates /var/log/sensecap-weather, owned by the service account
#      (reused as-is if the poller has already created it).
#   7. Installs a systemd unit (sensecap-awekas-publisher.service), enables
#      it, and starts it.
#
# Re-running is safe — it re-syncs code changes without touching an
# already-configured awekas_publisher.ini, and without touching any of this
# daemon's own runtime state under /var/tmp either (the last-published
# marker) — only uninstall.sh deletes that, so a reinstall/upgrade doesn't
# re-publish a reading already sent.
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
#   sudo bash daemons/publishers/awekas/installer/install.sh
#
# Options:
#   --install-dir DIR       Where to deploy the app (default: /opt/sensecap-weather)
#   --source-dir DIR        Local repo checkout to deploy from (default:
#                            auto-detected from this script's own location)
#   --repo-url URL          Instead of --source-dir, git clone this URL to
#                            use as the source (requires network/auth access)
#   --branch NAME            Branch to clone with --repo-url (default: main)
#   --service-user NAME       System account to run the daemon as (default: sensecap)
#   --username VALUE              AWEKAS username — skips its prompt
#   --password VALUE              AWEKAS password — skips its prompt
#   --latitude VALUE              Station latitude — skips its prompt
#   --longitude VALUE             Station longitude — skips its prompt
#   --check-interval SECONDS           Check interval in seconds (min 10) —
#                                        skips its prompt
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
AWEKAS_USERNAME=""
AWEKAS_PASSWORD=""
LATITUDE=""
LONGITUDE=""
CHECK_INTERVAL=""

MIN_CHECK_INTERVAL_SECONDS=10

usage() { awk '/^#!/{next} /^set -euo pipefail/{exit} {sub(/^# ?/,""); print}' "$0"; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --install-dir) INSTALL_DIR="$2"; shift 2 ;;
        --source-dir) SOURCE_DIR="$2"; shift 2 ;;
        --repo-url) REPO_URL="$2"; shift 2 ;;
        --branch) BRANCH="$2"; shift 2 ;;
        --service-user) SERVICE_USER="$2"; shift 2 ;;
        --username) AWEKAS_USERNAME="$2"; shift 2 ;;
        --password) AWEKAS_PASSWORD="$2"; shift 2 ;;
        --latitude) LATITUDE="$2"; shift 2 ;;
        --longitude) LONGITUDE="$2"; shift 2 ;;
        --check-interval) CHECK_INTERVAL="$2"; shift 2 ;;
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

SERVICE_UNIT_PATH="/etc/systemd/system/sensecap-awekas-publisher.service"
CONFIG_DIR="/etc/sensecap-weather"
CONFIG_FILE="$CONFIG_DIR/awekas_publisher.ini"
LOG_DIR_PATH="/var/log/sensecap-weather"

rollback() {
    [[ "$INSTALL_SUCCEEDED" -eq 1 ]] && return
    warn "Install failed — undoing changes made so far ..."

    if [[ "$ENABLED_SERVICE" -eq 1 ]]; then
        systemctl disable --now sensecap-awekas-publisher >/dev/null 2>&1 || true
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

if [[ -n "$CHECK_INTERVAL" && "$CHECK_INTERVAL" -lt "$MIN_CHECK_INTERVAL_SECONDS" ]]; then
    die "--check-interval must be at least $MIN_CHECK_INTERVAL_SECONDS seconds."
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
    # <repo>/daemons/publishers/awekas/installer/install.sh
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    SOURCE_DIR="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
fi

[[ -f "$SOURCE_DIR/daemons/publishers/awekas/src/publisher.py" ]] || \
    die "Couldn't find daemons/publishers/awekas/src/publisher.py under '$SOURCE_DIR' — pass --source-dir or --repo-url."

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
    "$SOURCE_DIR"/daemons/publishers/awekas/src/*.py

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
# The whole daemons/ tree is synced (not just daemons/publishers/
# awekas and daemons/include) — same reasoning as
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
    "$INSTALL_DIR"/daemons/publishers/awekas/src/*.py \
    "$INSTALL_DIR"/daemons/publishers/awekas/scripts/*.sh

# ---------------------------------------------------------------------------
# Config file — create from template, then prompt for (or take from flags)
# the AWEKAS credentials and check interval, and write them in.
# ---------------------------------------------------------------------------
[[ -d "$CONFIG_DIR" ]] && CONFIG_DIR_PREEXISTED=1

if [[ ! -f "$CONFIG_FILE" ]]; then
    log "Creating $CONFIG_FILE from template ..."
    mkdir -p "$CONFIG_DIR"
    cp "$INSTALL_DIR/daemons/publishers/awekas/installer/config.ini.example" "$CONFIG_FILE"

    if [[ "$NON_INTERACTIVE" -eq 0 && -t 0 ]]; then
        echo
        echo "Enter your AWEKAS data-account credentials (not the shop/forum account)"
        echo "and the station's position in decimal degrees."
        [[ -z "$AWEKAS_USERNAME" ]] && read -rp "  AWEKAS username: " AWEKAS_USERNAME
        [[ -z "$AWEKAS_PASSWORD" ]] && read -rp "  AWEKAS password: " AWEKAS_PASSWORD
        [[ -z "$LATITUDE" ]] && read -rp "  Latitude (decimal degrees): " LATITUDE
        [[ -z "$LONGITUDE" ]] && read -rp "  Longitude (decimal degrees): " LONGITUDE
        if [[ -z "$CHECK_INTERVAL" ]]; then
            while true; do
                read -rp "  Check interval in seconds (minimum $MIN_CHECK_INTERVAL_SECONDS, default 60): " CHECK_INTERVAL
                [[ -z "$CHECK_INTERVAL" ]] && CHECK_INTERVAL="60" && break
                if [[ "$CHECK_INTERVAL" =~ ^[0-9]+$ ]] && [[ "$CHECK_INTERVAL" -ge "$MIN_CHECK_INTERVAL_SECONDS" ]]; then
                    break
                fi
                echo "    Must be a whole number >= $MIN_CHECK_INTERVAL_SECONDS."
                CHECK_INTERVAL=""
            done
        fi
    fi
    [[ -z "$CHECK_INTERVAL" ]] && CHECK_INTERVAL="60"
    if [[ "$CHECK_INTERVAL" -lt "$MIN_CHECK_INTERVAL_SECONDS" ]]; then
        warn "Check interval $CHECK_INTERVAL is below the minimum — using $MIN_CHECK_INTERVAL_SECONDS instead."
        CHECK_INTERVAL="$MIN_CHECK_INTERVAL_SECONDS"
    fi

    log "Writing credentials into $(basename "$CONFIG_FILE") ..."
    PUB_AWEKAS_USERNAME="$AWEKAS_USERNAME" PUB_AWEKAS_PASSWORD="$AWEKAS_PASSWORD" PUB_LATITUDE="$LATITUDE" PUB_LONGITUDE="$LONGITUDE" \
        PUB_CHECK_INTERVAL="$CHECK_INTERVAL" \
        python3 - "$CONFIG_FILE" <<'PYEOF'
import os
import sys

path = sys.argv[1]
with open(path) as f:
    content = f.read()

replacements = {
    "YOUR_USERNAME": os.environ.get("PUB_AWEKAS_USERNAME", ""),
    "YOUR_PASSWORD": os.environ.get("PUB_AWEKAS_PASSWORD", ""),
    "YOUR_LATITUDE": os.environ.get("PUB_LATITUDE", ""),
    "YOUR_LONGITUDE": os.environ.get("PUB_LONGITUDE", ""),
    "check_interval_seconds = 60": f"check_interval_seconds = {os.environ.get('PUB_CHECK_INTERVAL', '60')}",
}
for placeholder, value in replacements.items():
    if value:
        content = content.replace(placeholder, value)

with open(path, "w") as f:
    f.write(content)
PYEOF

    if [[ -z "$AWEKAS_USERNAME" || -z "$AWEKAS_PASSWORD" || -z "$LATITUDE" || -z "$LONGITUDE" ]]; then
        warn "Some credentials were left blank — edit $CONFIG_FILE to fill them in, then run: systemctl restart sensecap-awekas-publisher"
    fi
else
    log "$CONFIG_FILE already exists — leaving it untouched."
    if [[ -n "$AWEKAS_USERNAME$AWEKAS_PASSWORD$LATITUDE$LONGITUDE$CHECK_INTERVAL" ]]; then
        warn "Ignoring credential/interval flags: $CONFIG_FILE already exists." \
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
log "Installing sensecap-awekas-publisher.service ..."
sed -e "s#@@SERVICE_USER@@#$SERVICE_USER#g" \
    -e "s#@@SERVICE_GROUP@@#$SERVICE_USER#g" \
    -e "s#@@CONFIG_PATH@@#$CONFIG_FILE#g" \
    -e "s#@@INSTALL_DIR@@#$INSTALL_DIR#g" \
    "$INSTALL_DIR/daemons/publishers/awekas/installer/sensecap-awekas-publisher.service" > "$SERVICE_UNIT_PATH"
INSTALLED_SERVICE_UNIT=1

systemctl daemon-reload

log "Enabling and starting sensecap-awekas-publisher ..."
systemctl enable sensecap-awekas-publisher >/dev/null
ENABLED_SERVICE=1
systemctl restart sensecap-awekas-publisher

sleep 1
if ! systemctl is-active --quiet sensecap-awekas-publisher; then
    journalctl -u sensecap-awekas-publisher --no-pager -n 30 || true
    die "sensecap-awekas-publisher did not start — see the journal output above."
fi

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
INSTALL_SUCCEEDED=1
echo
log "Install complete."
echo "  Daemon directory: $INSTALL_DIR/daemons"
echo "  Config file:      $CONFIG_FILE  (edit this if you haven't already, then: systemctl restart sensecap-awekas-publisher)"
echo "  Log file:         $LOG_DIR_PATH/sensecap-awekas-publisher.log"
echo "  Watching:         /var/tmp/SenseCAP.data (written by the SenseCAP Poller — install it too if you haven't)"
echo "  Status:            bash $INSTALL_DIR/daemons/publishers/awekas/scripts/awekas-publisher-status.sh"
