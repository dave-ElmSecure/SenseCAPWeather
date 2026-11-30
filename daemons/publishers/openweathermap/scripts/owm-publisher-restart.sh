#!/usr/bin/env bash
# owm-publisher-restart.sh — restart the sensecap-owm-publisher systemd service.
#
# See owm-publisher-start.sh for why this is a thin systemctl wrapper.
#
# Usage: sudo bash owm-publisher-restart.sh
set -euo pipefail
exec systemctl restart sensecap-owm-publisher
