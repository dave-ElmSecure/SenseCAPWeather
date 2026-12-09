#!/bin/bash
#
# pull-pi-backup.sh — pull a backup of the SenseCAP Weather Pi to this Mac.
#
# Run hourly by launchd (see org.davemercer.sensecap-pi-backup.plist,
# installed by install-mac.sh). Each run:
#   1. Does nothing if the newest backup is less than MIN_AGE_HOURS old, so
#      in practice a backup is taken once a day. Hourly runs rather than one
#      fixed time mean a night the Mac is asleep, shut or away from home
#      only delays the backup until the Mac is next on the Pi's network.
#   2. Otherwise runs sensecap-backup-archive on the Pi over SSH and saves
#      its output as <host>-YYYYMMDD-HHMMSS.tar.gz in BACKUP_DIR, first to a
#      temporary name, keeping it only if SSH succeeded and the archive
#      reads back as a valid gzipped tar.
#   3. After a good backup, deletes backups older than KEEP_DAYS days, but
#      always keeps the newest KEEP_MIN, so a long run of failures never
#      deletes the last good backups.
#   4. If the newest backup is more than ALERT_AGE_DAYS old, shows a macOS
#      notification so a silently broken backup gets noticed.
#
# Every run that does something appends a line to LOG_FILE.
#
# Usage: pull-pi-backup.sh [--force]   (--force skips the age check in step 1)
#
# Settings can be overridden with environment variables of the same names
# (e.g. in the launchd plist), but the defaults are what install-mac.sh uses.
set -uo pipefail

#: SSH host the Pi is reached at. Uses ~/.ssh/config and the user's SSH key;
#: there's no password prompt (BatchMode), since nobody is there to answer.
PI_HOST="${PI_HOST:-dmercer-server-rpi-1}"

#: Command run on the Pi; installed there by install-mac.sh. Needs sudo
#: without a password for the SSH user, which the Pi's admin account has.
REMOTE_COMMAND="sudo -n /usr/local/sbin/sensecap-backup-archive"

#: Where backups are kept on this Mac. Created 0700, since backups contain
#: passwords and API keys.
BACKUP_DIR="${BACKUP_DIR:-$HOME/Backups/$PI_HOST}"

#: Log of every backup attempt.
LOG_FILE="${LOG_FILE:-$HOME/Library/Logs/sensecap-pi-backup.log}"

#: A new backup is taken once the newest is at least this many hours old.
#: 20 rather than 24, so the daily backup doesn't drift later by an hour or
#: so each day.
MIN_AGE_HOURS="${MIN_AGE_HOURS:-20}"

#: Backups older than this many days are deleted (after a good backup).
KEEP_DAYS="${KEEP_DAYS:-30}"

#: The newest this-many backups are never deleted, however old.
KEEP_MIN="${KEEP_MIN:-7}"

#: Show a notification when the newest backup is more than this many days old.
ALERT_AGE_DAYS="${ALERT_AGE_DAYS:-3}"

#: Longest an SSH connection may take to open, in seconds.
SSH_CONNECT_TIMEOUT=15

FORCE=0
[[ "${1:-}" == "--force" ]] && FORCE=1

# Appends a timestamped line to LOG_FILE (and to stdout, for manual runs).
log() {
    local line
    line="$(date '+%Y-%m-%d %H:%M:%S') $*"
    echo "$line" >> "$LOG_FILE"
    echo "$line"
}

# Prints the path of the newest backup, or nothing if there are none.
newest_backup() {
    ls -1t "$BACKUP_DIR"/"$PI_HOST"-*.tar.gz 2>/dev/null | head -1
}

# Prints a file's age in whole hours.
age_hours() {
    echo $(( ( $(date +%s) - $(stat -f %m "$1") ) / 3600 ))
}

# Shows a macOS notification if the newest backup is older than ALERT_AGE_DAYS
# (or there is none at all).
alert_if_stale() {
    local newest
    newest="$(newest_backup)"
    if [[ -z "$newest" ]]; then
        osascript -e "display notification \"No backup of $PI_HOST has been taken yet. See $LOG_FILE.\" with title \"Pi backup\"" >/dev/null 2>&1
    elif (( $(age_hours "$newest") > ALERT_AGE_DAYS * 24 )); then
        osascript -e "display notification \"The newest backup of $PI_HOST is $(( $(age_hours "$newest") / 24 )) days old. See $LOG_FILE.\" with title \"Pi backup\"" >/dev/null 2>&1
    fi
}

mkdir -p "$(dirname "$LOG_FILE")"
mkdir -p "$BACKUP_DIR" && chmod 700 "$BACKUP_DIR"

# One run at a time: launchd's at-load run and a manual or installer run
# can otherwise start in the same second and write the same file. mkdir is
# atomic, so it doubles as a lock. A lock older than LOCK_STALE_MINUTES is
# left over from a run that was killed, and is taken over.
#: Lock directory; exists only while a run is in progress.
LOCK_DIR="$BACKUP_DIR/.lock"
#: Minutes after which an existing lock is treated as abandoned.
LOCK_STALE_MINUTES=30
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
    if [[ -n "$(find "$LOCK_DIR" -maxdepth 0 -mmin +"$LOCK_STALE_MINUTES" -print 2>/dev/null)" ]]; then
        rmdir "$LOCK_DIR" 2>/dev/null; mkdir "$LOCK_DIR" 2>/dev/null || exit 0
    else
        exit 0
    fi
fi
trap 'rmdir "$LOCK_DIR" 2>/dev/null' EXIT

NEWEST="$(newest_backup)"
if [[ "$FORCE" -eq 0 && -n "$NEWEST" ]] && (( $(age_hours "$NEWEST") < MIN_AGE_HOURS )); then
    exit 0
fi

STAMP="$(date '+%Y%m%d-%H%M%S')"
FINAL="$BACKUP_DIR/$PI_HOST-$STAMP.tar.gz"
PARTIAL="$FINAL.partial"

umask 077
if ! ssh -o BatchMode=yes -o ConnectTimeout="$SSH_CONNECT_TIMEOUT" "$PI_HOST" "$REMOTE_COMMAND" > "$PARTIAL" 2>> "$LOG_FILE"; then
    rm -f "$PARTIAL"
    log "FAILURE: could not get a backup from $PI_HOST (Mac asleep, off the home network, or the Pi is down?)"
    alert_if_stale
    exit 1
fi
if ! tar -tzf "$PARTIAL" > /dev/null 2>&1; then
    rm -f "$PARTIAL"
    log "FAILURE: the backup from $PI_HOST was not a valid archive"
    alert_if_stale
    exit 1
fi
mv "$PARTIAL" "$FINAL"
log "SUCCESS: saved $FINAL ($(du -h "$FINAL" | cut -f1 | tr -d ' '))"

# Prune: everything older than KEEP_DAYS, except the newest KEEP_MIN.
ls -1t "$BACKUP_DIR"/"$PI_HOST"-*.tar.gz 2>/dev/null | tail -n +"$((KEEP_MIN + 1))" | while IFS= read -r old; do
    if [[ -n "$(find "$old" -mtime +"$KEEP_DAYS" -print)" ]]; then
        rm -f "$old" && log "INFO: deleted old backup $old"
    fi
done

exit 0
