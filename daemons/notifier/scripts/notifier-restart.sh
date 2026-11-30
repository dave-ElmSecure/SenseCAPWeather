#!/usr/bin/env bash
# notifier-restart.sh — restart the sensecap-notifier systemd service.
#
# See notifier-start.sh for why this is a thin systemctl wrapper.
#
# Usage: sudo bash notifier-restart.sh
set -euo pipefail
exec systemctl restart sensecap-notifier
