#!/usr/bin/env bash
# weathercloud-publisher-stop.sh — stop the sensecap-weathercloud-publisher systemd service.
#
# See weathercloud-publisher-start.sh for why this is a thin systemctl wrapper.
# Stopping sends SIGTERM, which publisher.py's signal handler turns into a
# prompt, graceful shutdown (see _ShutdownRequested in publisher.py)
# rather than waiting out the rest of the current check interval.
#
# Usage: sudo bash weathercloud-publisher-stop.sh
set -euo pipefail
exec systemctl stop sensecap-weathercloud-publisher
