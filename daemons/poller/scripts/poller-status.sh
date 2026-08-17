#!/usr/bin/env bash
# poller-status.sh — report the sensecap-poller daemon's status.
#
# Combines two views, both required by daemons/REQUIREMENTS.md's "Status
# Reporting" section:
#   1. `systemctl status` — is the process itself currently running,
#      and how did it last exit if not.
#   2. status_report.py — the daemon's own recorded metrics that
#      systemctl has no idea about: last started, last error and its
#      detail, HTTP request counts, and time since the last successful/
#      failed request. Reads /var/tmp/sensecap-poller.status.json
#      directly, so this half of the report still works even if the
#      service is currently stopped or has crashed.
#
# Usage: bash poller-status.sh   (no sudo needed — both sources are
#                                  world-readable)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DIR="$(cd "$SCRIPT_DIR/../src" && pwd)"

echo "== systemd service status =="
systemctl status sensecap-poller --no-pager || true

echo
echo "== recorded daemon status =="
python3 "$SRC_DIR/status_report.py"
