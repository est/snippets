#!/usr/bin/env bash
# End-to-end native macOS test:
#   macOS client -> OrbStack VM (silent router) -> netns server
#
# The mac sends a SYN with TTL=1.  The VM routes it toward the netns server,
# decrements TTL to 0 and drops it, and its ICMP is filtered, so the mac sees
# a blackhole and retransmits.  At 1.2s we raise IP_TTL to 64; the next SYN
# retransmission completes the handshake.  (macOS keepinit is 3s, so the
# TTL must be raised before then.)
set -uo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ART="$HERE/.tmp"
mkdir -p "$ART"
ADDR=${ADDR:-192.168.138.50}
GW=${GW:-192.168.138.1}
NS=${NS:-tc_m}
VETH=${VETH:-v2h}
VM_IFACE=${VM_IFACE:-eth0}
HOST=${HOST:-$ADDR}
PORT=${PORT:-9000}
RAISE_AT=${RAISE_AT:-1.2}
CC=${CC:-cc}

orb -m ubuntu bash -c "cd '$HERE' && gcc -O2 -Wall -o '$ART/tcp_server' tcp_server.c" || exit 1
$CC -O2 -Wall -o "$ART/macos_phase1" "$HERE/macos_phase1.c" || exit 1

orb -m ubuntu sudo bash -c "ADDR='$ADDR' GW='$GW' NS='$NS' VETH='$VETH' VM_IFACE='$VM_IFACE' bash '$HERE/topo_macos.sh' up" || exit 1
trap "orb -m ubuntu sudo bash -c \"NS='$NS' VETH='$VETH' VM_IFACE='$VM_IFACE' bash '$HERE/topo_macos.sh' down\" >/dev/null 2>&1" EXIT

( orb -m ubuntu sudo bash -c "timeout 25 ip netns exec '$NS' '$ART/tcp_server' $PORT 0 >/tmp/ms.out 2>/tmp/ms.err" & )
sleep 0.8

echo "=== mac client: $HOST:$PORT, TTL=1 then raise at ${RAISE_AT}s ==="
"$ART/macos_phase1" "$HOST" "$PORT" "$RAISE_AT"
rc=$?
sleep 0.5
echo "=== server (inside netns) ==="
orb -m ubuntu sudo cat /tmp/ms.err
exit $rc
