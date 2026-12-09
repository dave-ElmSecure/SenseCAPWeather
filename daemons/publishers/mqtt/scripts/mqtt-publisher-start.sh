#!/usr/bin/env bash
# mqtt-publisher-start.sh — start the sensecap-mqtt-publisher systemd service.
#
# Thin wrapper around systemctl (this daemon runs under systemd once
# installed — see daemons/publishers/mqtt/installer/
# sensecap-mqtt-publisher.service — so starting/stopping/restarting it is
# really systemd's job; these scripts exist to give it the well-known
# single-purpose entry points that daemons/REQUIREMENTS.md's "Status
# Reporting" section asks for). Mirrors daemons/poller/scripts/
# poller-start.sh exactly, one service name apart.
#
# Usage: sudo bash mqtt-publisher-start.sh
set -euo pipefail
exec systemctl start sensecap-mqtt-publisher
