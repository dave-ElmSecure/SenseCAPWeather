#!/usr/bin/env bash
# wu-publisher-restart.sh — restart the sensecap-wu-publisher systemd service.
#
# See wu-publisher-start.sh for why this is a thin systemctl wrapper.
#
# Usage: sudo bash wu-publisher-restart.sh
set -euo pipefail
exec systemctl restart sensecap-wu-publisher
