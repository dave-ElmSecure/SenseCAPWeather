#!/usr/bin/env bash
# awekas-publisher-restart.sh — restart the sensecap-awekas-publisher systemd service.
#
# See awekas-publisher-start.sh for why this is a thin systemctl wrapper.
#
# Usage: sudo bash awekas-publisher-restart.sh
set -euo pipefail
exec systemctl restart sensecap-awekas-publisher
