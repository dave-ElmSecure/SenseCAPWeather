#!/usr/bin/env bash
#
# install.sh — install the SenseCAP Weather Poller daemon on Ubuntu 26
# Server (or any systemd-based Debian/Ubuntu host).
#
# What it does:
#   1. Installs python3 (stdlib only — no pip packages needed, matching
#      the rest of this repo).
#   2. Syntax-checks daemons/include/src and daemons/poller/src.
#   3. Creates an unprivileged system account (default: "sensecap") that
#      the daemon runs as.
#   4. Deploys a clean copy of daemons/include and daemons/poller to an
#      install directory (default /opt/sensecap-weather).
#   5. Creates /etc/sensecap-weather/poller.ini from the example template,
#      prompting for the Device EUI / Application ID / API Key / polling
#      interval, then locks the file down to be readable only by the
#      service account.
#   6. Creates /var/log/sensecap-weather, owned by the service account.
#   7. Installs a systemd unit (sensecap-poller.service), enables it, and
#      starts it.
#
# Re-running is safe — it re-syncs code changes without touching an
# already-configured poller.ini.
#
# If any step fails, everything this run created is undone (daemons/
# REQUIREMENTS.md: "A failed install will undo any changes made up to the
# failure") — see rollback() below.
#
# Usage (from a clone of this repo):
#   sudo bash daemons/poller/installer/install.sh
#
# Options:
#   --install-dir DIR       Where to deploy the app (default: /opt/sensecap-weather)
#   --source-dir DIR        Local repo checkout to deploy from (default:
#                            auto-detected from this script's own location)
#   --repo-url URL          Instead of --source-dir, git clone this URL to
#                            use as the source (requires network/auth access)
#   --branch NAME            Branch to clone with --repo-url (default: main)
#   --service-user NAME       System account to run the daemon as (default: sensecap)
#   --device-eui EUI            SenseCAP device EUI — skips the interactive prompt
#   --api-id ID                   SenseCAP Application (API) ID — skips its prompt
#   --api-key KEY                   SenseCAP API Key — skips its prompt
#   --poll-interval SECONDS           Polling interval in seconds (min 360,
#                                      i.e. 6 minutes) — skips its prompt
#   --non-interactive                  Never prompt; leave any value not given
#                                       via the flags above as a placeholder
#   -h, --help                          Show this help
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
DEVICE_EUI=""
API_ID=""
API_KEY=""
POLL_INTERVAL=""

MIN_POLL_INTERVAL_SECONDS=360

usage() { awk '/^#!/{next} /^set -euo pipefail/{exit} {sub(/^# ?/,""); print}' "$0"; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --install-dir) INSTALL_DIR="$2"; shift 2 ;;
        --source-dir) SOURCE_DIR="$2"; shift 2 ;;
        --repo-url) REPO_URL="$2"; shift 2 ;;
        --branch) BRANCH="$2"; shift 2 ;;
        --service-user) SERVICE_USER="$2"; shift 2 ;;
        --device-eui) DEVICE_EUI="$2"; shift 2 ;;
        --api-id) API_ID="$2"; shift 2 ;;
        --api-key) API_KEY="$2"; shift 2 ;;
        --poll-interval) POLL_INTERVAL="$2"; shift 2 ;;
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
# these flags (or appends to ROLLBACK_PATHS) only once it has actually made
# a change, so rollback() only undoes what this run really did.
# ---------------------------------------------------------------------------
CREATED_SERVICE_USER=0
INSTALL_DIR_PREEXISTED=0
CONFIG_DIR_PREEXISTED=0
LOG_DIR_PREEXISTED=0
INSTALLED_SERVICE_UNIT=0
ENABLED_SERVICE=0
INSTALL_SUCCEEDED=0

SERVICE_UNIT_PATH="/etc/systemd/system/sensecap-poller.service"
CONFIG_DIR="/etc/sensecap-weather"
CONFIG_FILE="$CONFIG_DIR/poller.ini"
LOG_DIR_PATH="/var/log/sensecap-weather"

