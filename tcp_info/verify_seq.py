#!/usr/bin/env python3
"""用 tcpdump 抓包验证 macOS TCP_INFO 里的 snd_nxt / rcv_nxt 是否可信。

流程：
  1. 起一个本地 server（127.0.0.1:PORT），只做 recv N 字节 + send M 字节
  2. tcpdump 抓 lo0 上该端口的包，写 pcap
  3. 客户端 connect → send N 字节 → recv M 字节 → 读 TCP_INFO → 发 FIN → 再读一次
  4. 解析 pcap 的 seq/ack，和 TCP_INFO 对账

tcpdump 需要 root。默认脚本自己用 `sudo -n tcpdump` 起，
如果当前 shell 的 sudo 已失效（例如 sudo 是 tty 隔离的），
就在别的终端手动起 tcpdump，然后用 SKIP_TCPDUMP=1 让脚本去读那个 pcap。

用法：
    python3 verify_seq.py                        # 自己抓 loopback
    SKIP_TCPDUMP=1 VERIFY_PCAP=/tmp/x.pcap python3 verify_seq.py
"""
import os
import socket
import struct
import subprocess
import sys
import threading
import time

from tcpinfo_macos import tcp_info

HOST = os.environ.get("VERIFY_HOST", "127.0.0.1")
PORT = int(os.environ.get("VERIFY_PORT", "19001"))
IFACE = os.environ.get("VERIFY_IFACE", "lo0")
N_SEND = int(os.environ.get("VERIFY_N", "3000"))      # 客户端发多少字节
M_SEND = int(os.environ.get("VERIFY_M", "2000"))      # 服务端回多少字节
REMOTE = HOST != "127.0.0.1"
TCPDUMP_BIN = os.environ.get("TCPDUMP_BIN", "tcpdump")


def run_server(port, n_recv, m_send, ready):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((HOST, port))
    srv.listen(1)
    ready.set()
    conn, _ = srv.accept()
    got = 0
    while got < n_recv:
        chunk = conn.recv(65536)
        if not chunk:
            break
        got += len(chunk)
    conn.sendall(b"S" * m_send)
    time.sleep(1.0)          # 留时间让客户端读完并抓包落盘
    conn.close()
    srv.close()


def parse_pcap(path):
    """极简 pcap 解析，只够用：返回 [(src_port, dst_port, seq, ack, flags, payload_len)]"""
    if not os.path.exists(path):
        raise SystemExit("找不到 pcap：%s\n"
                         "先用 tcpdump 抓一份，或设置 VERIFY_PCAP 指向已有的文件" % path)
    with open(path, "rb") as f:
        data = f.read()
    magic = data[:4]
    if magic == b"\xd4\xc3\xb2\xa1":
        endian, nano = "<", False
    elif magic == b"\xa1\xb2\xc3\xd4":
        endian, nano = ">", False
    elif magic == b"\x4d\x3c\xb2\xa1":
        endian, nano = "<", True
    elif magic == b"\xa1\xb2\x3c\x4d":
        endian, nano = ">", True
    else:
        raise RuntimeError("不认识的 pcap magic: %r" % magic)
    # linktype 在 global header 的 offset 20
    linktype = struct.unpack_from(endian + "I", data, 20)[0]
    off = 24
    out = []
    while off + 16 <= len(data):
        _, _, cap_len, _ = struct.unpack_from(endian + "IIII", data, off)
        off += 16
        frame = data[off:off + cap_len]
        off += cap_len
        if linktype == 0:       # BSD loopback（macOS lo0 其实是 Ethernet，下面再判断）
            ip_off = 4
        elif linktype == 1:     # Ethernet
            ip_off = 14
        elif linktype == 113:   # Linux SLL
            ip_off = 16
        else:                   # 兜底：找 IPv4 头
            ip_off = 14
        if len(frame) < ip_off + 20:
            continue
        if frame[ip_off] >> 4 != 4:
            continue
        ihl = (frame[ip_off] & 0x0F) * 4
        tcp_off = ip_off + ihl
        if frame[ip_off + 9] != 6:   # 只留 TCP
            continue
        if len(frame) < tcp_off + 20:
            continue
        sport, dport = struct.unpack_from(">HH", frame, tcp_off)
        seq, ack = struct.unpack_from(">II", frame, tcp_off + 4)
        doff = (frame[tcp_off + 12] >> 4) * 4
        flags = frame[tcp_off + 13]
        ip_total = struct.unpack_from(">H", frame, ip_off + 2)[0]
        payload = ip_total - ihl - doff
        out.append((sport, dport, seq, ack, flags, payload))
    return out


