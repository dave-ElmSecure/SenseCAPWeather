#!/usr/bin/env bash
# cwop-publisher-start.sh — start the sensecap-cwop-publisher systemd service.
#
# Thin wrapper around systemctl (this daemon runs under systemd once
# installed — see daemons/publishers/cwop/installer/
# sensecap-cwop-publisher.service — so starting/stopping/restarting it is
# really systemd's job; these scripts exist to give it the well-known
# single-purpose entry points that daemons/REQUIREMENTS.md's "Status
# Reporting" section asks for). Mirrors daemons/publishers/
# weather_underground/scripts/wu-publisher-start.sh exactly, one service
# name apart.
#
# Usage: sudo bash cwop-publisher-start.sh
set -euo pipefail
exec systemctl start sensecap-cwop-publisher
