#!/usr/bin/env bash
# Native macOS phase 1.  No root needed.
#   ./run_macos.sh [host] [port] [raise-at-seconds]
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ART="$HERE/.tmp"
mkdir -p "$ART"
CC=${CC:-cc}

$CC -O2 -Wall -o "$ART/macos_phase1" "$HERE/macos_phase1.c" || exit 1
"$ART/macos_phase1" "${1:-1.1.1.1}" "${2:-80}" "${3:-2.5}"
