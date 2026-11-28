#!/usr/bin/env python3
"""macOS 上读取 TCP_INFO / TCP_CONNECTION_INFO 的纯 stdlib 实现。

和 Linux 完全不一样：
  * Linux:  TCP_INFO 是公开的，getsockopt(SOL_TCP, TCP_INFO) 无参调用返回定长结构
  * macOS:  TCP_INFO(0x200) 是 **私有** API，位于 netinet/tcp_private.h，
            而且调用时必须自己传长度，内核只拷贝 min(len, sizeof(struct tcp_info))。
            公开的只有 TCP_CONNECTION_INFO(0x106)，但它 **没有 seq**。

sizeof(struct tcp_info) 在 macOS 26.7 / xnu-12377 上是 424 字节，
结构体声明在 `#pragma pack(4)` 里，所以不能靠自然对齐猜偏移，下面的偏移表
是用 offsetof() 从 XNU 头文件实测 dump 出来的（见同目录 tools/layout.c）。

关键字段：
  tcpi_snd_nxt   下一个要发出的 seq（未经缩放，32 位回绕）
  tcpi_rcv_nxt   期望收到的下一个 seq
  tcpi_txunacked 当前未确认字节数 => snd_una ≈ snd_nxt - txunacked
  tcpi_flowhash  这条连接的 hash id（和 `netstat -anv` 对着看）

注意 tcpi_snd_nxt/tcpi_rcv_nxt 没有做序列号回绕补偿，长时间跑会绕回。
"""
import socket
import struct
import sys

TCP_INFO = 0x200             # 私有：struct tcp_info
TCP_CONNECTION_INFO = 0x106  # 公开：struct tcp_connection_info（无 seq）
TCPINFO_SIZE = 424

# (name, struct fmt, offset)
FIELDS = [
    ("tcpi_state",                    "B",   0),
    ("tcpi_options",                  "B",   1),
    ("tcpi_snd_wscale",               "B",   2),
    ("tcpi_rcv_wscale",               "B",   3),
    ("tcpi_flags",                    "I",   4),
    ("tcpi_rto",                      "I",   8),
    ("tcpi_snd_mss",                  "I",  12),
    ("tcpi_rcv_mss",                  "I",  16),
    ("tcpi_rttcur",                   "I",  20),
    ("tcpi_srtt",                     "I",  24),
    ("tcpi_rttvar",                   "I",  28),
    ("tcpi_rttbest",                  "I",  32),
    ("tcpi_snd_ssthresh",             "I",  36),
    ("tcpi_snd_cwnd",                 "I",  40),
    ("tcpi_rcv_space",                "I",  44),
    ("tcpi_snd_wnd",                  "I",  48),
    ("tcpi_snd_nxt",                  "I",  52),
    ("tcpi_rcv_nxt",                  "I",  56),
    ("tcpi_last_outif",               "i",  60),
    ("tcpi_snd_sbbytes",              "I",  64),
    ("tcpi_txpackets",                "Q",  68),
    ("tcpi_txbytes",                  "Q",  76),
    ("tcpi_txretransmitbytes",        "Q",  84),
    ("tcpi_txunacked",                "Q",  92),
    ("tcpi_rxpackets",                "Q", 100),
    ("tcpi_rxbytes",                  "Q", 108),
    ("tcpi_rxduplicatebytes",         "Q", 116),
    ("tcpi_rxoutoforderbytes",        "Q", 124),
    ("tcpi_snd_bw",                   "Q", 132),
    ("tcpi_synrexmits",               "B", 140),
    ("tcpi_cell_rxpackets",           "Q", 144),
    ("tcpi_cell_rxbytes",             "Q", 152),
    ("tcpi_cell_txpackets",           "Q", 160),
    ("tcpi_cell_txbytes",             "Q", 168),
    ("tcpi_wifi_rxpackets",           "Q", 176),
    ("tcpi_wifi_rxbytes",             "Q", 184),
    ("tcpi_wifi_txpackets",           "Q", 192),
    ("tcpi_wifi_txbytes",             "Q", 200),
    ("tcpi_wired_rxpackets",          "Q", 208),
    ("tcpi_wired_rxbytes",            "Q", 216),
    ("tcpi_wired_txpackets",          "Q", 224),
    ("tcpi_wired_txbytes",            "Q", 232),
    ("tcpi_connstatus",               "I", 240),
    ("tcpi_tfo_bits",                 "H", 244),
    ("tcpi_ecn_bits",                 "H", 246),
    ("tcpi_ecn_recv_ce",              "I", 248),
    ("tcpi_ecn_recv_cwr",             "I", 252),
    ("tcpi_rcvoopack",                "I", 256),
    ("tcpi_pawsdrop",                 "I", 260),
    ("tcpi_sack_recovery_episode",    "I", 264),
    ("tcpi_reordered_pkts",           "I", 268),
    ("tcpi_dsack_sent",               "I", 272),
    ("tcpi_dsack_recvd",              "I", 276),
    ("tcpi_flowhash",                 "I", 280),
    ("tcpi_txretransmitpackets",      "Q", 284),
    ("tcpi_rcv_srtt",                 "I", 292),
    ("tcpi_client_accecn_state",      "I", 296),
    ("tcpi_server_accecn_state",      "I", 300),
    ("tcpi_ecn_capable_packets_sent",   "Q", 304),
    ("tcpi_ecn_capable_packets_acked",  "Q", 312),
    ("tcpi_ecn_capable_packets_marked", "Q", 320),
    ("tcpi_ecn_capable_packets_lost",   "Q", 328),
    ("tcpi_received_ce_packets",      "Q", 336),
    ("tcpi_received_ect0_bytes",      "Q", 344),
    ("tcpi_received_ect1_bytes",      "Q", 352),
    ("tcpi_received_ce_bytes",        "Q", 360),
    ("tcpi_delivered_ect0_bytes",     "Q", 368),
    ("tcpi_delivered_ect1_bytes",     "Q", 376),
    ("tcpi_delivered_ce_bytes",       "Q", 384),
    ("tcpi_flow_control_total_time",  "Q", 392),
    ("tcpi_rcvwnd_limited_total_time", "Q", 400),
    ("tcpi_pacing_rate",              "Q", 408),
    ("tcpi_max_pacing_rate",          "Q", 416),
]

