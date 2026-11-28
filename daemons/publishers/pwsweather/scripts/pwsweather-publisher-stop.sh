#!/usr/bin/env bash
# pwsweather-publisher-stop.sh — stop the sensecap-pwsweather-publisher systemd service.
#
# See pwsweather-publisher-start.sh for why this is a thin systemctl wrapper.
# Stopping sends SIGTERM, which publisher.py's signal handler turns into a
# prompt, graceful shutdown (see _ShutdownRequested in publisher.py)
# rather than waiting out the rest of the current check interval.
#
# Usage: sudo bash pwsweather-publisher-stop.sh
set -euo pipefail
exec systemctl stop sensecap-pwsweather-publisher
