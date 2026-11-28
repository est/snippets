# macOS 能从 TCP_INFO 读到 seq 吗？

短答：**能，而且和 tcpdump 抓到的完全一致。**

本目录是想验证一件事：在 macOS 上，能不能从一条已建立的 TCP 连接里，
直接问内核"我现在发到第几个字节了、期望收到第几个字节了"，而不用抓包。

结论是可以，字段叫 `tcpi_snd_nxt` / `tcpi_rcv_nxt`。不过这条路有点绕，
因为 macOS 把它藏在**私有 API** 里，而且和 Linux 的用法完全不一样。

---

## 背景：TCP 头里的 seq 和 ack

先回忆一下 TCP 头（20 字节定长部分，后面可跟选项）：

```
 0                   1                   2                   3
 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|          Source Port          |       Destination Port        |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                        Sequence Number                        |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                    Acknowledgment Number                      |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|  Data |           |U|A|P|R|S|F|                               |
| Offset|  Reserved |R|C|S|H|Y|I|            Window             |
|       |           |G|K|T|N|N|N|                               |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
```

两个 32 位字段，是整个可靠传输的地基：

* **Sequence Number（seq）**：这个包里**第一个字节**在整个字节流里的编号。
  所以 payload 有 N 字节的话，它覆盖 `seq` 到 `seq + N - 1`。
* **Acknowledgment Number（ack）**：**我下一个期望收到的字节编号**。
  意思是"`ack` 之前的字节我全收到了，请从这里接着发"。
  ack 只在 ACK 标志置位时有意义。

数据是怎么来回的：

```
   客户端                        服务端
     |  seq=1000, len=100  ------->
     |                             收到 1000..1099
     |  <------- ack=1100  (期望下一个)
     |  <------- seq=5000, len=200
     |  收到 5000..5199
     |  ack=5200  ---------------->   (我期望你的下一个字节)
```

几个容易忘的点：

* 初始序号 ISN 是随机挑的，不是 0。所以 `connect()` 之后立刻看到的 seq
  是 `ISN+1`（SYN 本身占掉 `ISN`）。
* **SYN 和 FIN 各占一个 seq**，纯 ACK 不占。
* 双方各维护一对 `snd_nxt` / `rcv_nxt`：
  * `snd_nxt`：我下一个要发的字节号 → 填进我发出的包的 **seq**
  * `rcv_nxt`：我下一个期望收到的字节号 → 填进我发出的包的 **ack**
* 所以线上的 ack 号，就是**对端的 `rcv_nxt`**，也等于**我的 `snd_una`**
  （最老的、还没被确认的字节）。
* 乱序到达时数据先进重组队列，`rcv_nxt` **卡着不动**等补洞；
  这就是为什么能看到一串重复的 dup ACK —— 它们是丢包的信号。

平时我们只能靠抓包看这两个数。那么能不能不抓包，直接问内核？

---

## TCP_INFO 是什么

`TCP_INFO` 是一个 socket 选项，用 `getsockopt()` 读出来，返回一个结构体，
里面塞满了这条连接的**内部状态快照**：状态机跑到哪、RTT、拥塞窗口、
收发了多少字节、重传了几次、MSS、收发窗口……基本上是
`ss -i` / `netstat` 能看到的那一堆东西的来源。

```c
getsockopt(fd, IPPROTO_TCP, TCP_INFO, &info, &len);
```

它的最大价值是**不需要 root、不需要抓包**，业务代码自己就能读到
"我这条连接现在 RTT 多少、有没有丢包"。

Linux 上它是公开 API，`struct tcp_info` 定义在 `linux/tcp.h` 里，
但**偏偏没有 seq**（只给了 `tcpi_total_retrans` 这类统计量）。

macOS 反过来了：它**有** seq，但藏起来了。详见下节。

---

## macOS 上怎么用

| | Linux | macOS |
|---|---|---|
| 选项号 | 公开的 `TCP_INFO` | 私有的 **`0x200`** |
| 头文件 | `netinet/tcp.h` | `netinet/tcp_private.h`（要 `#define PRIVATE`） |
| 调用方式 | 不传长度，内核给你定长 | **必须自己传长度**，内核只拷贝 `min(len, sizeof)` |
| 结构体大小 | 随版本长（104+ 字节） | 424 字节（本机 macOS 26.7 / xnu-12377） |
| 结构体对齐 | 自然对齐 | `#pragma pack(4)` —— 别靠自然对齐猜偏移 |
| 公开的替代 | 无 | `TCP_CONNECTION_INFO`(0x106)，112 字节，**没有 seq** |

