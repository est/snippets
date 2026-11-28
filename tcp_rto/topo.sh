#!/usr/bin/env bash
# 3-node topology, all inside Linux network namespaces:
#
#   [tc_c client 10.0.1.2] --vc-- [tc_r router 10.0.1.1 | 10.0.2.1] --vr2-- [tc_s server 10.0.2.2]
#
# The router is a normal IP forwarder: it decrements TTL and drops packets
# whose TTL would reach 0 (sending ICMP time-exceeded).  It is also where we
# run tcpdump to play the role of an on-path observer / MITM.
#
# Requires root.  Run inside the OrbStack Linux VM.
set -euo pipefail

NS_C=tc_c
NS_R=tc_r
NS_S=tc_s

del_ns() { ip netns del "$1" 2>/dev/null || true; }

cleanup() {
  del_ns "$NS_C"
  del_ns "$NS_R"
  del_ns "$NS_S"
}

setup() {
  cleanup
  ip netns add "$NS_C"
  ip netns add "$NS_R"
  ip netns add "$NS_S"

  # client <-> router
  ip link add vc type veth peer name vr1
  ip link set vc netns "$NS_C"
  ip link set vr1 netns "$NS_R"
  ip -n "$NS_C" addr add 10.0.1.2/24 dev vc
  ip -n "$NS_R" addr add 10.0.1.1/24 dev vr1

  # router <-> server
  ip link add vr2 type veth peer name vs
  ip link set vr2 netns "$NS_R"
  ip link set vs netns "$NS_S"
  ip -n "$NS_R" addr add 10.0.2.1/24 dev vr2
  ip -n "$NS_S" addr add 10.0.2.2/24 dev vs

  for n in "$NS_C" "$NS_R" "$NS_S"; do ip -n "$n" link set lo up; done
  ip -n "$NS_C" link set vc up
  ip -n "$NS_R" link set vr1 up
  ip -n "$NS_R" link set vr2 up
  ip -n "$NS_S" link set vs up

  ip -n "$NS_C" route add default via 10.0.1.1
  ip -n "$NS_S" route add default via 10.0.2.1

  ip netns exec "$NS_R" sysctl -qw net.ipv4.ip_forward=1

  # Natural TTL expiry makes the router emit ICMP time-exceeded, and that
  # ICMP aborts a SYN_SENT socket (connect() fails with EHOSTUNREACH) instead
  # of letting TCP retransmit.  A real middlebox that silently drops the
  # packet (or a network that filters ICMP) produces a blackhole, which is the
  # case we actually want to study.  Filter the router-generated ICMP so the
  # sender sees a blackhole.
  ip netns exec "$NS_R" nft -f - <<'NFT'
table ip tcp_rto {
  chain out {
    type filter hook output priority 0; policy accept;
    icmp type time-exceeded drop
  }
}
NFT

  # Turn off checksum/GSO offloads on the veths so that every transmit,
  # including retransmits, computes the TCP checksum in software over the
  # *current* page contents.  This makes the payload-rewrite test honest.
  if command -v ethtool >/dev/null 2>&1; then
    for pair in "$NS_C vc" "$NS_R vr1" "$NS_R vr2" "$NS_S vs"; do
      set -- $pair
      ip netns exec "$1" ethtool -K "$2" tx off rx off tso off gso off \
        >/dev/null 2>&1 || true
    done
  fi
}

case "${1:-up}" in
  up|setup)   setup;   echo "topology up" ;;
  down|clean) cleanup; echo "topology down" ;;
  *) echo "usage: $0 [up|down]" >&2; exit 2 ;;
esac
