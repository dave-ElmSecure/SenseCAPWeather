#!/usr/bin/env bash
#
# uninstall_pi.sh — remove a SenseCAP Weather install created by
# install_pi.sh from a Raspberry Pi / Debian-based Apache2 host.
#
# What it does:
#   1. Disables and deletes the weatherstation Apache site config
#      (/etc/apache2/conf-available/weatherstation.conf) and reloads Apache.
#   2. Deletes the deployed install directory (default /opt/weatherstation)
#      entirely — including config.ini (your SenseCAP credentials) and the
#      cache directory.
#   3. Leaves apache2 itself, mod_cgi/mod_cgid, and any ufw firewall rule in
#      place by default, since other sites on the host may depend on them.
#      Pass --purge-apache2 / --disable-cgi / --remove-firewall-rule to also
#      remove those.
#
# This asks for confirmation before deleting anything (skip with -y/--yes).
# Pass --keep-config PATH to save a copy of config.ini there first, in case
# you want your credentials back for a future reinstall.
#
# Usage:
#   sudo bash apache/scripts/uninstall_pi.sh
#   sudo bash apache/scripts/uninstall_pi.sh --keep-config ~/weatherstation-config.ini.bak -y
#
# Options:
#   --install-dir DIR       Where the app was deployed (default: /opt/weatherstation)
#   --keep-config PATH       Copy config.ini here before deleting the install dir
#   --purge-apache2           Also `apt-get purge` the apache2 package itself
#   --disable-cgi               Also disable mod_cgi/mod_cgid (a2dismod)
#   --remove-firewall-rule         Also remove the ufw "Apache"/port-80 allow rule
#   -y, --yes                        Don't prompt for confirmation
#   -h, --help                         Show this help
set -euo pipefail

# ---------------------------------------------------------------------------
# Defaults / argument parsing
# ---------------------------------------------------------------------------
INSTALL_DIR="/opt/weatherstation"
KEEP_CONFIG_PATH=""
PURGE_APACHE2=0
DISABLE_CGI=0
REMOVE_FIREWALL_RULE=0
ASSUME_YES=0

usage() { awk '/^#!/{next} /^set -euo pipefail/{exit} {sub(/^# ?/,""); print}' "$0"; }

while [[ $# -gt 0 ]]; do
    case "$1" in
        --install-dir) INSTALL_DIR="$2"; shift 2 ;;
        --keep-config) KEEP_CONFIG_PATH="$2"; shift 2 ;;
        --purge-apache2) PURGE_APACHE2=1; shift ;;
        --disable-cgi) DISABLE_CGI=1; shift ;;
        --remove-firewall-rule) REMOVE_FIREWALL_RULE=1; shift ;;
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

if ! command -v apt-get >/dev/null 2>&1; then
    die "This script targets Debian/Ubuntu (needs apt-get, a2disconf, a2dismod)."
fi

CGI_DIR="$INSTALL_DIR/apache/cgi-bin"
CONFIG_FILE="$INSTALL_DIR/apache/config/config.ini"
APACHE_CONF="/etc/apache2/conf-available/weatherstation.conf"

INSTALL_DIR_EXISTS=0
[[ -d "$INSTALL_DIR" ]] && INSTALL_DIR_EXISTS=1
APACHE_CONF_EXISTS=0
[[ -e "$APACHE_CONF" ]] && APACHE_CONF_EXISTS=1

# ---------------------------------------------------------------------------
# Show what's about to happen and confirm
# ---------------------------------------------------------------------------
echo "This will:"
if [[ "$APACHE_CONF_EXISTS" -eq 1 ]]; then
    echo "  - Disable and delete $APACHE_CONF, then reload Apache"
else
    echo "  - (no weatherstation Apache config found — nothing to disable)"
fi
if [[ "$INSTALL_DIR_EXISTS" -eq 1 ]]; then
    echo "  - Delete $INSTALL_DIR (app code, config.ini, and cached data)"
else
    echo "  - (install directory $INSTALL_DIR not found — nothing to delete there)"
