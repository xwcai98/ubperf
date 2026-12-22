# A5-08 实测记录

[README](README.md) · [测量口径](docs/reference.md) · [端口标定](docs/topology.md)

| 项目 | 配置 |
|---|---|
| 平台 | openEuler AArch64，8 × Ascend 950DT |
| 软件 | Host 驱动 25.6.rc3.1，CANN 9.2.0，Python 3.11.6 |
| 早期采集范围 | 18 个 Host UB 端口、144 个 NPU UB 端口、4 个 NVMe 控制器、16 个 SLLC 监测点 |

## AIV 传输

[双目标写入报告](examples/report.html)

NPU 0 的向量核（AIV）发起传输，每个方向执行 8 次，每次 128 MiB。表中单位为 MiB。TX、RX 取自 NPU 0 的目标端口，双目标写入时合计两个端口。

| 场景与原始记录 | 应用数据 | NPU 0 TX | NPU 0 RX | 双向合计 |
|---|---:|---:|---:|---:|
| [读取 Host DRAM](tests/fixtures/aiv/host-read.json) | 1024 | 80 | 1080 | 1160 |
| [写入 Host DRAM](tests/fixtures/aiv/host-write.json) | 1024 | 1120 | 40 | 1160 |
| [同时读写 Host](tests/fixtures/aiv/duplex.json) | 2048 | 1200 | 1120 | 2320 |
| [读取 NPU 1 HBM](tests/fixtures/aiv/peer-read.json) | 1024 | 80 | 1080 | 1160 |
| [写入 NPU 1 HBM](tests/fixtures/aiv/peer-write.json) | 1024 | 1120 | 40 | 1160 |
| [写入 NPU 1、2](tests/fixtures/aiv/fanout.json) | 1024 | 1120 | 40 | 1160 |

- 单向使用 64 个 AIV。双向使用两组各 32 个 AIV，每组传输 1 GiB。双目标写入时每卡接收 512 MiB。
- Host 场景中，负载绑定 CPU 288–383。Host 芯片 1 / Die 1 / P6 与 NPU 0 / UB1 / P0 的收发增量一致。卡间写入 NPU 1、2 分别使用 NPU 0 / UB1 的 P7、P6。
- 首次读取远端 HBM 时，逐字节校验失败，原因未确定。重新初始化目标缓冲区后复测通过。表中仅列出校验通过的数据。
- 业务流量包含封装和可能的背景流量。仅凭差额不能分解协议开销。双向合计反映流量，无法据此判断带宽增益。

## 端口发现

2026-12-22 使用 `hccn_tool -g -link` 发现每卡 UB0 P0–P8、UB1 P0–P9。8 个 UB1 P9 均为 DOWN，`-stat` 可读取计数器。新清单含 18 个 Host 端口和 152 个 NPU 端口。历史样本保留原采集范围。

## 端口配对

[标定库](tests/fixtures/topology.json) · [探测样本](tests/fixtures/probe.json)

2026-12-21 首测时 NPU 3 有其他作业。2026-12-22 补测 NPU 3 的 7 对卡间端口和 1 对 Host 端口。现已覆盖 `npu-smi` 显示的 28 对卡间连接及 8 对 Host–NPU 连接。每对均通过 512 MiB 和 1 GiB 两档校验。

批量实验使用外部 AIV 程序和同步 Host 传输。早期记录在原机补入机器标识后校验。随库探测程序另测 NPU 0 → 1 和 Host → NPU 0。一次 Host 负载的反向偏差为 2.13%，报告标为“两端计数偏差”。

样本中 NPU 0 / UB1 / P3 对应 NPU 5 / UB1 / P4。两档正向业务量为 560、1120 MiB，反向为 20、40 MiB。端口编号可以不同。

`ubctl` 的 `route_result` 返回分类命中和丢弃统计，`port_table` 样本返回虚通道和有效位。所查路由表索引 0 未提供有效对端。该设备不支持 `hccn_tool -g -ub_connect`。现有证据不足以还原逐跳路径。

## 独立交叉验证

### Host 与 NPU

[aclrtMemcpy 记录](tests/fixtures/duplex.json)

预热后每窗同步拷贝 16 × 64 MiB，先后交替执行 H2D、D2H。四轮逐字节校验通过。此实验各方向分时运行，与上表双向并发实验分开统计。

| 窗口 | 方向 | Host 1/1/7 业务字节 | NPU 0/0/0 业务字节 |
|---|---|---:|---:|
| 1 | H2D | 1,106,304,020 | 1,106,328,220 |
| 2 | D2H | 1,107,525,360 | 1,107,525,480 |
| 3 | H2D | 1,106,303,780 | 1,106,305,940 |
| 4 | D2H | 1,107,483,260 | 1,107,711,520 |

按 Host 主方向字节计算，最大相对偏差为 0.02061%。对照端口 Host 1/1/6 和 NPU 0/1/0 均无业务增量。端口差异只适用于本组配置。约 0.4 秒的快照跨度超过约 0.1 秒的负载时长，端口速率不能替代程序计时。

### 卡间写入

[AIV P2P 记录](tests/fixtures/peer.json)

NPU 1 发送 32 × 128 MiB。单目标写入 NPU 2 时，P5 发送和接收均为 4480 MiB。双目标均分给 NPU 2、3 时，P5 和 P6 各为 2240 MiB。两轮均校验接收缓冲区。

### PCIe 与 SLLC

[四源记录](tests/fixtures/interconnect.json)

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
| `stat --all` | 使用同机标定库和 DCMI，采集 170 个 UB 端口、20 个 PMU 目标。实时导出与离线回放的 CSV 逐字节一致 |
| 采样质量 | 2 s 窗口的最大快照跨度为 1.184 s。工具提示不宜用此次速率判断短时带宽 |
| `record` / `top` | 双端口记录三个窗口并回放。单端口连续显示两窗。另一次记录收到 SIGINT 后返回 130，JSON 保留 11 个完整窗口 |
| AIV 写入 | 重新编译探测程序和 DCMI 适配器。NPU 0 → 5 通过两档校验。1 GiB 一档的正向计数偏差为 0%，边界时差为 59.070 ms |

## 回归测试

```bash
python3 -m unittest discover -s tests -v
CHROMIUM_PATH=/path/to/chromium node tests/dashboard.cjs
```

浏览器测试需要 Node.js 18+、`playwright-core` 和 Chromium。测试从 `tests/fixtures/` 读取数据，在临时目录生成报告。八卡矩阵布局测试使用扩展的模拟数据。

核对采集与回放的一致性时，只选两端 UB。旧样本为 162 行，新清单为 170 行。

```bash
sudo -v
./dist/ubperf stat --source host,npu --duration 1 -o run.json --csv live.csv
./dist/ubperf report run.json --csv replay.csv
cmp live.csv replay.csv
```
