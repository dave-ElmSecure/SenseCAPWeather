#!/usr/bin/env bash
# owm-publisher-start.sh — start the sensecap-owm-publisher systemd service.
#
# Thin wrapper around systemctl (this daemon runs under systemd once
# installed — see daemons/publishers/openweathermap/installer/
# sensecap-owm-publisher.service — so starting/stopping/restarting it is
# really systemd's job; these scripts exist to give it the well-known
# single-purpose entry points that daemons/REQUIREMENTS.md's "Status
# Reporting" section asks for). Mirrors daemons/poller/scripts/
# poller-start.sh exactly, one service name apart.
#
# Usage: sudo bash owm-publisher-start.sh
set -euo pipefail
exec systemctl start sensecap-owm-publisher
