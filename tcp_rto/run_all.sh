#!/usr/bin/env bash
# Run both platform demos in sequence.
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)

echo "############################## native macOS ##############################"
"$HERE/run_macos_via_vm.sh" || true

echo
echo "############################## OrbStack Linux ###########################"
orb -m ubuntu sudo bash "$HERE/run_linux.sh"