TCP_STATES = {
    0: "CLOSED", 1: "LISTEN", 2: "SYN_SENT", 3: "SYN_RCVD",
    4: "ESTABLISHED", 5: "CLOSE_WAIT", 6: "FIN_WAIT_1", 7: "CLOSING",
    8: "LAST_ACK", 9: "FIN_WAIT_2", 10: "TIME_WAIT",
}
OPT_BITS = [(0x01, "TIMESTAMPS"), (0x02, "SACK"), (0x04, "WSCALE"), (0x08, "ECN")]
FLAG_BITS = [(0x01, "LOSSRECOVERY"), (0x02, "STREAMING_ON")]


def tcp_info(sock):
    """读 TCP_INFO(0x200)，返回 dict。socket 必须是 TCP。"""
    buf = sock.getsockopt(socket.IPPROTO_TCP, TCP_INFO, TCPINFO_SIZE)
    if len(buf) < TCPINFO_SIZE:
        raise RuntimeError(
            "内核只返回了 %d 字节，期望 %d；macOS 版本可能不匹配" % (len(buf), TCPINFO_SIZE))
    info = {}
    for name, fmt, off in FIELDS:
        info[name] = struct.unpack_from("<" + fmt, buf, off)[0]
    return info


def tcp_connection_info(sock):
    """公开 API TCP_CONNECTION_INFO(0x106)，112 字节，没有 seq，做个对照。"""
    buf = sock.getsockopt(socket.IPPROTO_TCP, TCP_CONNECTION_INFO, 112)
    return struct.unpack("<4B4I I I I I I I I I I I I I 7Q", buf)


def bits(value, table):
    names = [n for m, n in table if value & m]
    return ",".join(names) or "-"


def format_info(i):
    """把 tcp_info 打成人类可读的文本。"""
    snd_una = (i["tcpi_snd_nxt"] - i["tcpi_txunacked"]) & 0xFFFFFFFF
    rows = [
        ("state", "%d (%s)" % (i["tcpi_state"], TCP_STATES.get(i["tcpi_state"], "?"))),
        ("options", "0x%02x [%s]" % (i["tcpi_options"], bits(i["tcpi_options"], OPT_BITS))),
        ("flags", "0x%08x [%s]" % (i["tcpi_flags"], bits(i["tcpi_flags"], FLAG_BITS))),
        ("wscale snd/rcv", "%d / %d" % (i["tcpi_snd_wscale"], i["tcpi_rcv_wscale"])),
        ("rto (ms)", i["tcpi_rto"]),
        ("mss snd/rcv", "%d / %d" % (i["tcpi_snd_mss"], i["tcpi_rcv_mss"])),
        ("rtt cur/srtt/var/best", "%d / %d / %d / %d" % (
            i["tcpi_rttcur"], i["tcpi_srtt"], i["tcpi_rttvar"], i["tcpi_rttbest"])),
        ("cwnd / ssthresh", "%d / %d" % (i["tcpi_snd_cwnd"], i["tcpi_snd_ssthresh"])),
        ("snd_wnd", i["tcpi_snd_wnd"]),
        ("rcv_space", i["tcpi_rcv_space"]),
        ("snd_nxt", "0x%08x (%d)" % (i["tcpi_snd_nxt"], i["tcpi_snd_nxt"])),
        ("rcv_nxt", "0x%08x (%d)" % (i["tcpi_rcv_nxt"], i["tcpi_rcv_nxt"])),
        ("snd_una ~", "0x%08x (%d)" % (snd_una, snd_una)),
        ("txunacked", i["tcpi_txunacked"]),
        ("last_outif", i["tcpi_last_outif"]),
        ("snd_sbbytes", i["tcpi_snd_sbbytes"]),
        ("tx packets/bytes", "%d / %d" % (i["tcpi_txpackets"], i["tcpi_txbytes"])),
        ("rx packets/bytes", "%d / %d" % (i["tcpi_rxpackets"], i["tcpi_rxbytes"])),
        ("tx retrans pkt/bytes", "%d / %d" % (
            i["tcpi_txretransmitpackets"], i["tcpi_txretransmitbytes"])),
        ("rx dup / ooo bytes", "%d / %d" % (
            i["tcpi_rxduplicatebytes"], i["tcpi_rxoutoforderbytes"])),
        ("snd_bw (bit/s)", i["tcpi_snd_bw"]),
        ("pacing / max", "%d / %d" % (i["tcpi_pacing_rate"], i["tcpi_max_pacing_rate"])),
        ("flowhash", "0x%08x" % i["tcpi_flowhash"]),
    ]
    return "\n".join("%-22s = %s" % (k, v) for k, v in rows)


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 19001
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(5)
    s.connect((host, port))
    print("=== %s:%d connected ===" % (host, port))
    print(format_info(tcp_info(s)))
    s.close()


if __name__ == "__main__":
    main()
