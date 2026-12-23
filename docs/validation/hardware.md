# 机型与端口标定

[实测记录](../validation.md) · [指标说明](../metrics.md)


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
- **Host → NPU 2**。写入 512 MiB 时，CPU 0 / Die 1 的 P5、P6 分别发送 260.67、267.05 MiB，NPU 2 / UB1 的 P4、P7 接收量与之吻合。写入 1 GiB 时，两组流量都接近翻倍。两组端口均通过[双端口标定](../topology.md#host-双端口分流)。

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

## 端口发现

2026-12-22 使用 `hccn_tool -g -link` 发现每卡 UB0 P0–P8、UB1 P0–P9。8 个 UB1 P9 均为 DOWN，`-stat` 可读取计数器。新清单含 18 个 Host 端口和 152 个 NPU 端口。历史样本保留原采集范围。

## 端口配对

[标定库](../../examples/data/topology.json) · [探测样本](../../examples/data/probe.json)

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
| [NPU 0](../../examples/data/host-read/npu0.json) | CPU 1 / Die 1 | P6 | P7 |
| [NPU 1](../../examples/data/host-read/npu1.json) | CPU 1 / Die 1 | P4 | P5 |
| [NPU 2](../../examples/data/host-read/npu2.json) | CPU 1 / Die 1 | P2 | P3 |
| [NPU 3](../../examples/data/host-read/npu3.json) | CPU 1 / Die 1 | P0 | P1 |
| [NPU 4](../../examples/data/host-read/npu4.json) | CPU 0 / Die 1 | P6 | P7 |
| [NPU 5](../../examples/data/host-read/npu5.json) | CPU 0 / Die 1 | P4 | P5 |
| [NPU 6](../../examples/data/host-read/npu6.json) | CPU 0 / Die 1 | P2 | P3 |
| [NPU 7](../../examples/data/host-read/npu7.json) | CPU 0 / Die 1 | P0 | P1 |

Host 与 NPU 共标定 16 对端口，覆盖 8 张卡。加上 28 对卡间端口，示例标定库共有 44 对端口。CPU 0 和 CPU 1 的 Die 1 P8 均未配对。
