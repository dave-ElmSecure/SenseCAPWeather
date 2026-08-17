#!/usr/bin/env bash
# poller-start.sh — start the sensecap-poller systemd service.
#
# Thin wrapper around systemctl (this daemon runs under systemd once
# installed — see daemons/poller/installer/sensecap-poller.service — so
# starting/stopping/restarting it is really systemd's job; these scripts
# exist to give it the well-known single-purpose entry points that
# daemons/REQUIREMENTS.md's "Status Reporting" section asks for).
#
# Usage: sudo bash poller-start.sh
set -euo pipefail
exec systemctl start sensecap-poller