rollback() {
    [[ "$INSTALL_SUCCEEDED" -eq 1 ]] && return
    warn "Install failed — undoing changes made so far ..."

    if [[ "$ENABLED_SERVICE" -eq 1 ]]; then
        systemctl disable --now sensecap-poller >/dev/null 2>&1 || true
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

if [[ -n "$POLL_INTERVAL" && "$POLL_INTERVAL" -lt "$MIN_POLL_INTERVAL_SECONDS" ]]; then
    die "--poll-interval must be at least $MIN_POLL_INTERVAL_SECONDS seconds (6 minutes)."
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
    # Auto-detect: this script lives at <repo>/daemons/poller/installer/install.sh
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    SOURCE_DIR="$(cd "$SCRIPT_DIR/../../.." && pwd)"
fi

[[ -f "$SOURCE_DIR/daemons/poller/src/poller.py" ]] || \
    die "Couldn't find daemons/poller/src/poller.py under '$SOURCE_DIR' — pass --source-dir or --repo-url."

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
python3 -m py_compile "$SOURCE_DIR"/daemons/include/src/*.py "$SOURCE_DIR"/daemons/poller/src/*.py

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
# Only daemons/include and daemons/poller are needed at runtime (poller.py
# adds daemons/include/src to sys.path relative to its own location, which
# only works if that relative layout is preserved — see the rest of this
# repo, e.g. daemons/ is deployed as a whole rather than flattened).
# ---------------------------------------------------------------------------
[[ -d "$INSTALL_DIR" ]] && INSTALL_DIR_PREEXISTED=1
mkdir -p "$INSTALL_DIR"
log "Syncing daemons/ tree ..."
rsync -a --delete "$SOURCE_DIR/daemons/" "$INSTALL_DIR/daemons/"

chmod +x "$INSTALL_DIR"/daemons/poller/src/*.py "$INSTALL_DIR"/daemons/poller/src/*.sh
chown -R root:root "$INSTALL_DIR"
find "$INSTALL_DIR" -type d -exec chmod 755 {} +
find "$INSTALL_DIR" -type f -exec chmod 644 {} +
chmod 755 "$INSTALL_DIR"/daemons/poller/src/*.py "$INSTALL_DIR"/daemons/poller/src/*.sh

# ---------------------------------------------------------------------------
# Config file — create from template, then prompt for (or take from flags)
# the SenseCAP credentials and polling interval, and write them in.
# ---------------------------------------------------------------------------
[[ -d "$CONFIG_DIR" ]] && CONFIG_DIR_PREEXISTED=1

if [[ ! -f "$CONFIG_FILE" ]]; then
    log "Creating $CONFIG_FILE from template ..."
    mkdir -p "$CONFIG_DIR"
    cp "$INSTALL_DIR/daemons/poller/installer/config.ini.example" "$CONFIG_FILE"

    if [[ "$NON_INTERACTIVE" -eq 0 && -t 0 ]]; then
        echo
        echo "Enter your SenseCAP credentials (SenseCAP Portal: Security ->"
        echo "Access API keys -> Create Access Key)."
        [[ -z "$DEVICE_EUI" ]] && read -rp "  Device EUI: " DEVICE_EUI
        [[ -z "$API_ID" ]] && read -rp "  Application ID (api_id): " API_ID
        [[ -z "$API_KEY" ]] && read -rp "  API Key (api_key): " API_KEY
        if [[ -z "$POLL_INTERVAL" ]]; then
            while true; do
                read -rp "  Polling interval in seconds (minimum $MIN_POLL_INTERVAL_SECONDS): " POLL_INTERVAL
                [[ -z "$POLL_INTERVAL" ]] && POLL_INTERVAL="$MIN_POLL_INTERVAL_SECONDS" && break
                if [[ "$POLL_INTERVAL" =~ ^[0-9]+$ ]] && [[ "$POLL_INTERVAL" -ge "$MIN_POLL_INTERVAL_SECONDS" ]]; then
                    break
                fi
                echo "    Must be a whole number >= $MIN_POLL_INTERVAL_SECONDS."
                POLL_INTERVAL=""
            done
        fi
    fi
    [[ -z "$POLL_INTERVAL" ]] && POLL_INTERVAL="$MIN_POLL_INTERVAL_SECONDS"
    if [[ "$POLL_INTERVAL" -lt "$MIN_POLL_INTERVAL_SECONDS" ]]; then
        warn "Polling interval $POLL_INTERVAL is below the minimum — using $MIN_POLL_INTERVAL_SECONDS instead."
        POLL_INTERVAL="$MIN_POLL_INTERVAL_SECONDS"
    fi

    log "Writing credentials into $(basename "$CONFIG_FILE") ..."
    SENSECAP_DEVICE_EUI="$DEVICE_EUI" SENSECAP_API_ID="$API_ID" SENSECAP_API_KEY="$API_KEY" \
        SENSECAP_POLL_INTERVAL="$POLL_INTERVAL" \
        python3 - "$CONFIG_FILE" <<'PYEOF'
import os
import sys

path = sys.argv[1]
with open(path) as f:
    content = f.read()

replacements = {
    "YOUR_DEVICE_EUI": os.environ.get("SENSECAP_DEVICE_EUI", ""),
    "YOUR_API_ID": os.environ.get("SENSECAP_API_ID", ""),
    "YOUR_ACCESS_API_KEY": os.environ.get("SENSECAP_API_KEY", ""),
    "poll_interval_seconds = 360": f"poll_interval_seconds = {os.environ.get('SENSECAP_POLL_INTERVAL', '360')}",
}
for placeholder, value in replacements.items():
    if value:
        content = content.replace(placeholder, value)

with open(path, "w") as f:
    f.write(content)
PYEOF

    if [[ -z "$DEVICE_EUI" || -z "$API_ID" || -z "$API_KEY" ]]; then
        warn "Some credentials were left blank — edit $CONFIG_FILE to fill them in, then run: systemctl restart sensecap-poller"
    fi
else
    log "$CONFIG_FILE already exists — leaving it untouched."
    if [[ -n "$DEVICE_EUI$API_ID$API_KEY$POLL_INTERVAL" ]]; then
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
log "Installing sensecap-poller.service ..."
sed -e "s#@@SERVICE_USER@@#$SERVICE_USER#g" \
    -e "s#@@SERVICE_GROUP@@#$SERVICE_USER#g" \
    -e "s#@@CONFIG_PATH@@#$CONFIG_FILE#g" \
    -e "s#@@INSTALL_DIR@@#$INSTALL_DIR#g" \
    "$INSTALL_DIR/daemons/poller/installer/sensecap-poller.service" > "$SERVICE_UNIT_PATH"
INSTALLED_SERVICE_UNIT=1

systemctl daemon-reload

log "Enabling and starting sensecap-poller ..."
systemctl enable sensecap-poller >/dev/null
ENABLED_SERVICE=1
systemctl restart sensecap-poller

sleep 1
if ! systemctl is-active --quiet sensecap-poller; then
    journalctl -u sensecap-poller --no-pager -n 30 || true
    die "sensecap-poller did not start — see the journal output above."
fi

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
INSTALL_SUCCEEDED=1
echo
log "Install complete."
echo "  Daemon directory: $INSTALL_DIR/daemons"
echo "  Config file:      $CONFIG_FILE  (edit this if you haven't already, then: systemctl restart sensecap-poller)"
echo "  Log file:         $LOG_DIR_PATH/sensecap-poller.log"
echo "  Data file:        /var/tmp/SenseCAP.data (written after the first successful poll)"
echo "  Status:            bash $INSTALL_DIR/daemons/poller/src/poller-status.sh"