fi
[[ -n "$KEEP_CONFIG_PATH" && -f "$CONFIG_FILE" ]] && \
    echo "  - Back up config.ini to $KEEP_CONFIG_PATH first"
[[ "$DISABLE_CGI" -eq 1 ]] && echo "  - Disable mod_cgi/mod_cgid"
[[ "$PURGE_APACHE2" -eq 1 ]] && echo "  - apt-get purge the apache2 package"
[[ "$REMOVE_FIREWALL_RULE" -eq 1 ]] && echo "  - Remove the ufw Apache/port-80 allow rule"
echo

if [[ "$ASSUME_YES" -ne 1 ]]; then
    read -rp "Proceed? [y/N] " REPLY
    [[ "$REPLY" =~ ^[Yy]$ ]] || { echo "Aborted — nothing was changed."; exit 0; }
fi

# ---------------------------------------------------------------------------
# Back up config.ini if requested
# ---------------------------------------------------------------------------
if [[ -n "$KEEP_CONFIG_PATH" && -f "$CONFIG_FILE" ]]; then
    log "Backing up config.ini to $KEEP_CONFIG_PATH ..."
    mkdir -p "$(dirname "$KEEP_CONFIG_PATH")"
    cp "$CONFIG_FILE" "$KEEP_CONFIG_PATH"
    chmod 600 "$KEEP_CONFIG_PATH" || true
fi

# ---------------------------------------------------------------------------
# Disable + delete the Apache site config
# ---------------------------------------------------------------------------
if [[ "$APACHE_CONF_EXISTS" -eq 1 ]]; then
    log "Disabling weatherstation Apache config ..."
    a2disconf weatherstation >/dev/null 2>&1 || true
    rm -f "$APACHE_CONF"
fi

if [[ "$DISABLE_CGI" -eq 1 ]]; then
    log "Disabling mod_cgi/mod_cgid ..."
    a2dismod cgi >/dev/null 2>&1 || true
    a2dismod cgid >/dev/null 2>&1 || true
fi

if [[ "$PURGE_APACHE2" -ne 1 ]] && command -v apache2ctl >/dev/null 2>&1; then
    log "Reloading Apache ..."
    if apache2ctl configtest 2>/dev/null; then
        systemctl reload apache2 2>/dev/null || systemctl restart apache2 2>/dev/null || true
    else
        warn "apache2ctl configtest failed after removing our config — check /etc/apache2 manually."
    fi
fi

# ---------------------------------------------------------------------------
# Delete the deployed app
# ---------------------------------------------------------------------------
if [[ "$INSTALL_DIR_EXISTS" -eq 1 ]]; then
    log "Removing $INSTALL_DIR ..."
    rm -rf "$INSTALL_DIR"
fi

# ---------------------------------------------------------------------------
# Optional: purge the apache2 package itself
# ---------------------------------------------------------------------------
if [[ "$PURGE_APACHE2" -eq 1 ]]; then
    log "Purging apache2 package ..."
    apt-get purge -y -qq apache2 apache2-bin apache2-data apache2-utils 2>/dev/null || \
        apt-get purge -y -qq apache2
fi

# ---------------------------------------------------------------------------
# Optional: firewall rule
# ---------------------------------------------------------------------------
if [[ "$REMOVE_FIREWALL_RULE" -eq 1 ]] && command -v ufw >/dev/null 2>&1; then
    log "Removing ufw Apache/port-80 allow rule ..."
    ufw delete allow 'Apache' >/dev/null 2>&1 || ufw delete allow 80/tcp >/dev/null 2>&1 || \
        warn "Couldn't find a matching ufw rule to remove — check 'ufw status' manually."
fi

# ---------------------------------------------------------------------------
# Done
# ---------------------------------------------------------------------------
echo
log "Uninstall complete."
[[ -n "$KEEP_CONFIG_PATH" && -f "$KEEP_CONFIG_PATH" ]] && \
    echo "  Your config.ini was saved to: $KEEP_CONFIG_PATH"
[[ "$PURGE_APACHE2" -ne 1 ]] && echo "  apache2 itself was left installed (pass --purge-apache2 to remove it too)."
