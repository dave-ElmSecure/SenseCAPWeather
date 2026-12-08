#!/usr/bin/env bash
# daemons-status.sh — one-table summary of the SenseCAP poller and every
# installed publisher daemon (Weather Underground, CWOP, PWSWeather, Windy,
# Weathercloud, OpenWeatherMap, AWEKAS).
#
# For the poller (first row) and each installed publisher it shows: an
# overall verdict (OK / FAILING / STOPPED / NO DATA), the systemd service
# state, how old its newest reading is (the one the poller last wrote to
# /var/tmp/SenseCAP.data, or the one a publisher last sent), its last
# successful and failed requests, and its request counts, followed by each
# one's last error. All the work is done by daemons_status.py beside
# this script; see its docstring for where each column comes from. For the
# full report on one daemon, use poller-status.sh or that publisher's own
# *-publisher-status.sh.
#
# Usage: bash daemons-status.sh [--all]
#   --all   also list daemons that aren't installed
# (no sudo needed — everything it reads is world-readable)
#
# Exit status: 0 poller and all installed publishers OK, 1 any stopped/
# failing/no data yet, 2 neither the poller nor any publisher installed.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

exec python3 "$SCRIPT_DIR/daemons_status.py" "$@"
