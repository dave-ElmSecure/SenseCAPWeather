#!/usr/bin/env bash
#
# install_pi.sh — install the SenseCAP Weather Apache implementation on a
# Raspberry Pi 4 running Ubuntu (22.04+/26.04, or any Debian-based distro
# with apt/a2enmod/a2enconf) and Apache2.
#
# What it does:
#   1. Installs apache2 + python3 (stdlib only — no pip packages needed).
#   2. Deploys a clean copy of this repo's `apache/` tree to an install
#      directory (default /opt/weatherstation), so file ownership/
#      permissions are predictable regardless of where you cloned the repo
#      or which user owns your home directory.
#   3. Enables mod_cgi/mod_cgid (whichever matches the active MPM) and
#      installs apache/conf/weatherstation.conf into conf-available, with
#      its paths rewritten to point at the install directory.
#   4. Creates config/config.ini from the example template if missing,
#      prompts for your Device EUI / Application ID / API Key and writes
#      them in, and locks the file down to be unreadable by anyone but
#      root/www-data.
#   5. Creates the cache and data (station records) directories, owned by
#      www-data.
#   6. Runs `apache2ctl configtest`, reloads Apache, and (if ufw is active)
#      opens port 80.
#
# Usage (from a clone of this repo on the Pi):
#   sudo bash apache/scripts/install_pi.sh
#
# Usage (bootstrap on a fresh Pi with no local clone yet):
#   sudo bash install_pi.sh --repo-url https://github.com/<you>/SenseCAPWeather.git
#
# Re-running is safe — it re-syncs code changes without touching your
# already-configured config.ini or accumulated cache files.
#
# Options:
#   --install-dir DIR    Where to deploy the app (default: /opt/weatherstation)
#   --source-dir DIR     Local repo checkout to deploy from (default:
#                         auto-detected from this script's own location)
#   --repo-url URL       Instead of --source-dir, git clone this URL to use
#                         as the source (requires network/auth access to it)
#   --branch NAME         Branch to clone with --repo-url (default: main)
#   --device-eui EUI      SenseCAP device EUI — skips the interactive prompt
#   --api-id ID            SenseCAP Application (API) ID — skips its prompt
#   --api-key KEY           SenseCAP API Key — skips its prompt
#   --non-interactive        Never prompt; leave any credential not given via
#                             the flags above as a placeholder in config.ini
#   --no-firewall             Skip the ufw port-80 check
#   -h, --help                 Show this help
set -euo pipefail

# ---------------------------------------------------------------------------
# Defaults / argument parsing
# ---------------------------------------------------------------------------
INSTALL_DIR="/opt/weatherstation"
SOURCE_DIR=""
REPO_URL=""
BRANCH="main"
MANAGE_FIREWALL=1
NON_INTERACTIVE=0
DEVICE_EUI=""
API_ID=""
API_KEY=""

usage() { awk '/^#!/{next} /^set -euo pipefail/{exit} {sub(/^# ?/,""); print}' "$0"; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --install-dir) INSTALL_DIR="$2"; shift 2 ;;
        --source-dir) SOURCE_DIR="$2"; shift 2 ;;
        --repo-url) REPO_URL="$2"; shift 2 ;;
        --branch) BRANCH="$2"; shift 2 ;;
        --device-eui) DEVICE_EUI="$2"; shift 2 ;;
        --api-id) API_ID="$2"; shift 2 ;;
        --api-key) API_KEY="$2"; shift 2 ;;
        --non-interactive) NON_INTERACTIVE=1; shift ;;
        --no-firewall) MANAGE_FIREWALL=0; shift ;;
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

if ! command -v apt-get >/dev/null 2>&1; then
    die "This script targets Debian/Ubuntu (needs apt-get, a2enmod, a2enconf)."
fi

if [[ -r /etc/os-release ]]; then
    . /etc/os-release
    if [[ "${ID:-}" != "ubuntu" && "${ID_LIKE:-}" != *debian* ]]; then
        warn "This doesn't look like Ubuntu/Debian (\$ID=${ID:-unknown}) — continuing anyway."
    fi
fi

ARCH="$(uname -m)"
if [[ "$ARCH" != "aarch64" && "$ARCH" != "armv7l" ]]; then
    warn "Architecture is '$ARCH', not a Raspberry Pi arm arch — continuing anyway."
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
    # Auto-detect: this script lives at <repo>/apache/scripts/install_pi.sh
    SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    SOURCE_DIR="$(cd "$SCRIPT_DIR/../.." && pwd)"
