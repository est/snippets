# TCP 重传 + MSG_ZEROCOPY 换包 POC

验证一个原语是否可行：

> 第一次发出的 TCP 段因 TTL 太低在中间被丢弃，中间人看到了这个（错误的）包；
> 服务器最终收到的是重传的（正确的）包。

## 结论

| 阶段 | OrbStack Linux | 原生 macOS |
|---|---|---|
| ① 低 TTL 丢包 → TCP 重传 | **可行**（netns 三节点端到端） | **可行**（SYN 重传已验证） |
| ② MSG_ZEROCOPY 在首传/重传之间换 payload | **可行**（服务器收到 `B`，中间先看到 `A`） | **不可行**（macOS 无 MSG_ZEROCOPY） |

两个必须先知道的前提：

1. **丢包必须是静默的（黑洞）。** 真实 TTL 过期会让路由器回 ICMP time-exceeded，
   而该 ICMP 会直接 abort `SYN_SENT`（Linux 与 macOS 均如此），根本不会有 SYN 重传。
   要看到重传，必须过滤 ICMP / 由中间人静默丢弃——这恰好就是 MITM/DPI 黑洞的场景。
2. **同一路径上的中间人会同时看到 A 和 B。** 重传走同一条路，所以中间人先看到错误的
   `A`（TTL=1），随后也会看到正确的 `B`（TTL=64）。该原语保证的是
   **“中间人看到的第一个包 ≠ 服务器最终收到的包”**，适合对付只检查首包/只按首包建流状态的
   DPI；**不能**让逐包检查的中间人完全看不到 `B`。

## 拓扑

Linux（`run_linux.sh`，全部在 OrbStack VM 的 netns 内）：

```
[client 10.0.1.2] --vc-- [router 10.0.1.1 | 10.0.2.1] --vr2-- [server 10.0.2.2]
                              ^
                              └─ tcpdump 在这里，扮演 on-path observer / MITM
```

路由器是普通 IP forwarder：转发时 TTL 减 1，TTL=1 的包被丢弃。为制造黑洞，
在路由器上丢弃本机产生的 ICMP time-exceeded（`nft`）。veth 的 checksum/GSO offload 全部关闭，
保证每次发送（含重传）都用软件对“当前页内容”重算校验和。

macOS（`run_macos_via_vm.sh`）：

```
[macOS client <mac-bridge-ip>] --bridge100(L2)-- [OrbStack VM = 静默路由器] --veth-- [netns server <test-ip>]
```

mac 本来就有一条覆盖 OrbStack 网段的 on-link 路由（默认 `192.168.138.0/23`）；
VM 用 proxy ARP 接管 `<test-ip>`，于是 mac 的包会真的经过 VM 转发一次（TTL 减 1），
且不需要在 mac 上加路由或提权。地址可用 `ADDR` / `GW` 覆盖。

## 阶段①：低 TTL → 丢包 → 重传

### Linux

`phase1_client`：`IP_TTL=1` 发起非阻塞 `connect()`，2.5s 后改为 64。

```
[client] connect() -> -1 (Operation now in progress)
[client] t=1.13s state=2 total_retrans=1      # SYN 重传
[client] t=2.16s state=2 total_retrans=2      # 再重传
[client] t=2.58s: raised IP_TTL to 64
[client] t=3.10s state=1 total_retrans=3
[client] ESTABLISHED at t=3.10s (total_retrans=3)
```

路由器入口（中间人视角）——同一 seq 被重传 3 次，前 3 次 TTL=1：

```
#0  t=0.000s ttl=1   SYN seq=3766819107
#1  t=1.053s ttl=1   SYN seq=3766819107
#2  t=2.073s ttl=1   SYN seq=3766819107
#3  t=3.097s ttl=64  SYN seq=3766819107
#4  t=3.097s ttl=63  SYN,ACK
```

路由器出口（服务器实际看到）——只有最后一次：

```
#0  t=0.000s ttl=63  SYN seq=3766819107
#1  t=0.000s ttl=64  SYN,ACK
```

### macOS

`net.inet.tcp.keepinit = 3000ms`，`connect()` 总共只等 3s，所以必须在 3s 前抬 TTL
（脚本默认 1.2s）。VM 入口抓包：

```
#0  t=0.000s ttl=1   SYN seq=3604384669
#1  t=1.006s ttl=1   SYN seq=3604384669   # 重传
#2  t=2.003s ttl=64  SYN seq=3604384669   # 1.2s 抬 TTL 后成功
#3  t=2.003s ttl=63  SYN,ACK
```

客户端日志：

```
[mac] handshake complete at t=2.08s (state=5)
```

