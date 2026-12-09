#!/usr/bin/env bash
# mqtt-publisher-restart.sh — restart the sensecap-mqtt-publisher systemd service.
#
# See mqtt-publisher-start.sh for why this is a thin systemctl wrapper.
#
# Usage: sudo bash mqtt-publisher-restart.sh
set -euo pipefail
exec systemctl restart sensecap-mqtt-publisher
