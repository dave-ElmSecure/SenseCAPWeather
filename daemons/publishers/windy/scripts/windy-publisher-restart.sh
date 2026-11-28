#!/usr/bin/env bash
# windy-publisher-restart.sh — restart the sensecap-windy-publisher systemd service.
#
# See windy-publisher-start.sh for why this is a thin systemctl wrapper.
#
# Usage: sudo bash windy-publisher-restart.sh
set -euo pipefail
exec systemctl restart sensecap-windy-publisher
