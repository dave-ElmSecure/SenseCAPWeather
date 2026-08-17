#!/usr/bin/env bash
# poller-stop.sh — stop the sensecap-poller systemd service.
#
# See poller-start.sh for why this is a thin systemctl wrapper. Stopping
# sends SIGTERM, which poller.py's signal handler turns into a prompt,
# graceful shutdown (see _ShutdownRequested in poller.py) rather than
# waiting out the rest of the current poll interval.
#
# Usage: sudo bash poller-stop.sh
set -euo pipefail
exec systemctl stop sensecap-poller