> macOS 的 `TCP_CONNECTION_INFO.tcpi_txretransmitpackets` 只统计数据包重传，不统计 SYN 重传，
> 所以 SYN 重传以抓包为准。

### 为什么必须过滤 ICMP

不过滤时，路由器按正常规则回 ICMP time-exceeded：

- Linux：`SYN_SENT` 被 abort，`state -> CLOSE`，`SO_ERROR=EHOSTUNREACH`；
- macOS：`SO_ERROR=65 (No route to host)`，约 0.1s 即失败。

所以“TTL 太低 → 超时 → 重传”只在 **ICMP 被过滤 / 中间人静默丢包** 时成立。
对已建立连接的数据段，ICMP time-exceeded 是软错误，TCP 一般忽略并重传；
本 POC 为行为一致，路由器统一过滤 ICMP。

## 阶段②：MSG_ZEROCOPY 在首传/重传之间换 payload

`phase2_client` 的时序：

1. 正常建连；
2. `IP_TTL=1`，`send(buf='A'*4096, MSG_ZEROCOPY)`——内核 pin 住用户页，首传 `A` 在路由器被丢；
3. `usleep(300ms)`——让首传真正上线，并让第一次 RTO 在 TTL 仍为 1 时重传一次 `A`（也被丢）；
4. `memset(buf, 'B', 4096)` 改写**被 pin 住的同一批页**，`IP_TTL=64`；
5. 下一次 RTO 从同一批页重新 DMA/重算校验和 → 重传内容变成 `B`，到达服务器。

客户端日志（`errqueue origin=5` 即 `SO_EE_ORIGIN_ZEROCOPY`，证明确实走了 zerocopy）：

```
[client] connected t=0.000s
[client] t=0.001s send(MSG_ZEROCOPY, 4096) -> 4096 (ok)
[client] t=0.307s rewrote pinned buffer to 'B' and raised TTL to 64
[client] errqueue origin=5 type=0 code=1 info=0
[client] final state=8 total_retrans=5 unacked=0
[client] done t=0.619s zerocopy_completion=yes
```

服务器（ground truth）：

```
[server] received 4096 bytes: A=0 B=4096 other=0
```

路由器入口（中间人视角）——先看到 4 次 `A`（TTL=1），再看到 `B`（TTL=64）：

```
#3  t=0.001s ttl=1   seq=1555045166 len=1448 payload='A'
#4  t=0.001s ttl=1   seq=1555046614 len=1448 payload='A'
#5  t=0.001s ttl=1   seq=1555048062 len=1200 payload='A'
#6  t=0.006s ttl=1   seq=1555048062 len=1200 payload='A'   # 末段重复
#7  t=0.214s ttl=1   seq=1555045166 len=1448 payload='A'   # 第一次 RTO，仍 TTL=1
#8  t=0.617s ttl=64  seq=1555045166 len=1448 payload='B'   # 改页 + 抬 TTL 后的重传
#10 t=0.618s ttl=64  seq=1555046614 len=1448 payload='B'
#11 t=0.618s ttl=64  seq=1555048062 len=1200 payload='B'
```

路由器出口（服务器实际看到）——只有 `B`：

```
#3  t=0.617s ttl=63  seq=1555045166 len=1448 payload='B'
#5  t=0.618s ttl=63  seq=1555046614 len=1448 payload='B'
#6  t=0.618s ttl=63  seq=1555048062 len=1200 payload='B'
```

**核心证据：中间人先看到 `A`，服务器只收到 `B`。**

## 可行性评估

### 成立

- `IP_TTL` 是 socket 选项，TCP 每次发送/重传时重建 IP 头并读取当前值，
  因此在首传与 RTO 之间切换 TTL 有效。
- `MSG_ZEROCOPY` 让内核 pin 住用户页、发送时直接引用；重传会重新读同一批页，
  所以改页能改变“重传内容”。
- 校验和：`CHECKSUM_PARTIAL`/offload 下，校验和在发送时对当前页内容计算；
  本 POC 关掉 veth offload，使每次发送都用软件重算，结果确定。
- 4096B 被分成 3 段（1448/1448/1200），三段都引用同一批被改写的页，全部变成 `B`。

### 不成立 / 需额外处理

1. **ICMP 会 abort SYN_SENT**（见上），必须有黑洞/ICMP 过滤。
2. **改被 pin 的页严格来说是 UB。** 内核文档要求 zerocopy buffer 在收到 completion 前不要改。
   本 POC 在 Linux 7.x + veth 上实测可行，换驱动/NIC 可能不成立。
