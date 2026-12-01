#!/usr/bin/env bash
# publishers-status.sh — one-table summary of every installed SenseCAP
# publisher daemon (Weather Underground, CWOP, PWSWeather, Windy,
# Weathercloud, OpenWeatherMap, AWEKAS).
#
# For each installed publisher it shows: an overall verdict (OK / FAILING /
# STOPPED / NO DATA), the systemd service state, how long ago it last sent
# a reading, its last successful and failed requests, and its request
# counts, followed by each one's last error. All the work is done by
# publishers_status.py beside this script; see its docstring for where each
# column comes from. For the full report on one publisher, use that
# publisher's own *-publisher-status.sh.
#
# Usage: bash publishers-status.sh [--all]
#   --all   also list publishers that aren't installed
# (no sudo needed — everything it reads is world-readable)
#
# Exit status: 0 all installed publishers OK, 1 any stopped/failing/no
# data yet, 2 none installed.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

exec python3 "$SCRIPT_DIR/publishers_status.py" "$@"
