#!/usr/bin/env bash
# cwop-publisher-stop.sh — stop the sensecap-cwop-publisher systemd service.
#
# See cwop-publisher-start.sh for why this is a thin systemctl wrapper.
# Stopping sends SIGTERM, which publisher.py's signal handler turns into a
# prompt, graceful shutdown (see _ShutdownRequested in publisher.py)
# rather than waiting out the rest of the current check interval.
#
# Usage: sudo bash cwop-publisher-stop.sh
set -euo pipefail
exec systemctl stop sensecap-cwop-publisher