fi

[[ -f "$SOURCE_DIR/apache/cgi-bin/_common.py" ]] || \
    die "Couldn't find apache/cgi-bin/_common.py under '$SOURCE_DIR' — pass --source-dir or --repo-url."

log "Deploying from: $SOURCE_DIR"
log "Deploying to:   $INSTALL_DIR"

# ---------------------------------------------------------------------------
# Install packages
# ---------------------------------------------------------------------------
log "Installing apache2 + python3 ..."
apt-get update -qq
apt-get install -y -qq apache2 python3 rsync

# ---------------------------------------------------------------------------
# Syntax-check the CGI scripts before doing anything else
# ---------------------------------------------------------------------------
log "Syntax-checking CGI scripts ..."
python3 -m py_compile "$SOURCE_DIR"/apache/cgi-bin/*.py

# ---------------------------------------------------------------------------
# Deploy a clean copy of apache/ to the install directory.
#
# config/config.ini, cache/ and data/ are excluded from --delete so an already
# configured/running install survives re-running this script to pick up
# code updates.
# ---------------------------------------------------------------------------
mkdir -p "$INSTALL_DIR"
log "Syncing apache/ tree ..."
rsync -a --delete \
    --exclude 'config/config.ini' \
    --exclude 'cache/' \
    --exclude 'data/' \
    "$SOURCE_DIR/apache/" "$INSTALL_DIR/apache/"

CGI_DIR="$INSTALL_DIR/apache/cgi-bin"
CONFIG_DIR="$INSTALL_DIR/apache/config"
CACHE_DIR="$INSTALL_DIR/apache/cache"
# Station records (_records.py): kept indefinitely, unlike the cache.
DATA_DIR="$INSTALL_DIR/apache/data"
CONF_FILE="$INSTALL_DIR/apache/conf/weatherstation.conf"

chmod +x "$CGI_DIR"/*.py

# ---------------------------------------------------------------------------
# Config file — create from template, then prompt for (or take from flags)
# the SenseCAP credentials and write them in.
# ---------------------------------------------------------------------------
if [[ ! -f "$CONFIG_DIR/config.ini" ]]; then
    log "Creating config/config.ini from template ..."
    cp "$CONFIG_DIR/config.ini.example" "$CONFIG_DIR/config.ini"

    if [[ "$NON_INTERACTIVE" -eq 0 && -t 0 ]]; then
        echo
        echo "Enter your SenseCAP credentials (SenseCAP Portal: Security ->"
        echo "Access API keys -> Create Access Key). Leave a field blank to"
        echo "fill it in later by editing config.ini directly."
        [[ -z "$DEVICE_EUI" ]] && read -rp "  Device EUI: " DEVICE_EUI
        [[ -z "$API_ID" ]] && read -rp "  Application ID (api_id): " API_ID
        [[ -z "$API_KEY" ]] && read -rp "  API Key (api_key): " API_KEY
    fi

    if [[ -n "$DEVICE_EUI$API_ID$API_KEY" ]]; then
        log "Writing credentials into config.ini ..."
        SENSECAP_DEVICE_EUI="$DEVICE_EUI" SENSECAP_API_ID="$API_ID" SENSECAP_API_KEY="$API_KEY" \
            python3 - "$CONFIG_DIR/config.ini" <<'PYEOF'
import os
import sys

path = sys.argv[1]
with open(path) as f:
    content = f.read()

replacements = {
    "YOUR_DEVICE_EUI": os.environ.get("SENSECAP_DEVICE_EUI", ""),
    "YOUR_API_ID": os.environ.get("SENSECAP_API_ID", ""),
    "YOUR_ACCESS_API_KEY": os.environ.get("SENSECAP_API_KEY", ""),
}
for placeholder, value in replacements.items():
    if value:
        content = content.replace(placeholder, value)

with open(path, "w") as f:
    f.write(content)
PYEOF
    fi

    if [[ -z "$DEVICE_EUI" || -z "$API_ID" || -z "$API_KEY" ]]; then
        warn "Some credentials were left blank — edit $CONFIG_DIR/config.ini to fill them in before use."
    fi
else
    log "config/config.ini already exists — leaving it untouched."
    if [[ -n "$DEVICE_EUI$API_ID$API_KEY" ]]; then
        warn "Ignoring --device-eui/--api-id/--api-key: config.ini already exists." \
             "Edit it directly, or delete it and re-run this script to be prompted again."
    fi
fi

# Lock the config directory down: readable by root and www-data only.
chown -R root:www-data "$CONFIG_DIR"
chmod 750 "$CONFIG_DIR"
chmod 640 "$CONFIG_DIR/config.ini"

# Cache directory: written by the CGI process (runs as www-data).
mkdir -p "$CACHE_DIR" "$DATA_DIR"
chown -R www-data:www-data "$CACHE_DIR" "$DATA_DIR"
chmod 750 "$CACHE_DIR" "$DATA_DIR"

# Everything else under cgi-bin just needs to be world-readable/traversable
# so www-data can execute it, regardless of INSTALL_DIR's parent perms.
chown -R root:root "$CGI_DIR" "$INSTALL_DIR/apache/conf"
find "$CGI_DIR" -type d -exec chmod 755 {} +
find "$CGI_DIR" -type f -name '*.py' -exec chmod 755 {} +
chmod 755 "$INSTALL_DIR" "$INSTALL_DIR/apache"
chmod 755 "$(dirname "$INSTALL_DIR")" 2>/dev/null || true

# ---------------------------------------------------------------------------
# Apache: CGI module (pick whichever variant matches the active MPM)
# ---------------------------------------------------------------------------
log "Enabling Apache CGI support ..."
if apache2ctl -M 2>/dev/null | grep -q 'mpm_prefork'; then
    a2enmod cgi >/dev/null
else
    # mod_cgi requires the prefork MPM; mod_cgid works with event/worker
    # (Ubuntu's default) as well as prefork.
    a2enmod cgid >/dev/null
fi

# ---------------------------------------------------------------------------
# Install the site config, with paths rewritten to INSTALL_DIR
# ---------------------------------------------------------------------------
log "Installing weatherstation.conf ..."
# The checked-in conf carries whatever developer-machine paths it was last
# edited with (e.g. /Users/<you>/src/<repo>/apache/cgi-bin/), so match any
# quoted path ending in /apache/cgi-bin or /apache/config, keeping a
# trailing slash (ScriptAlias's target has one). Matching one hard-coded
# checkout path broke silently once the repo was renamed: the conf kept its
# macOS paths and every request got a 403.
sed -E -e "s#\"[^\" ]*/apache/cgi-bin(/?)\"#\"$CGI_DIR\\1\"#g" \
       -e "s#\"[^\" ]*/apache/config(/?)\"#\"$CONFIG_DIR\\1\"#g" \
    "$SOURCE_DIR/apache/conf/weatherstation.conf" > /etc/apache2/conf-available/weatherstation.conf
