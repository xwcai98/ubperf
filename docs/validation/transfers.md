# 传输实验

[实测记录](../validation.md) · [指标说明](../metrics.md)


## AIV 传输

[双目标写入报告](../../examples/report.html)

NPU 0 的向量核（AIV）发起传输，每个方向执行 8 次，每次 128 MiB。表中单位为 MiB。TX、RX 取自 NPU 0 的目标端口，双目标写入时合计两个端口。

| 场景与原始记录 | 应用数据 | NPU 0 TX | NPU 0 RX | 双向合计 |
|---|---:|---:|---:|---:|
| [读取 Host DRAM](../../examples/data/aiv/host-read.json) | 1024 | 80 | 1080 | 1160 |
| [写入 Host DRAM](../../examples/data/aiv/host-write.json) | 1024 | 1120 | 40 | 1160 |
| [同时读写 Host](../../examples/data/aiv/duplex.json) | 2048 | 1200 | 1120 | 2320 |
| [读取 NPU 1 HBM](../../examples/data/aiv/peer-read.json) | 1024 | 80 | 1080 | 1160 |
| [写入 NPU 1 HBM](../../examples/data/aiv/peer-write.json) | 1024 | 1120 | 40 | 1160 |
| [写入 NPU 1、2](../../examples/data/aiv/fanout.json) | 1024 | 1120 | 40 | 1160 |

- 单向使用 64 个 AIV。双向使用两组各 32 个 AIV，每组传输 1 GiB。双目标写入时每卡接收 512 MiB。
- Host 场景中，负载绑定 CPU 288–383。Host 芯片 1 / Die 1 / P6 与 NPU 0 / UB1 / P0 的收发增量一致。卡间写入 NPU 1、2 分别使用 NPU 0 / UB1 的 P7、P6。
- 首次读取远端 HBM 时，逐字节校验失败，原因未确定。重新初始化目标缓冲区后复测通过。表中仅列出校验通过的数据。
- 业务流量包含封装和可能的背景流量。仅凭差额不能分解协议开销。双向合计反映流量，无法据此判断带宽增益。

### AIV 写入 Host 的两个端口

