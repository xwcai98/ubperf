# A5 实测记录

[README](../README.md) · [指标说明](metrics.md) · [端口标定](topology.md)

## Pod 与 Server 对照

2026-12-22 在 Pod 的单个计算节点上复测。表中的数量只覆盖本节点，端口数按当前驱动可枚举的范围统计。

| 项目 | Server（A5-08） | Pod 计算节点 |
|---|---|---|
| 驱动 | 25.6.rc3.1 | 25.1.rc5 |
| Host / NPU UB 端口 | 18 / 152 | 18 / 136 |
| 每卡端口 | UB0 P0–8，UB1 P0–9 | UB0 P0–8，UB1 P0–7 |
| NPU 间 UB 可达关系 | 28 对 | 28 对 |
| NVMe SSD | 4 个控制器，Gen5 ×4 | 4 个控制器，Gen4 ×4 |
| PCIe 上游端口 | 支持 Gen5 ×4，协商 Gen5 ×4 | 支持 Gen5 ×4，协商 Gen4 ×4 |
| 拓扑中的 NIC | 未报告 NIC 列 | 4 个 NIC，8 个接口，32 组 NIC 与 NPU 的 UB 可达关系 |

Pod 上用 DCMI 采集全部 154 个 UB 端口、4 个 PCIe 和 16 个 SLLC 监测点，单窗口导出 174 行数据。回放生成的 CSV 和 HTML 分别与现场导出逐字节一致。按 UB 单元并发读取全部 136 个 NPU 端口，5 个连续窗口共导出 680 行数据。

主动探测使用 CANN 9.3.0.P257，以下两组传输均通过目标缓冲区逐字节校验。测试期间其他卡有并行任务。

