#!/usr/bin/env bash
# cwop-publisher-restart.sh — restart the sensecap-cwop-publisher systemd service.
#
# See cwop-publisher-start.sh for why this is a thin systemctl wrapper.
#
# Usage: sudo bash cwop-publisher-restart.sh
set -euo pipefail
exec systemctl restart sensecap-cwop-publisher
