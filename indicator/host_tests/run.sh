#!/bin/bash
# Builds and runs the Indicator's host-side unit tests (pure-maths
# modules only; no ESP-IDF required). Usage: bash indicator/host_tests/run.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
main="$here/../main"
out="$(mktemp -d)"
trap 'rm -rf "$out"' EXIT
cc -Wall -Wextra -Werror -std=c11 -D_DEFAULT_SOURCE -I"$here/stub" -I"$main" -o "$out/test_format" \
    "$here/test_format.c" "$main/format/astronomy.c" "$main/format/derived.c" \
    "$main/format/wind_rose.c" "$main/format/day_records.c" \
    "$main/format/i18n.c" "$main/format/i18n_strings.c" -lm
"$out/test_format"