- **NPU 2 → NPU 3**。AIV 写入 512 MiB 和 1 GiB 时，NPU 2 / UB0 / P7 和 NPU 3 / UB0 / P0 分别记录了 560 MiB 和 1,120 MiB，端口配对通过标定。
- **Host → NPU 2**。写入 512 MiB 时，CPU 0 / Die 1 的 P5、P6 分别发送 260.67、267.05 MiB，NPU 2 / UB1 的 P4、P7 接收量与之吻合。写入 1 GiB 时，两组流量都接近翻倍。两组端口均通过[双端口标定](topology.md#host-双端口分流)。

### Pod 端口标定进度

本次实测确认了 18 对卡间端口和 12 对 Host 端口。`--linked` 采集 60 个端口，CSV 和 HTML 回放与现场导出逐字节一致。

| 范围 | 实测结果 |
|---|---|
| NPU 2–7 | 15 对卡间连接全部通过，6 张卡各确认两条 Host 路径 |
| NPU 0、1 | 0 ↔ 1、0 ↔ 2、1 ↔ 2 通过。其余 10 对因设备占用跳过。两张卡的 Host 样本有背景流量，未通过校验 |
| NIC0、NIC2 | 由 UB Controller 0 管理，NUMA 1，CPU 0 |
| NIC1、NIC3 | 由 UB Controller 1 管理，NUMA 3，CPU 1 |

NPU 4–7 的 Host 分流接近均分，另用 128 MiB × 19 和 × 37 两档复测。两档得到的端口配对一致。NPU 7 的首轮小样本无法区分两条路径，未用于标定。

`hinicadm5 info` 报告 4 块 CAL_2X400G_POD。8 个 RDMA 接口均为 DOWN，无法通过定向传输核实 NIC 端口。驱动对 6 组网卡间关系均返回 NA。

### 跨 CPU 读取

在 NUMA 1 和 3 之间双向测试。将 512 MiB 缓冲区绑定到源节点，分别由本地和远端核心重复读取 2 次和 4 次，并校验 CRC。两节点的系统距离为 20，本地为 10。

跨节点读取时，源侧 PA 的 `pa_rx_data_link0` 和 `pa_rx_data_link1` 合计约 1,932 万至 2,044 万次（1 GiB）、3,563 万至 3,743 万次（2 GiB）。本地对照低于 10 万次。事件单位未经字节标定。另测 18 个 Host UB 端口，任一端口单向增量均不足 22 MiB，无法确定 CPU 间的 UB 端口配对。

## Server 测试环境

2026-12-22 在 Server 上复测，识别出 170 个 UB 端口和 28 对 NPU 可达关系。全量采集还覆盖 20 个 PMU 监测点，现场导出与回放生成的 CSV 逐字节一致。

复测时 8 张卡都在运行 vLLM，未发起新的传输。用本次发现的拓扑和同机 36 份历史探测记录重新标定，28 对 NPU 间端口和 8 对 Host 与 NPU 端口均与原记录一致。

| 项目 | 配置 |
|---|---|
| 平台 | openEuler AArch64，8 × Ascend 950DT |
| 软件 | Host 驱动 25.6.rc3.1，CANN 9.2.0，Python 3.11.6 |
| 早期采集范围 | 18 个 Host UB 端口、144 个 NPU UB 端口、4 个 NVMe 控制器、16 个 SLLC 监测点 |

## 主要结果

- [端口配对](#端口配对)覆盖 28 对卡间连接和 8 对 Host 与 NPU 的连接。每对都用 512 MiB 和 1 GiB 两档传输校验过。
- [卡间拷贝复测](#d2d-拷贝复测)中，异步拷贝在七组端口上分流。同步拷贝时，CPU 1 的两个端口分别接收和发送约 2.1 GiB。两次实验都通过了目标缓冲区校验。
- [采集开销](#采集开销)随读取方式和采集范围变化。全量读取时，命令行后端和 DCMI 的快照跨度中位数分别为 9.45 秒和 1.02 秒。仅采两个已标定端口时，DCMI 的中位数为 49.3 毫秒。

以下结果来自上表中的机器。换用其他驱动、固件或负载时，端口分布和采集耗时都可能变化。

## AIV 传输

[双目标写入报告](../examples/report.html)

NPU 0 的向量核（AIV）发起传输，每个方向执行 8 次，每次 128 MiB。表中单位为 MiB。TX、RX 取自 NPU 0 的目标端口，双目标写入时合计两个端口。

| 场景与原始记录 | 应用数据 | NPU 0 TX | NPU 0 RX | 双向合计 |
|---|---:|---:|---:|---:|
| [读取 Host DRAM](../examples/data/aiv/host-read.json) | 1024 | 80 | 1080 | 1160 |
| [写入 Host DRAM](../examples/data/aiv/host-write.json) | 1024 | 1120 | 40 | 1160 |
| [同时读写 Host](../examples/data/aiv/duplex.json) | 2048 | 1200 | 1120 | 2320 |
| [读取 NPU 1 HBM](../examples/data/aiv/peer-read.json) | 1024 | 80 | 1080 | 1160 |
| [写入 NPU 1 HBM](../examples/data/aiv/peer-write.json) | 1024 | 1120 | 40 | 1160 |
| [写入 NPU 1、2](../examples/data/aiv/fanout.json) | 1024 | 1120 | 40 | 1160 |

- 单向使用 64 个 AIV。双向使用两组各 32 个 AIV，每组传输 1 GiB。双目标写入时每卡接收 512 MiB。
- Host 场景中，负载绑定 CPU 288–383。Host 芯片 1 / Die 1 / P6 与 NPU 0 / UB1 / P0 的收发增量一致。卡间写入 NPU 1、2 分别使用 NPU 0 / UB1 的 P7、P6。
- 首次读取远端 HBM 时，逐字节校验失败，原因未确定。重新初始化目标缓冲区后复测通过。表中仅列出校验通过的数据。
- 业务流量包含封装和可能的背景流量。仅凭差额不能分解协议开销。双向合计反映流量，无法据此判断带宽增益。

### AIV 写入 Host 的两个端口

[写入场景](../examples/report.html#scene-6)中，NPU 0 的 UB1 P0 向 CPU 1 的 P6 发送 1120 MiB，反向为 40 MiB。UB0 P0 同期发送约 1.49 MiB，记录到 550 个 URMA CTPH 报文，UBMEM 收发计数均为零。这部分流量来源未确认。

![AIV 写入 Host 的端口计数和流量方向](images/host-write.png)

### AIV URMA 单口与双口对比

Server 上的 NPU 0 使用 8 个 AIV 读写 Host，每次传输 512 MiB。外部程序逐字节校验数据，ubperf 在传输前后读取 CPU 1 Die 1 的 P7、P6 和 NPU 0 的两个 P0。[原始记录](../examples/data/urma/)包含端口读取时间和程序计时。

| 场景 | 应用吞吐（GiB/s） | NPU 0 UB0 P0（MiB） | NPU 0 UB1 P0（MiB） |
|---|---:|---:|---:|
| [单口读 Host](../examples/report.html#scene-7) | 18.51 | 527.59 | 0 |
| [双口读 Host](../examples/report.html#scene-8) | 19.35 | 263.89 | 263.75 |
| [单口写 Host](../examples/report.html#scene-9) | 27.99 | 528.45 | 0 |
| [双口写 Host](../examples/report.html#scene-10) | 26.56 | 264.77 | 263.75 |

读 Host 看 NPU RX，写 Host 看 NPU TX。UB0 P0 对应 CPU 的 P7，UB1 P0 对应 P6。双口时两条链路各承担约一半流量。每种配置只测了一次，无法据此判断双口能否稳定提高吞吐。

应用吞吐按程序提交内核到流同步完成的时间计算。端口计数包含协议开销和同期其他流量。Host 端只采集了链路计数，图中协议栏显示“未采集”。NPU 端记录到了 URMA CTPH 报文。

## NDS 异步读写

[实测记录](../examples/data/nds.json) · [示例报告](../examples/report.html)

Server 上的 nvme3（`0000:a5:00.0`，CPU 1）与 NPU 0 通过 Host 缓冲区交换数据。NDS-A5（`a727845`）使用深度 8，每个方向提交 128 个 16 MiB 请求，共 2 GiB。读写均通过逐字节校验。

| 操作 | 应用耗时 | 应用吞吐 | UB 端口对 | TX / RX（MiB） | 协议 |
|---|---:|---:|---|---:|---|
| 冷读 | 456.02 ms | 4.39 GiB/s | CPU 1 Die 1 P6 → NPU 0 UB1 P0（已标定） | 2161.25 / 2161.25 | UBMEM |
| 写入 | 467.19 ms | 4.28 GiB/s | NPU 0 UB0 P0 → CPU 1 Die 1 P7（已标定） | 2111.39 / 2111.64 | URMA |

读前已检查页缓存，进程的存储读取量增加了 2 GiB。写入计时到所有请求完成为止，随后才执行 `fdatasync`，因此 4.28 GiB/s 不能用作 SSD 落盘速度。

P6 与 UB1 P0 的配对已通过[独立读测试](#server-八卡-host-端口标定)验证。

测试命令为 `nds_ascend_io_bench async 0 "$HOME" 16 8 1 7 128`，其中 `$HOME` 位于 nvme3。测试版在每轮计时前后暂停，供 ubperf 分别读取 Host、NPU 端口和 PCIe 计数。读窗口的 `rx_mwr_flux` 增加 553,779,200，写窗口的 `tx_cpl_flux` 增加 35,670。两项均为硬件事件原始增量，不能直接与文件字节数比较。

## 端口发现

2026-12-22 使用 `hccn_tool -g -link` 发现每卡 UB0 P0–P8、UB1 P0–P9。8 个 UB1 P9 均为 DOWN，`-stat` 可读取计数器。新清单含 18 个 Host 端口和 152 个 NPU 端口。历史样本保留原采集范围。

## 端口配对

[标定库](../examples/data/topology.json) · [探测样本](../examples/data/probe.json)

2026-12-21 首测时 NPU 3 有其他作业。2026-12-22 补测 NPU 3 的 7 对卡间端口和 1 对 Host 端口。现已覆盖 `npu-smi` 显示的 28 对卡间连接及 8 对 Host–NPU 连接。每对均通过 512 MiB 和 1 GiB 两档校验。

批量实验使用外部 AIV 程序和同步 Host 传输。早期记录在原机补入机器标识后校验。随库探测程序另测 NPU 0 → 1 和 Host → NPU 0。一次 Host 负载的反向偏差为 2.13%，报告标为“两端计数偏差”。

样本中 NPU 0 / UB1 / P3 对应 NPU 5 / UB1 / P4。两档正向业务量为 560、1120 MiB，反向为 20、40 MiB。端口编号可以不同。

`ubctl` 的 `route_result` 返回分类命中和丢弃统计，`port_table` 样本返回虚通道和有效位。所查路由表索引 0 未提供有效对端。该设备不支持 `hccn_tool -g -ub_connect`。现有证据不足以还原逐跳路径。

### Server 八卡 Host 端口标定

每张卡的 AIV 内核读取映射的 Host 缓冲区。NPU 0–3 的进程绑定 CPU 核 288–383，NPU 4–7 绑定 96–191。每轮传输结束后用 `aclrtMemcpy` 回读校验，校验流量不计入采样窗口。

八张卡的结果一致。512 MiB 和 1 GiB 两档负载下，Host TX 与 NPU RX 分别为 540 MiB 和 1080 MiB，两端偏差均为零。每张卡分别收到 1,048,576 和 2,097,152 个 UBMEM 报文，URMA 接收计数均为零。

下表列出 Host 侧端口，点击卡号可下载两轮读测试记录。最后一列来自此前的同步拷贝标定。

| 读测试记录 | Host | AIV 读 → UB1 P0 | 同步拷贝 → UB0 P0 |
|---|---|---|---|
| [NPU 0](../examples/data/host-read/npu0.json) | CPU 1 / Die 1 | P6 | P7 |
| [NPU 1](../examples/data/host-read/npu1.json) | CPU 1 / Die 1 | P4 | P5 |
| [NPU 2](../examples/data/host-read/npu2.json) | CPU 1 / Die 1 | P2 | P3 |
| [NPU 3](../examples/data/host-read/npu3.json) | CPU 1 / Die 1 | P0 | P1 |
| [NPU 4](../examples/data/host-read/npu4.json) | CPU 0 / Die 1 | P6 | P7 |
| [NPU 5](../examples/data/host-read/npu5.json) | CPU 0 / Die 1 | P4 | P5 |
| [NPU 6](../examples/data/host-read/npu6.json) | CPU 0 / Die 1 | P2 | P3 |
| [NPU 7](../examples/data/host-read/npu7.json) | CPU 0 / Die 1 | P0 | P1 |

Host 与 NPU 共标定 16 对端口，覆盖 8 张卡。加上 28 对卡间端口，示例标定库共有 44 对端口。CPU 0 和 CPU 1 的 Die 1 P8 均未配对。

## 独立交叉验证

### Host 与 NPU

[aclrtMemcpy 记录](../examples/data/duplex.json)

预热后每窗同步拷贝 16 × 64 MiB，先后交替执行 H2D、D2H。四轮逐字节校验通过。此实验各方向分时运行，与上表双向并发实验分开统计。

| 窗口 | 方向 | Host 1/1/7 业务字节 | NPU 0/0/0 业务字节 |
|---|---|---:|---:|
| 1 | H2D | 1,106,304,020 | 1,106,328,220 |
| 2 | D2H | 1,107,525,360 | 1,107,525,480 |
| 3 | H2D | 1,106,303,780 | 1,106,305,940 |
| 4 | D2H | 1,107,483,260 | 1,107,711,520 |

按 Host 主方向字节计算，最大相对偏差为 0.02061%。对照端口 Host 1/1/6 和 NPU 0/1/0 均无业务增量。端口差异只适用于本组配置。约 0.4 秒的快照跨度超过约 0.1 秒的负载时长，端口速率不能替代程序计时。

### 卡间写入

[AIV P2P 记录](../examples/data/peer.json)

NPU 1 发送 32 × 128 MiB。单目标写入 NPU 2 时，P5 发送和接收均为 4480 MiB。双目标均分给 NPU 2、3 时，P5 和 P6 各为 2240 MiB。两轮均校验接收缓冲区。

### D2D 拷贝复测

2026-12-22 在 NPU 0 → 1 上复测。每轮记录 18 个 Host 端口和 152 个 NPU 端口的前后快照，各次读取均保留起止时间。初始化和目标缓冲区逐字节校验在窗口外完成，两轮均通过。

| 记录 | 负载 | 窗口（ms） | 最大快照跨度（ms） |
|---|---|---:|---:|
| [aclrtMemcpyAsync](../examples/data/d2d-async.json) | 128 MiB × 32 | 323.1 | 1317.6 |
| [aclrtMemcpy](../examples/data/d2d-sync.json) | 128 MiB × 16 | 573.1 | 1376.3 |

异步拷贝匹配到 1 组直连和 6 组疑似中转。同步拷贝时，CPU 1 / Die 1 的 P7 接收约 2115 MiB，P5 发送约 2110 MiB。同步调用跟踪中可见两个中间地址交替用于 2 MiB 分块读写。上述观测支持中转推断，无法确认逐跳路径或物理 DRAM 写入。两轮均启用调用跟踪，窗口时长包含跟踪开销。

### PCIe 与 SLLC

[四源记录](../examples/data/interconnect.json)

4 个 NVMe 控制器共享 `hisi_pcie6_core2`。每盘 6 个事件触发分时复用，缩减到每盘 2 个事件后通过运行时间检查。

对 `/dev/nvme0n1` 执行 Direct I/O，每个窗口末尾等待 50 ms。空闲、读 16 MiB、读 64 MiB 的 `rx_mwr_flux` 增量依次为 0、4,326,400、17,305,600。该实验只验证了 SSD 到 Host 的读量与计数变化，未标定 Flux 单位，也未验证 SSD 到 NPU 的直接传输。

## 采集开销

快照跨度从最早一次读取开始到最后一次读取结束，排除初始化和窗口等待。各组样本数不同，结果仅供本机参考。

| 设置 | 快照数 | 中位数 | 范围 |
|---|---:|---:|---:|
| 命令行后端，全量 | 2 | 9448.8 ms | 9424.5–9473.2 ms |
| DCMI，8 线程，全量 | 13 | 1024.5 ms | 980.1–1213.6 ms |
| DCMI，仅 NPU 0、5 标定端口 | 11 | 49.3 ms | 46.8–69.4 ms |

在 6 个端口上交替读取 DCMI、`hccn_tool`、DCMI，11 项计数均满足前后界限。24 线程时曾出现 DCMI 错误 `-8005`，Host 并发查询也曾返回退出码 5。限制并发后，12 个全量窗口和 10 个双端口窗口均未触发重试。

## 端口对调度与并发读取

A5-08，驱动 25.6.rc3.1。检查目标机 `dcmi_interface_api.h` 和 `libdcmi.so` 的导出符号。`dcmiv2_get_ub_port_link_status` 返回链路状态数组。`dcmiv2_get_port_pkt_stats_info` 接受一个 `udie_id` 和一个 `port_id`。未找到一次读取多个 UB 端口报文计数的接口。

对照版本为 `a3867c1`。各组运行 `record --interval 0.05 --count 5`，加载相同标定库。5 个连续窗口共用 6 份快照。下表单位为 ms，取中位数。每份快照按端口读取中点计算两端时差，包含无流量端口对。报告中的边界时差按窗口取起止两次时差的较大值。

| 范围 | 调度方式 | 端口数 | 快照跨度 | 卡间时差 | Host 与 NPU 时差 |
|---|---|---:|---:|---:|---:|
| NPU | 原调度，8 线程 | 152 | 1075.44 | 36.25 | — |
| NPU | 配对，8 线程 | 152 | 1119.44 | 2.47 | — |
| NPU | 配对，按单元并发，16 线程 | 152 | 817.97 | 3.72 | — |
| NPU | 仅已标定，8 线程 | 56 | 444.98 | 2.27 | — |
| Host + NPU | 原调度，8 线程 | 170 | 1074.01 | 31.15 | 45.25 |
| Host + NPU | 配对，8 线程 | 170 | 1102.44 | 2.24 | 21.99 |
| Host + NPU | 配对，按单元并发，16 线程 | 170 | 786.19 | 4.12 | 33.39 |
| Host + NPU | 仅已标定，8 线程 | 72 | 530.95 | 2.47 | 22.49 |

152 端口配对组有一次 `-8005` 重试，重试成功。其余各组未触发重试。另一次按单元并发试验中，12 线程出现一次 3746 ms 的快照。16 线程连续 16 份快照的中位数为 807 ms。耗时受驱动负载影响。

使用 AIV 从 NPU 0 向 NPU 5 写入 512 MiB 和 1 GiB。按卡串行和按单元并发均采集 152 个端口。两档传输的发送和接收计数分别为 560 MiB、1120 MiB，两端一致。接收缓冲区逐字节校验通过。

## 1.0.0 实机回归

2026-12-22，A5-08。以下耗时取自单次运行，用于检查工具行为。

| 测试 | 结果 |
|---|---|
| `doctor` | Host 和 NPU 试读通过。4 个 PCIe 目标、16 个 SLLC 测点均可读取 |
| NPU 0 端口发现 | 首次扫描 7.47 s，缓存命中 0.11 s，19 条记录一致 |
| `ubperf stat --all` | 使用同机标定库和 DCMI，采集 170 个 UB 端口、20 个 PMU 目标。实时导出与离线回放的 CSV 逐字节一致 |
| 采样质量 | 2 s 窗口的最大快照跨度为 1.184 s。工具提示不宜用此次速率判断短时带宽 |
| `record` / `top` | 双端口记录三个窗口并回放。单端口连续显示两窗。另一次记录收到 SIGINT 后返回 130，JSON 保留 11 个完整窗口 |
| AIV 写入 | 重新编译探测程序和 DCMI 适配器。NPU 0 → 5 通过两档校验。1 GiB 一档的正向计数偏差为 0%，边界时差为 59.070 ms |

## 回归测试

```bash
python3 -m unittest discover -s tests -v
CHROMIUM_PATH=/path/to/chromium node tests/dashboard.cjs
```

浏览器测试需要 Node.js 18+、`playwright-core` 和 Chromium。测试从 `examples/data/` 读取数据，在临时目录生成报告。八卡矩阵布局测试使用扩展的模拟数据。

核对采集与回放的一致性时，只选两端 UB。旧样本为 162 行，新清单为 170 行。

```bash
mkdir -p samples reports
sudo -v
ubperf stat --source host,npu --duration 1 -o samples/run.json --csv reports/live.csv
ubperf report samples/run.json --csv reports/replay.csv
cmp reports/live.csv reports/replay.csv
```
