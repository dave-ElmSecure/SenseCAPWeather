#!/usr/bin/env bash
# wu-publisher-stop.sh — stop the sensecap-wu-publisher systemd service.
#
# See wu-publisher-start.sh for why this is a thin systemctl wrapper.
# Stopping sends SIGTERM, which publisher.py's signal handler turns into a
# prompt, graceful shutdown (see _ShutdownRequested in publisher.py)
# rather than waiting out the rest of the current check interval.
#
# Usage: sudo bash wu-publisher-stop.sh
set -euo pipefail
exec systemctl stop sensecap-wu-publisher
