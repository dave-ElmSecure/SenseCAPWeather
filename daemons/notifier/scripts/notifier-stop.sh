#!/usr/bin/env bash
# notifier-stop.sh — stop the sensecap-notifier systemd service.
#
# See notifier-start.sh for why this is a thin systemctl wrapper.
# Stopping sends SIGTERM, which notifier.py's signal handler turns into a
# prompt, graceful shutdown (see _ShutdownRequested in notifier.py)
# rather than waiting out the rest of the current check interval.
#
# Usage: sudo bash notifier-stop.sh
set -euo pipefail
exec systemctl stop sensecap-notifier
