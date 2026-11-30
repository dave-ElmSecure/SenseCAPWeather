#!/usr/bin/env bash
# weathercloud-publisher-restart.sh — restart the sensecap-weathercloud-publisher systemd service.
#
# See weathercloud-publisher-start.sh for why this is a thin systemctl wrapper.
#
# Usage: sudo bash weathercloud-publisher-restart.sh
set -euo pipefail
exec systemctl restart sensecap-weathercloud-publisher