[写入场景](../../examples/report.html#scene-6)中，NPU 0 的 UB1 P0 向 CPU 1 的 P6 发送 1120 MiB，反向为 40 MiB。UB0 P0 同期发送约 1.49 MiB，记录到 550 个 URMA CTPH 报文，UBMEM 收发计数均为零。这部分流量来源未确认。

![AIV 写入 Host 的端口计数和流量方向](../images/host-write.png)

### AIV URMA 单口与双口对比

Server 上的 NPU 0 使用 8 个 AIV 读写 Host，每次传输 512 MiB。外部程序逐字节校验数据，ubperf 在传输前后读取 CPU 1 Die 1 的 P7、P6 和 NPU 0 的两个 P0。[原始记录](../../examples/data/urma/)包含端口读取时间和程序计时。

| 场景 | 应用吞吐（GiB/s） | NPU 0 UB0 P0（MiB） | NPU 0 UB1 P0（MiB） |
|---|---:|---:|---:|
| [单口读 Host](../../examples/report.html#scene-7) | 18.51 | 527.59 | 0 |
| [双口读 Host](../../examples/report.html#scene-8) | 19.35 | 263.89 | 263.75 |
| [单口写 Host](../../examples/report.html#scene-9) | 27.99 | 528.45 | 0 |
| [双口写 Host](../../examples/report.html#scene-10) | 26.56 | 264.77 | 263.75 |

读 Host 看 NPU RX，写 Host 看 NPU TX。UB0 P0 对应 CPU 的 P7，UB1 P0 对应 P6。双口时两条链路各承担约一半流量。每种配置只测了一次，无法据此判断双口能否稳定提高吞吐。

应用吞吐按程序提交内核到流同步完成的时间计算。端口计数包含协议开销和同期其他流量。Host 端只采集了链路计数，图中协议栏显示“未采集”。NPU 端记录到了 URMA CTPH 报文。

## NDS 异步读写

[实测记录](../../examples/data/nds.json) · [示例报告](../../examples/report.html)

Server 上的 nvme3（`0000:a5:00.0`，CPU 1）与 NPU 0 通过 Host 缓冲区交换数据。NDS-A5（`a727845`）使用深度 8，每个方向提交 128 个 16 MiB 请求，共 2 GiB。读写均通过逐字节校验。

| 操作 | 应用耗时 | 应用吞吐 | UB 端口对 | TX / RX（MiB） | 协议 |
|---|---:|---:|---|---:|---|
| 冷读 | 456.02 ms | 4.39 GiB/s | CPU 1 Die 1 P6 → NPU 0 UB1 P0（已标定） | 2161.25 / 2161.25 | UBMEM |
| 写入 | 467.19 ms | 4.28 GiB/s | NPU 0 UB0 P0 → CPU 1 Die 1 P7（已标定） | 2111.39 / 2111.64 | URMA |

读前已检查页缓存，进程的存储读取量增加了 2 GiB。写入计时到所有请求完成为止，随后才执行 `fdatasync`，因此 4.28 GiB/s 不能用作 SSD 落盘速度。

P6 与 UB1 P0 的配对已通过[独立读测试](hardware.md#server-八卡-host-端口标定)验证。

测试命令为 `nds_ascend_io_bench async 0 "$HOME" 16 8 1 7 128`，其中 `$HOME` 位于 nvme3。测试版在每轮计时前后暂停，供 ubperf 分别读取 Host、NPU 端口和 PCIe 计数。读窗口的 `rx_mwr_flux` 增加 553,779,200，写窗口的 `tx_cpl_flux` 增加 35,670。两项均为硬件事件原始增量，不能直接与文件字节数比较。

## 独立交叉验证

### Host 与 NPU

[aclrtMemcpy 记录](../../examples/data/duplex.json)

预热后每窗同步拷贝 16 × 64 MiB，先后交替执行 H2D、D2H。四轮逐字节校验通过。此实验各方向分时运行，与上表双向并发实验分开统计。

| 窗口 | 方向 | Host 1/1/7 业务字节 | NPU 0/0/0 业务字节 |
|---|---|---:|---:|
| 1 | H2D | 1,106,304,020 | 1,106,328,220 |
| 2 | D2H | 1,107,525,360 | 1,107,525,480 |
| 3 | H2D | 1,106,303,780 | 1,106,305,940 |
| 4 | D2H | 1,107,483,260 | 1,107,711,520 |

按 Host 主方向字节计算，最大相对偏差为 0.02061%。对照端口 Host 1/1/6 和 NPU 0/1/0 均无业务增量。端口差异只适用于本组配置。约 0.4 秒的快照跨度超过约 0.1 秒的负载时长，端口速率不能替代程序计时。

### 卡间写入

[AIV P2P 记录](../../examples/data/peer.json)

NPU 1 发送 32 × 128 MiB。单目标写入 NPU 2 时，P5 发送和接收均为 4480 MiB。双目标均分给 NPU 2、3 时，P5 和 P6 各为 2240 MiB。两轮均校验接收缓冲区。

### D2D 拷贝复测

2026-12-22 在 NPU 0 → 1 上复测。每轮记录 18 个 Host 端口和 152 个 NPU 端口的前后快照，各次读取均保留起止时间。初始化和目标缓冲区逐字节校验在窗口外完成，两轮均通过。

| 记录 | 负载 | 窗口（ms） | 最大快照跨度（ms） |
|---|---|---:|---:|
| [aclrtMemcpyAsync](../../examples/data/d2d-async.json) | 128 MiB × 32 | 323.1 | 1317.6 |
| [aclrtMemcpy](../../examples/data/d2d-sync.json) | 128 MiB × 16 | 573.1 | 1376.3 |

异步拷贝匹配到 1 组直连和 6 组疑似中转。同步拷贝时，CPU 1 / Die 1 的 P7 接收约 2115 MiB，P5 发送约 2110 MiB。同步调用跟踪中可见两个中间地址交替用于 2 MiB 分块读写。上述观测支持中转推断，无法确认逐跳路径或物理 DRAM 写入。两轮均启用调用跟踪，窗口时长包含跟踪开销。

### PCIe 与 SLLC

[四源记录](../../examples/data/interconnect.json)

4 个 NVMe 控制器共享 `hisi_pcie6_core2`。每盘 6 个事件触发分时复用，缩减到每盘 2 个事件后通过运行时间检查。

对 `/dev/nvme0n1` 执行 Direct I/O，每个窗口末尾等待 50 ms。空闲、读 16 MiB、读 64 MiB 的 `rx_mwr_flux` 增量依次为 0、4,326,400、17,305,600。该实验只验证了 SSD 到 Host 的读量与计数变化，未标定 Flux 单位，也未验证 SSD 到 NPU 的直接传输。
