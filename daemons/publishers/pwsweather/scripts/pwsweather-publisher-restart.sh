#!/usr/bin/env bash
# pwsweather-publisher-restart.sh — restart the sensecap-pwsweather-publisher systemd service.
#
# See pwsweather-publisher-start.sh for why this is a thin systemctl wrapper.
#
# Usage: sudo bash pwsweather-publisher-restart.sh
set -euo pipefail
exec systemctl restart sensecap-pwsweather-publisher
