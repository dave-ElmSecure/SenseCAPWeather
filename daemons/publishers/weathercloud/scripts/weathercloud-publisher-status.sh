#!/usr/bin/env bash
# weathercloud-publisher-status.sh — report the sensecap-weathercloud-publisher daemon's status.
#
# Combines two views, both required by daemons/REQUIREMENTS.md's "Status
# Reporting" section — see daemons/poller/scripts/poller-status.sh for the
# full reasoning, mirrored here exactly:
#   1. `systemctl status` — is the process itself currently running.
#   2. status_report.py — this daemon's own recorded metrics (last
#      started, last error and its detail, HTTP request counts, time
#      since the last successful/failed publish attempt). Reads
#      /var/tmp/sensecap-weathercloud-publisher.status.json directly, so this half
#      of the report still works even if the service is currently stopped
#      or has crashed.
#
# Usage: bash weathercloud-publisher-status.sh   (no sudo needed — both sources are
#                                        world-readable)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DIR="$(cd "$SCRIPT_DIR/../src" && pwd)"

echo "== systemd service status =="
systemctl status sensecap-weathercloud-publisher --no-pager || true

echo
echo "== recorded daemon status =="
python3 "$SRC_DIR/status_report.py"
