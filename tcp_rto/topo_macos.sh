#!/usr/bin/env bash
# VM-side helper for the native macOS test.
#
# The macOS host already has an on-link route for 192.168.138.0/23 on
# bridge100.  We put a server in a netns behind the OrbStack VM and turn the
# VM into a router for that address (proxy ARP).  The VM also filters the
# ICMP time-exceeded it generates, so a TTL=1 packet becomes a silent
# blackhole instead of aborting the macOS connect().
#
# Requires root inside the OrbStack Linux VM.
set -euo pipefail

NS=${NS:-tc_m}
VETH=${VETH:-v2h}
PEER=${PEER:-v2n}
ADDR=${ADDR:-192.168.138.50}
GW=${GW:-192.168.138.1}
VM_IFACE=${VM_IFACE:-eth0}

cleanup() {
  ip netns del "$NS" 2>/dev/null || true
  ip link del "$VETH" 2>/dev/null || true
  nft delete table ip tcp_rto 2>/dev/null || true
  sysctl -qw "net.ipv4.conf.${VM_IFACE}.proxy_arp=0" 2>/dev/null || true
}

setup() {
  cleanup
  ip netns add "$NS"
  ip link add "$VETH" type veth peer name "$PEER"
  ip link set "$PEER" netns "$NS"
  ip addr add "$GW/24" dev "$VETH"
  ip -n "$NS" addr add "$ADDR/24" dev "$PEER"
  ip link set "$VETH" up
  ip -n "$NS" link set "$PEER" up
  ip -n "$NS" link set lo up
  ip -n "$NS" route add default via "$GW"

  sysctl -qw net.ipv4.ip_forward=1
  sysctl -qw "net.ipv4.conf.${VM_IFACE}.proxy_arp=1"
  sysctl -qw net.ipv4.conf.all.proxy_arp=1
  sysctl -qw net.ipv4.conf.all.rp_filter=0
  sysctl -qw "net.ipv4.conf.${VM_IFACE}.rp_filter=0"
  sysctl -qw "net.ipv4.conf.${VETH}.rp_filter=0"

  # Blackhole: drop the router's own ICMP time-exceeded.
  nft add table ip tcp_rto
  nft 'add chain ip tcp_rto out { type filter hook output priority 0; }'
  nft add rule ip tcp_rto out icmp type time-exceeded drop
}

case "${1:-up}" in
  up)   setup;   echo "macOS test topology up: server $ADDR in netns $NS" ;;
  down) cleanup; echo "macOS test topology down" ;;
  *) echo "usage: $0 [up|down]" >&2; exit 2 ;;
esac