# Refuse to reload Apache with a conf that still points anywhere else.
if grep -E '^[^#]*(ScriptAlias|<Directory)' /etc/apache2/conf-available/weatherstation.conf \
        | grep -v -e "\"$CGI_DIR/\?\"" -e "\"$CONFIG_DIR\"" | grep -q .; then
    die "weatherstation.conf still has paths outside $INSTALL_DIR after rewriting — check apache/conf/weatherstation.conf."
fi

a2enconf weatherstation >/dev/null

# ---------------------------------------------------------------------------
# Validate + reload
# ---------------------------------------------------------------------------
log "Testing Apache configuration ..."
if ! apache2ctl configtest; then
    die "apache2ctl configtest failed — fix the error above, then re-run this script."
fi

log "Enabling and restarting apache2 ..."
systemctl enable apache2 >/dev/null 2>&1 || true
systemctl restart apache2

# ---------------------------------------------------------------------------
# Firewall (optional)
# ---------------------------------------------------------------------------
if [[ "$MANAGE_FIREWALL" -eq 1 ]] && command -v ufw >/dev/null 2>&1; then
    if ufw status | grep -q "Status: active"; then
        log "ufw is active — allowing Apache (port 80) ..."
        ufw allow 'Apache' >/dev/null || ufw allow 80/tcp >/dev/null
    fi
fi

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
PI_IP="$(hostname -I 2>/dev/null | awk '{print $1}')"
echo
log "Install complete."
echo "  App directory:  $INSTALL_DIR/apache"
echo "  Config file:    $CONFIG_DIR/config.ini  (edit this if you haven't already)"
echo "  Site config:    /etc/apache2/conf-available/weatherstation.conf"
echo
echo "Try it:"
echo "  curl http://localhost/api/current_weather_txt.py"
[[ -n "$PI_IP" ]] && echo "  http://$PI_IP/api/current_weather.py   (from another machine on your network)"