3. **时序依赖。** 这里靠 `usleep(300ms)` 保证首传已 DMA 完、且第一次 RTO 已发生。
   真实网卡上首传 DMA 可能更晚，更稳的做法是用 `SO_TIMESTAMPING` 的 TX 时间戳确认首传已上线，
   再改页 + 抬 TTL。
4. **中间人会看到 A 和 B。** 单路径无法只让中间人看到 A。该原语的价值是
   “中间人**首先**看到的内容 ≠ 服务器最终收到的内容”，对只检查首包/按首包建状态的 DPI 有效；
   对逐包检查者无效。要让重传完全绕开中间人，需换路径（不同源端口/路由/隧道），不在本 POC 范围。
5. **macOS 没有 MSG_ZEROCOPY。** 阶段②在 macOS 上要么用 raw socket 自己拼 TCP
   （需处理内核 RST 竞争），要么用 TUN + 用户态 TCP 栈，都不是“MSG_ZEROCOPY 之类的用户层改包”。
   因此阶段②目前仅 Linux 成立。
6. **GSO/分段。** 本 POC 关掉 GSO，按 MSS 分段，行为最清楚。开 GSO 时重传会重新分段，
   理论上也读当前页内容，但依赖驱动实现，建议显式关闭或验证。

### 一句话

阶段①很稳，两个平台都能复现；阶段②在 Linux + veth 上端到端成立，但它是
“利用 zerocopy 页被 pin 住”的 UB 技巧，真实硬件需按上面的时序/校验和/分段逐项验证。
若目标是对付只检查首包的 DPI，思路可行；若目标是让逐包 MITM 完全看不到真实内容，单路径做不到。

## 复现

前置：macOS + OrbStack（`ubuntu` machine 在跑），VM 内 `tcpdump`/`nft`/`gcc` 可用，sudo 免密。

```bash
./run_all.sh                                     # 两个平台一起跑

orb -m ubuntu sudo bash run_linux.sh             # Linux 三节点（需 root）
./run_macos_via_vm.sh                            # 原生 macOS 经 VM 静默路由器
./run_macos.sh 1.1.1.1 80 2.5                    # 直接打外网，用于复现 ICMP abort 限制
```

每次运行的 pcap/日志在 `.tmp/`（已 gitignore），可单独重放：

```bash
python3 analyze_pcap.py .tmp/p2_vr1.pcap --data   # 中间人视角
python3 analyze_pcap.py .tmp/p2_vr2.pcap --data   # 服务器侧
python3 analyze_pcap.py .tmp/p1_vr1.pcap --syn    # 阶段① SYN
```

### 可调参数

| 变量 | 默认 | 说明 |
|---|---|---|
| `PORT` | `9000` | 服务端口 |
| `LEN` | `4096` | 阶段② payload 长度 |
| `WAIT_MS` | `300` | 首传到改页的等待 |
| `ADDR` | `192.168.138.50` | macOS 测试中 netns server 地址 |
| `GW` | `192.168.138.1` | VM 侧网关地址 |
| `HOST` | `$ADDR` | mac 客户端连接的目标 |
| `RAISE_AT` | `1.2` | macOS 抬 TTL 的时间（须 < 3s） |
| `VM_IFACE` | `eth0` | VM 面向 mac 的接口 |

> `run_linux.sh` 会创建/删除 netns `tc_c/tc_r/tc_s`；`topo_macos.sh` 会临时修改 VM 的
> `ip_forward`/`proxy_arp`/`rp_filter` 并添加一张 `tcp_rto` nft 表，退出时清理。

## 文件

| 文件 | 作用 |
|---|---|
| `topo.sh` | Linux 三节点 netns 拓扑，路由器静默丢弃 TTL=1 |
| `tcp_server.c` | 单连接 TCP server，统计收到的字节中 A/B 各多少 |
| `phase1_client.c` | 阶段①：低 TTL 建连、观察重传、到点抬 TTL |
| `phase2_client.c` | 阶段②：`MSG_ZEROCOPY` 发 A，改 pin 页为 B，抬 TTL，等 completion |
| `analyze_pcap.py` | 无依赖 pcap 解析，打印 ttl/flags/seq/payload |
| `run_linux.sh` | 在 VM 内跑完阶段①②并抓包分析 |
| `macos_phase1.c` | 原生 macOS 阶段①，用 `TCP_CONNECTION_INFO` 观察 |
| `run_macos.sh` | 原生 macOS 直接打目标（无 root） |
| `topo_macos.sh` | VM 侧：netns server + proxy ARP + 静默路由器 |
| `run_macos_via_vm.sh` | 原生 macOS → VM 路由器 → netns server 的端到端脚本 |
| `run_all.sh` | 依次跑 macOS 和 Linux 两套 |