两个坑值得单独说：

1. **长度必须自己给。** 传小了不会报错，内核安静地把结构截断。
   要 `424`，就老老实实传 `424`。
2. **偏移不能手算。** 因为 `#pragma pack(4)`，我一开始按"pack(1)"排的表全错位。
   最后是从 XNU 头文件用 `offsetof()` 编出来实测的
   （`tools/layout.c` 专门干这个）。

需要的那两个字段：

| 字段 | offset | 含义 |
|---|---|---|
| `tcpi_snd_nxt` | 52 | 下一个要发出的 seq |
| `tcpi_rcv_nxt` | 56 | 期望收到的下一个 seq |

---

## 实测：和 tcpdump 对账

loopback 和真实网卡都跑过（`verify_seq.py` 自动比对）：

```
--- tcpdump 侧 ---
client ISN                    = 0x498e53c7
client 发出 payload           = 52 字节  (+FIN)
server 下一个 seq (rcv_nxt)   = 0x233dacd6

--- TCP_INFO 侧（FIN 之前）---
tcpi_snd_nxt                  = 0x498e53fc   (tcpdump 期望 0x498e53fc)
tcpi_rcv_nxt                  = 0x233dacd6   (tcpdump 期望 0x233dacd6)

shutdown(SHUT_WR) 后 snd_nxt = 0x498e53fd  (增量 1)
```

* `snd_nxt` = 自己发出的最后一个字节的 seq + 1
* `rcv_nxt` = 对端发出的最后一个字节的 seq + 1
* 发 FIN 会让 `snd_nxt` **+1**（FIN 也占一个 seq），实测对得上
* 服务端和客户端的 `snd_nxt` / `rcv_nxt` 互为镜像
* `tcpi_txbytes` / `tcpi_rxbytes` 是**纯 payload** 字节数（不含重传）
* `tcpi_snd_nxt - tcpi_txunacked` ≈ `snd_una`，在真实连接里有
  in-flight 数据时验证过，正好等于 connect 后的初始 `snd_nxt`
* `tcpi_flowhash` 两端**不同**（各自视角算的 hash），不能拿来跨主机配连接

其他发现：

* 未连接的 TCP socket 上调用**不报错**，会返回 `state=2`（SYN_SENT）的
  未初始化结构，只有前 4 字节有效 —— 别信。UDP socket 上才是 `EINVAL`。
* IPv6 上同样能用。
* `snd_nxt` / `rcv_nxt` 是裸 32 位，**没有做回绕补偿**，超长连接要注意。

---

## 文件

* `tcpinfo_macos.py` — 纯 stdlib 解析器，偏移表是从 XNU 头文件实测 dump 的
* `verify_seq.py` — 建连接 + 抓包 + 与 tcpdump 的 seq 自动对账
* `tools/layout.c` — 生成上面那份偏移表用。它还会打印每个字段的
  `offsetof()`/`sizeof()`，可以拿来核对 `tcpinfo_macos.py` 里的表：

  ```sh
  cd tools && cc -o /tmp/layout layout.c && /tmp/layout
  ```

* `tools/xnu_tcp_private.h` — 从 apple-oss-distributions/xnu 取来的头文件

## 用法

看单条连接的字段：

```sh
python3 tcpinfo_macos.py 127.0.0.1 19001
```

和 tcpdump 对账。抓包要 root，所以开两个终端：

```sh
# 终端 A
sudo /usr/sbin/tcpdump -i lo0 -n -s 0 -U -w /tmp/tcpinfo.pcap 'tcp port 19001'

# 终端 B
python3 verify_seq.py
```

想看真实网卡（有真实 RTT）就换个目标：

```sh
# 终端 A
sudo /usr/sbin/tcpdump -i en0 -n -s 0 -U -w /tmp/tcpinfo.pcap 'tcp port 80'

# 终端 B（192.0.2.1 换成任意可达主机）
VERIFY_HOST=192.0.2.1 VERIFY_PORT=80 VERIFY_IFACE=en0 \
VERIFY_PCAP=/tmp/tcpinfo.pcap SKIP_TCPDUMP=1 python3 verify_seq.py
```
