#!/usr/bin/env python3
"""Tiny dependency-free pcap reader for the POC.

Prints one line per IPv4/TCP packet with timestamp, TTL, flags, seq/ack and a
summary of the payload.  Use --syn to only show SYN segments, --data to only
show segments that carry payload.
"""
import argparse
import socket
import struct
import sys


def read_pcap(path):
    with open(path, "rb") as f:
        data = f.read()
    if len(data) < 24:
        raise SystemExit(f"{path}: too short")
    magic = struct.unpack("<I", data[:4])[0]
    if magic == 0xA1B2C3D4:
        endian, nano = "<", False
    elif magic == 0xA1B23C4D:
        endian, nano = "<", True
    elif magic == 0xD4C3B2A1:
        endian, nano = ">", False
    else:
        raise SystemExit(f"{path}: unsupported magic {magic:#x}")
    off = 24
    idx = 0
    while off + 16 <= len(data):
        ts_sec, ts_frac, incl, _orig = struct.unpack(endian + "IIII", data[off:off + 16])
        off += 16
        pkt = data[off:off + incl]
        off += incl
        ts = ts_sec + ts_frac / (1e9 if nano else 1e6)
        yield idx, ts, pkt
        idx += 1


def parse(pkt):
    if len(pkt) < 14:
        return None
    ethertype = struct.unpack("!H", pkt[12:14])[0]
    if ethertype != 0x0800:
        return None
    l3 = pkt[14:]
    if len(l3) < 20:
        return None
    vihl = l3[0]
    ihl = (vihl & 0x0F) * 4
    if ihl < 20 or len(l3) < ihl:
        return None
    ttl = l3[8]
    proto = l3[9]
    if proto != 6:
        return None
    total = struct.unpack("!H", l3[2:4])[0]
    src = socket.inet_ntoa(l3[12:16])
    dst = socket.inet_ntoa(l3[16:20])
    l4 = l3[ihl:total]
    if len(l4) < 20:
        return None
    sport, dport, seq, ack, doff_flags, _win, _chk, _urg = struct.unpack("!HHIIHHHH", l4[:20])
    doff = (doff_flags >> 12) * 4
    flags = doff_flags & 0x1FF
    payload = l4[doff:]
    return dict(ttl=ttl, src=src, dst=dst, sport=sport, dport=dport,
                seq=seq, ack=ack, flags=flags, payload=payload)


def flagstr(f):
    names = [(0x02, "SYN"), (0x10, "ACK"), (0x01, "FIN"), (0x04, "RST"),
             (0x08, "PSH"), (0x20, "URG")]
    return ",".join(n for b, n in names if f & b) or "-"


def payload_summary(p):
    if not p:
        return "len=0"
    uniq = set(p)
    if uniq == {ord("A")}:
        kind = "'A'"
    elif uniq == {ord("B")}:
        kind = "'B'"
    elif len(uniq) == 1:
        kind = repr(chr(next(iter(uniq))))
    else:
        kind = "mixed"
    return f"len={len(p)} payload={kind}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pcap")
    ap.add_argument("--syn", action="store_true")
    ap.add_argument("--data", action="store_true")
    ap.add_argument("--port", type=int, default=None)
    args = ap.parse_args()

    rows = []
    first_ts = None
    for idx, ts, pkt in read_pcap(args.pcap):
        if first_ts is None:
            first_ts = ts
        info = parse(pkt)
        if info is None:
            continue
        if args.port is not None and args.port not in (info["sport"], info["dport"]):
            continue
        if args.syn and not (info["flags"] & 0x02):
            continue
        if args.data and len(info["payload"]) == 0:
            continue
        rows.append((idx, ts, info))

    if not rows:
        print("  (no matching packets)")
        return

    t_base = first_ts if first_ts is not None else 0.0
    for idx, ts, i in rows:
        print(f"  #{idx:<3} t={ts - t_base:7.3f}s ttl={i['ttl']:<3} "
              f"{i['src']}:{i['sport']} -> {i['dst']}:{i['dport']} "
              f"flags={flagstr(i['flags']):<11} seq={i['seq']} ack={i['ack']} "
              f"{payload_summary(i['payload'])}")


if __name__ == "__main__":
    main()
