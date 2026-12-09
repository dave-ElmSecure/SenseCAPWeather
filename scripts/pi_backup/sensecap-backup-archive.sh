#!/usr/bin/env bash
#
# sensecap-backup-archive.sh — write a backup of this Pi's SenseCAP Weather,
# Home Assistant and Mosquitto setup to stdout, as a gzipped tar archive.
#
# Runs on the Pi, as root (several of the paths below are root-only). It's
# installed at /usr/local/sbin/sensecap-backup-archive and run nightly over
# SSH by pull-pi-backup.sh on the Mac, which saves what this prints:
#
#   ssh dmercer-server-rpi-1 sudo -n /usr/local/sbin/sensecap-backup-archive > backup.tar.gz
#
# Writing to stdout rather than to a file means nothing extra is stored on
# the Pi's SD card, which is the thing the backup protects against losing.
#
# What's in the archive (each path only if it exists, stored with its full
# path minus the leading "/", so `tar -xzf ... -C /` puts it back):
#   - opt/homeassistant/config       Home Assistant's whole config directory,
#                                    including .storage (integrations, users,
#                                    dashboards). Its live SQLite database is
#                                    replaced by a consistent snapshot (see
#                                    below); the logs are left out.
#   - etc/mosquitto                  Broker config and password file.
#   - etc/sensecap-weather           Every SenseCAP daemon's .ini (credentials).
#   - etc/systemd/system/sensecap-*.service
#                                    The daemons' installed unit files.
#   - var/tmp/SenseCAP.data, var/tmp/sensecap-*
#                                    The poller's latest reading and each
#                                    daemon's status, last-published marker
#                                    and rain-tracking state (including
#                                    OpenWeatherMap's registered station id).
#   - opt/weatherstation/apache      The Apache CGI deployment and its
#                                    config.ini, minus its 5-minute cache.
#   - etc/apache2                    Apache's own config.
#   - etc/netplan                    Network (Wi-Fi) config.
#   - root/mqtt-homeassistant-login.txt
#                                    Home Assistant's broker login.
#
# The archive holds passwords and API keys in plain text. Keep it private.
#
# Exit status: 0 on success; non-zero (with a message on stderr) if not run
# as root or if the snapshot or tar fails, so the caller can tell a good
# archive from a truncated one.
set -euo pipefail

#: Home Assistant's config directory (Home Assistant Container's /config).
HA_CONFIG_DIR="/opt/homeassistant/config"

#: Home Assistant's recorder database inside HA_CONFIG_DIR. Copying it while
#: Home Assistant writes to it can capture a half-written state, so it's
#: snapshotted with SQLite's online backup API instead (see below).
HA_DB_NAME="home-assistant_v2.db"

if [[ $EUID -ne 0 ]]; then
    echo "sensecap-backup-archive: must be run as root" >&2
    exit 1
fi

# Scratch directory for the database snapshot, removed however this exits.
WORK_DIR="$(mktemp -d /tmp/sensecap-backup.XXXXXX)"
trap 'rm -rf "$WORK_DIR"' EXIT

# ---------------------------------------------------------------------------
# Consistent snapshot of Home Assistant's database. Python's sqlite3
# Connection.backup() uses SQLite's online backup API, which copies a
# consistent state even while Home Assistant keeps writing. The snapshot is
# placed where the live file sits in the archive (via tar's --transform
# below), so a restore looks exactly like the original directory.
# ---------------------------------------------------------------------------
DB_SNAPSHOT=""
if [[ -f "$HA_CONFIG_DIR/$HA_DB_NAME" ]]; then
    DB_SNAPSHOT="$WORK_DIR/$HA_DB_NAME"
    python3 - "$HA_CONFIG_DIR/$HA_DB_NAME" "$DB_SNAPSHOT" <<'PYEOF'
import sqlite3
import sys

source = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True, timeout=60)
target = sqlite3.connect(sys.argv[2])
with target:
    source.backup(target)
source.close()
target.close()
PYEOF
fi

# ---------------------------------------------------------------------------
# Build the path list from whatever exists, relative to "/".
# ---------------------------------------------------------------------------
PATHS=()
for path in \
    "$HA_CONFIG_DIR" \
    /etc/mosquitto \
    /etc/sensecap-weather \
    /opt/weatherstation/apache \
    /etc/apache2 \
    /etc/netplan \
    /root/mqtt-homeassistant-login.txt \
    /var/tmp/SenseCAP.data \
    /etc/systemd/system/sensecap-*.service \
    /var/tmp/sensecap-*; do
    [[ -e "$path" ]] && PATHS+=("${path#/}")
done

# The snapshot goes in under the live database's name, via --transform,
# which rewrites only that one member name.
EXTRA=()
TRANSFORM=()
if [[ -n "$DB_SNAPSHOT" ]]; then
    EXTRA=(-C "$WORK_DIR" "$HA_DB_NAME")
    TRANSFORM=(--transform "s#^$HA_DB_NAME\$#${HA_CONFIG_DIR#/}/$HA_DB_NAME#")
fi

# The live database (and its -wal/-shm files), logs, and the Apache
# response cache are excluded: the snapshot replaces the first, and the
# rest are either regenerated or not worth restoring.
tar -czf - \
    --exclude="${HA_CONFIG_DIR#/}/$HA_DB_NAME" \
    --exclude="${HA_CONFIG_DIR#/}/$HA_DB_NAME-wal" \
    --exclude="${HA_CONFIG_DIR#/}/$HA_DB_NAME-shm" \
    --exclude="${HA_CONFIG_DIR#/}/home-assistant.log*" \
    --exclude="opt/weatherstation/apache/cache" \
    --exclude="__pycache__" \
    "${TRANSFORM[@]}" \
    -C / "${PATHS[@]}" \
    "${EXTRA[@]}"
