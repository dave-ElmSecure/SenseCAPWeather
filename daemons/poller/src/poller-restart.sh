#!/usr/bin/env bash
# poller-restart.sh — restart the sensecap-poller systemd service.
#
# See poller-start.sh for why this is a thin systemctl wrapper.
#
# Usage: sudo bash poller-restart.sh
set -euo pipefail
exec systemctl restart sensecap-poller
