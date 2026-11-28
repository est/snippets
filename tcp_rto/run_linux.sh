#!/usr/bin/env bash
# Runs both phases inside the OrbStack Linux VM.  Must be executed as root
# (netns + tcpdump), e.g.:
#
#   orb -m ubuntu sudo bash run_linux.sh
#
set -uo pipefail

HERE=$(cd "$(dirname "$0")" && pwd)
ART="$HERE/.tmp"
mkdir -p "$ART"

NS_C=tc_c
NS_R=tc_r
NS_S=tc_s
PORT=${PORT:-9000}
LEN=${LEN:-4096}
WAIT_MS=${WAIT_MS:-300}
CC=${CC:-gcc}

cleanup() { "$HERE/topo.sh" down >/dev/null 2>&1 || true; }
trap cleanup EXIT

echo "### building"
"$HERE/topo.sh" up
$CC -O2 -Wall -o "$ART/tcp_server"    "$HERE/tcp_server.c"    || exit 1
$CC -O2 -Wall -o "$ART/phase1_client" "$HERE/phase1_client.c" || exit 1
$CC -O2 -Wall -o "$ART/phase2_client" "$HERE/phase2_client.c" || exit 1

echo
echo "================ PHASE 1: low TTL -> SYN dies in the middle -> retransmit ================"
timeout 40 ip netns exec $NS_S "$ART/tcp_server" "$PORT" 16 >"$ART/p1_server.out" 2>"$ART/p1_server.err" &
SRV=$!
sleep 0.4
ip netns exec $NS_R tcpdump --immediate-mode -U -i vr1 -n -s0 -w "$ART/p1_vr1.pcap" "tcp port $PORT" >/dev/null 2>&1 &
TD1=$!
ip netns exec $NS_R tcpdump --immediate-mode -U -i vr2 -n -s0 -w "$ART/p1_vr2.pcap" "tcp port $PORT" >/dev/null 2>&1 &
TD2=$!
sleep 0.4
timeout 30 ip netns exec $NS_C "$ART/phase1_client" 10.0.2.2 "$PORT" 2.5 2>"$ART/p1_client.err"
sleep 1.5
kill -INT $TD1 $TD2 2>/dev/null; wait $TD1 $TD2 2>/dev/null
kill $SRV 2>/dev/null; wait $SRV 2>/dev/null

echo "--- client log ---"
cat "$ART/p1_client.err"
echo "--- router ingress (vr1): what an on-path observer sees ---"
python3 "$HERE/analyze_pcap.py" "$ART/p1_vr1.pcap" --syn
echo "--- router egress (vr2): what actually reaches the server ---"
python3 "$HERE/analyze_pcap.py" "$ART/p1_vr2.pcap" --syn

echo
echo "================ PHASE 2: MSG_ZEROCOPY rewrite between tx and retransmit ================"
timeout 40 ip netns exec $NS_S "$ART/tcp_server" "$PORT" "$LEN" >"$ART/p2_server.out" 2>"$ART/p2_server.err" &
SRV=$!
sleep 0.4
ip netns exec $NS_R tcpdump --immediate-mode -U -i vr1 -n -s0 -w "$ART/p2_vr1.pcap" "tcp port $PORT" >/dev/null 2>&1 &
TD1=$!
ip netns exec $NS_R tcpdump --immediate-mode -U -i vr2 -n -s0 -w "$ART/p2_vr2.pcap" "tcp port $PORT" >/dev/null 2>&1 &
TD2=$!
sleep 0.4
timeout 30 ip netns exec $NS_C "$ART/phase2_client" 10.0.2.2 "$PORT" "$LEN" "$WAIT_MS" 2>"$ART/p2_client.err"
sleep 2.5
kill -INT $TD1 $TD2 2>/dev/null; wait $TD1 $TD2 2>/dev/null
kill $SRV 2>/dev/null; wait $SRV 2>/dev/null

echo "--- client log ---"
cat "$ART/p2_client.err"
echo "--- server log (ground truth: what the endpoint received) ---"
cat "$ART/p2_server.err"
echo "--- router ingress (vr1): data segments the middle observes ---"
python3 "$HERE/analyze_pcap.py" "$ART/p2_vr1.pcap" --data
echo "--- router egress (vr2): data segments that reach the server ---"
python3 "$HERE/analyze_pcap.py" "$ART/p2_vr2.pcap" --data

echo
echo "### artifacts in $ART"

# Hand artifacts back to the invoking macOS user when run through sudo.
if [ -n "${SUDO_UID:-}" ]; then
  chown -R "$SUDO_UID:${SUDO_GID:-$SUDO_UID}" "$ART" 2>/dev/null || true
fi