def main():
    ready = threading.Event()
    if not REMOTE:
        th = threading.Thread(target=run_server, args=(PORT, N_SEND, M_SEND, ready), daemon=True)
        th.start()
        ready.wait(5)

    pcap = os.path.abspath(os.environ.get("VERIFY_PCAP", "/tmp/tcpinfo.pcap"))
    dump = None
    if os.environ.get("SKIP_TCPDUMP") == "1":
        # 由外部起 tcpdump（sudo 在非 tty 环境下常常用不了）
        print("使用外部 tcpdump 抓包：", pcap)
    else:
        subprocess.run(["rm", "-f", pcap], check=False)
        dump = subprocess.Popen(
            ["sudo", "-n", TCPDUMP_BIN, "-i", IFACE, "-n", "-s", "0", "-w", pcap,
             "tcp", "port", str(PORT)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        time.sleep(1.2)
        if dump.poll() is not None:
            out = dump.stdout.read().decode(errors="replace")
            print("tcpdump 启动失败：", out)
            return 2

    c = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    c.settimeout(10)
    c.connect((HOST, PORT))
    if REMOTE:
        req = b"GET / HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n\r\n" % HOST.encode()
        c.sendall(req)
        print("已向 %s:%d 发送 %d 字节的 HTTP 请求" % (HOST, PORT, len(req)))
    else:
        c.sendall(b"C" * N_SEND)
    time.sleep(0.3)
    info_after_send = tcp_info(c)

    got = 0
    buf = b""
    try:
        while True:
            chunk = c.recv(65536)
            if not chunk:
                break
            buf += chunk
            got += len(chunk)
            if not REMOTE and got >= M_SEND:
                break
    except socket.timeout:
        pass
    time.sleep(0.3)
    info_after_recv = tcp_info(c)
    print("实际读到响应 %d 字节" % got)
    # 半关闭：发 FIN，验证 tcpi_snd_nxt 会不会把 FIN 的那个 seq 算进去
    try:
        c.shutdown(socket.SHUT_WR)
        time.sleep(0.4)
        info_after_fin = tcp_info(c)
    except OSError as e:
        info_after_fin = None
        print("shutdown 失败:", e)
    time.sleep(0.2)
    c.close()
    time.sleep(0.8)

    if dump is not None:
        dump.terminate()
        try:
            dump.wait(timeout=5)
        except subprocess.TimeoutExpired:
            dump.kill()
        time.sleep(0.5)

    pkts = parse_pcap(pcap)
    print("抓到 %d 个包" % len(pkts))
    if not pkts:
        return 2

    # 客户端 ephem 端口 = 出现过的、不是 PORT 的那个
    ports = {p[0] for p in pkts} | {p[1] for p in pkts}
    cport = [p for p in ports if p != PORT][0]

    syn = [p for p in pkts if p[0] == cport and (p[4] & 0x02) and not (p[4] & 0x10)]
    synack = [p for p in pkts if p[1] == cport and (p[4] & 0x12) == 0x12]
    if not syn or not synack:
        print("没抓到握手包，无法定位 ISN")
        return 2
    c_isn = syn[0][2]
    s_isn = synack[0][2]

    c_pkts = [p for p in pkts if p[0] == cport]
    s_pkts = [p for p in pkts if p[1] == cport]

    def seq_end(pkts_):
        """该方向"下一个要发的 seq"：最后一个数据字节的 seq+1，FIN 再 +1。

        重传不算重复，因为用的是 seq 跨度而不是 payload 求和。
        """
        end = None
        for sport, dport, seq, ack, flags, payload in pkts_:
            nxt = seq + payload
            if flags & 0x01:      # FIN 占一个 seq
                nxt += 1
            if end is None or nxt > end:
                end = nxt
        return end

    c_payload = sum(p[5] for p in c_pkts if p[5] > 0)
    s_payload = sum(p[5] for p in s_pkts if p[5] > 0)
    c_fin = any(p[4] & 0x01 for p in c_pkts)
    s_fin = any(p[4] & 0x01 for p in s_pkts)

    # 抓包里的绝对 seq 是权威值
    exp_snd_nxt = seq_end(c_pkts)
    exp_rcv_nxt = seq_end(s_pkts)

    print("\n--- tcpdump 侧 ---")
    print("client ISN                    = 0x%08x" % c_isn)
    print("server ISN                    = 0x%08x" % s_isn)
    print("client 发出 payload           = %d 字节%s" % (c_payload, "  (+FIN)" if c_fin else ""))
    print("server 发出 payload           = %d 字节%s" % (s_payload, "  (+FIN)" if s_fin else ""))
    print("client 下一个 seq (snd_nxt)   = 0x%08x" % exp_snd_nxt)
    print("server 下一个 seq (rcv_nxt)   = 0x%08x" % exp_rcv_nxt)

    # TCP_INFO 快照语义：
    #   snd_nxt = 已经发出去的（含自己发的 FIN）
    #   rcv_nxt = 已经收到的（含对端 FIN 占的那个 seq）
    # info_after_recv 取在 shutdown 之前，所以用它对比 snd 时要先减掉自己 FIN 的那 1。
    exp_snd = exp_snd_nxt if not c_fin else (exp_snd_nxt - 1) & 0xFFFFFFFF
    # 对端 FIN 可能在我们取快照之后才到达（loopback 上很常见），所以两种都接受
    exp_rcv_choices = {exp_rcv_nxt}
    if s_fin:
        exp_rcv_choices.add((exp_rcv_nxt - 1) & 0xFFFFFFFF)
    exp_rcv = exp_rcv_nxt

    print("\n--- TCP_INFO 侧（FIN 之前）---")
    print("tcpi_snd_nxt                  = 0x%08x   (tcpdump 期望 0x%08x)"
          % (info_after_recv["tcpi_snd_nxt"], exp_snd))
    print("tcpi_rcv_nxt                  = 0x%08x   (tcpdump 期望 %s，对端有 FIN 时可差 1)"
          % (info_after_recv["tcpi_rcv_nxt"],
             "/".join("0x%08x" % v for v in sorted(exp_rcv_choices))))
    if info_after_fin:
        fin_delta = (info_after_fin["tcpi_snd_nxt"] - info_after_recv["tcpi_snd_nxt"]) & 0xFFFFFFFF
        print("shutdown(SHUT_WR) 后 snd_nxt = 0x%08x  (增量 %d)"
              % (info_after_fin["tcpi_snd_nxt"], fin_delta))
        print("  rcv_nxt 仍是 0x%08x, state=%d"
              % (info_after_fin["tcpi_rcv_nxt"], info_after_fin["tcpi_state"]))
    print("tcpi_txunacked                = %d" % info_after_recv["tcpi_txunacked"])
    print("tcpi_txbytes                  = %d   (payload %d)" % (
        info_after_recv["tcpi_txbytes"], c_payload))
    print("tcpi_rxbytes                  = %d   (payload %d)" % (
        info_after_recv["tcpi_rxbytes"], s_payload))
    print("tcpi_txretransmitpackets      = %d" % info_after_recv["tcpi_txretransmitpackets"])
    print("tcpi_srtt / rttvar            = %d / %d ms" % (
        info_after_recv["tcpi_srtt"], info_after_recv["tcpi_rttvar"]))
    print("tcpi_snd_cwnd / ssthresh      = %d / %d" % (
        info_after_recv["tcpi_snd_cwnd"], info_after_recv["tcpi_snd_ssthresh"]))
    print("tcpi_flowhash                 = 0x%08x" % info_after_recv["tcpi_flowhash"])

    print("\n--- 判定 ---")
    ok = True
    if info_after_recv["tcpi_snd_nxt"] != exp_snd:
        print("✗ snd_nxt 与 tcpdump 不一致"); ok = False
    else:
        print("✓ snd_nxt == tcpdump 里我发出最后一个字节的 seq+1")
    if info_after_recv["tcpi_rcv_nxt"] not in exp_rcv_choices:
        print("✗ rcv_nxt 与 tcpdump 不一致"); ok = False
    elif info_after_recv["tcpi_rcv_nxt"] == exp_rcv_nxt:
        print("✓ rcv_nxt == tcpdump 里对端最后发出的 seq+1（含对端 FIN）")
    else:
        print("✓ rcv_nxt == 对端数据末尾的 seq+1（对端 FIN 尚未到达/未计入）")
    if info_after_fin:
        if c_fin and fin_delta != 1:
            print("✗ FIN 之后 snd_nxt 增量应为 1，实际 %d" % fin_delta); ok = False
        elif c_fin:
            print("✓ 发 FIN 后 snd_nxt +1（FIN 消耗一个 seq，与抓包一致）")
        elif fin_delta != 0:
            print("✗ 未抓到自己的 FIN，但 snd_nxt 变了 %d" % fin_delta); ok = False
    # txbytes/rxbytes 是含重传和 TCP 选项的字节计数，应 >= payload
    if info_after_recv["tcpi_txbytes"] < c_payload:
        print("✗ txbytes 小于实际 payload"); ok = False
    else:
        print("✓ txbytes >= payload（多出的是 TCP 选项/重传）")
    if info_after_recv["tcpi_rxbytes"] < s_payload:
        print("✗ rxbytes 小于实际 payload"); ok = False
    else:
        print("✓ rxbytes >= payload")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
