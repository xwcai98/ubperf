# 设备拓扑与标定

[README](../README.md) · [命令参考](reference.md)

标定库保存本机经过传输验证的 UB 端口对。拓扑图按 Host 端口连接给 NPU 分组，无法确定唯一 CPU 的卡单独显示。连线不表示 NUMA 归属或中间转发路径。

首次测试一种搬运方式时，采集两端全部 UB 端口。双路 Server 上，NPU 0 通过 `aclrtMemcpy` 访问 Host 时使用 P7，AIV 使用 P6。用 `--pair` 限定到 P7 会漏掉 AIV 流量。

## 跨 CPU 读取标定

双路鲲鹏服务器可单独标定跨 CPU 读取。先用 `ubperf topo discover` 建立本机清单。以下命令在同一账号下运行，需要 Linux AArch64、libnuma、系统级 perf 权限和各 NUMA 节点的 HHA 计数器。

```bash
ubperf doctor --source hha sllc
ubperf topo probe --kind hccs --dir samples/cpu-read
ubperf stat --hha --sllc --duration 5 --html cpu.html
```

标定只占用 CPU 和内存。每颗 CPU 选一个核心，轮流读取各 NUMA 节点上的 512 MiB 缓冲区，每次读 1 GiB 或 2 GiB，各测三轮。程序检查内存页归属和 CRC，扣除前后的背景计数，取目标节点的 HHA `rx_outer` 中位数。两档跨 CPU 计数比须在 1.5 至 2.5 之间，1 GiB 至少产生一万次事件，同 CPU 对照的绝对值不能超过对应跨 CPU 计数的 20%。

通过后，`samples/cpu-read/topology.json` 和本机标定库中的 `hccs` 保存测点映射和结果。每组的 `read-*.json` 保留各轮事件增量。复测请换一个新目录，已有标定时可用 `--missing` 跳过。NUMA 布局改变后重新发现并标定。

打开「物理拓扑」，CPU 框内显示所属 NUMA 节点。点击 HCCS，分别查看本窗口的原始计数和标定时的对照结果。HCCS 按双路鲲鹏平台规格标注，测试验证的是跨 CPU 访问。物理端口和链路带宽无法从这些计数直接得出。

## UB 标定的哪些步骤会产生流量？

```mermaid
flowchart LR
    A[发现设备] --> B[本机端口清单]
    B --> C[运行两档探测负载]
    C --> D[校验数据和两端计数]
    D --> E[保存已标定端口对]
```

只有第 2 步会主动传输测试数据。已有本机标定库时可直接跳到[第 4 步](#4-跟踪已标定端口)。只想查看设备清单时，完成第 1 步即可。

## 本机拓扑缓存

直接运行 `ubperf record --npu 0 -- ./benchmark` 即可采集。没有标定库时，报告仍会显示端口计数。只采一张卡不会覆盖整机清单。

同一用户在同一台机器上切换目录后，可用 `ubperf topo show` 查看缓存文件路径和标定进度。默认目录是 `~/.cache/ubperf/<机器标识摘要>/`，设置了 `XDG_CACHE_HOME` 时改用 `$XDG_CACHE_HOME/ubperf/<机器标识摘要>/`。

- `topo discover` 保存整机清单 `topology.json`。UB 端口或 NPU 间的 UB 连接变化时，工具会提示重新标定并移除旧标定缓存。
- `topo probe` 每测完一组就更新 `calibrated.json`。`topo calibrate` 导入本机样本时也会合并已验证的端口对。
- `stat`、`top` 和 `record` 自动读取本机标定库。用 `--topology 文件` 可指定其他清单。离线回放使用记录内嵌的拓扑或手动指定的文件。

改线后如果端口编号和设备连接列表都没变，工具无法识别。请先用 `ubperf topo show` 确认路径，移走缓存里的 `calibrated.json` 和工作目录中的旧标定库，再重新发现和标定。

## 1. 发现设备

在 A5 主机上按[快速开始](../README.md#快速开始)配置 `ubperf`，然后在仓库根目录运行。此步骤只读取设备信息。

```bash
mkdir -p samples reports
sudo -v
ubperf topo discover -o samples/topology.json
ubperf topo show samples/topology.json
```

`samples/topology.json` 保存机器标识摘要、UB 端口清单、`npu-smi` 报告的设备级 UB 连接和 sysfs 中的 NVMe 上游路径。新建清单没有已标定端口对。

NPU 枚举从 U0 P0 开始。遇到无效端口（退出码 13 且提示端口无效）时跳过该位置。遇到参数越界（退出码 8 且提示越界）时结束该单元，若 P0 越界则结束该卡。其他查询错误会终止发现。此逻辑假定 UB 单元编号连续。清单中的 UP / DOWN 是发现时的状态。

报告包含 UB 测点，且清单中有已标定连接或 NIC 时，可以打开「物理拓扑」。点击 NPU 展开卡间连接。

拓扑图分别显示设备对覆盖率和已标定端口对数。Host 与一张 NPU 之间可以有多对端口，设备覆盖率只计一次。双端口分流需要两条路径都通过标定。展开「待测」可查看缺少的连接和上次失败原因。网卡只统计驱动报告的 UB 可达关系。

已有标定库时，再次运行 `ubperf topo discover` 会更新端口状态、网卡、NUMA 和 NVMe 信息。若还需要导出带标定结果的文件，可以指定上次探测的清单。

```bash
ubperf topo discover --refresh-from samples/probe-01/status/topology.json -o samples/refreshed.json
```

工具会核对机器标识、UB 端口列表和 NPU 间的 UB 连接。更换硬件或改线后，即使端口编号没变，也要重新发现和标定。

### NVMe SSD

CPU 上方的每个 SSD 图标代表一个 NVMe 控制器。一个控制器下的多个命名空间共用一个图标。点击图标可查看型号、PCIe 地址、上游路径、协商速率和通道宽度。报告包含对应 PCI 地址的 PCIe 性能事件时，详情也会列出原始计数。

灰色连线表示 SSD 所在 NUMA 节点对应的 CPU，无法确认时显示「CPU 未知」。旧清单可用上面的 `--refresh-from` 补齐信息。连线只表示设备归属，无法据此判断 SSD 数据是否写入 Host DRAM。

点击 SSD 后，在详情中依次查看 SSD 的最高规格、当前协商结果和上游端口的最高规格。速率和通道宽度分开比较。

| SSD | 当前链路 | 上游口 | 判断 |
|---|---|---|---|
| Gen4 ×4 | Gen4 ×4 | Gen5 ×4 | SSD 限制 |
| Gen5 ×4 | Gen4 ×4 | Gen4 ×4 | 上游端口限制 |
| Gen5 ×4 | Gen4 ×4 | Gen5 ×4 | 链路降速 |
| Gen5 ×4 | Gen5 ×2 | Gen5 ×4 | 链路降宽 |
| Gen5 ×4 | Gen5 ×4 | Gen5 ×4 | 正常 |

“限制”只表示哪端决定了协商上限。即使链路降速，也无法仅凭读数确定是线缆、背板还是配置问题。两端读数冲突或缺失时，先刷新清单再检查。

对常规 PCIe 交换机拓扑，工具从 SSD 沿 PCI 地址路径向上逐段比较，跳过交换机内部总线。点击 SSD 可查看共用同一上行链路的控制器，以及已发现的不同下行链路的合计带宽。Gen1–5 显示扣除线路编码开销后的单向理论带宽，实际 I/O 吞吐还受报文开销和负载影响。链路速率参见 [PCI-SIG 规格说明](https://pcisig.com/what-bit-rates-does-pcie-50-specification-support-and-how-does-it-compare-prior-pcie-generations)。

### 网卡拓扑

如果驱动能列出网卡，报告会显示网卡图标和可达矩阵。矩阵每行代表一块网卡，每列代表一张 NPU。

```bash
ubperf topology samples/topology.json --html reports/topology.html
```

![Pod 物理拓扑，选中 NIC2 后高亮通过 UB 可达的 8 张 NPU](images/pod.png)

点击网卡图标或矩阵行，查看接口和可达的 NPU。点击 NPU 图标或矩阵列头，查看对应的网卡和端口明细。上图以 Pod 为例，NIC2 有两个接口 `hrn5_4` 和 `hrn5_5`，可通过 UB 访问 8 张 NPU。

青蓝色点划线和矩阵中的 UB 表示设备可达。绿色箭头表示主流量方向，虚线表示根据端口计数匹配的候选连接。仅凭可达关系无法判断实际流量和转发端口。当前工具不采集网卡收发计数。

清单中，`nics` 记录网卡接口和 UB 可达关系，`ub_pairs` 记录 NPU 之间的可达关系，`links` 记录已标定的端口对。

网卡图标下方的状态取自发现时的 RDMA 端口。外部端口为 DOWN 时，设备之间仍可能通过机内 UB 可达。展开「CPU 与网卡归属」可查看 sysfs 报告的 NUMA 节点、所属 CPU 和距离。网卡间关系为 NA 时显示「未知」。

如果驱动能列出网卡，但旧清单里没有网卡信息，请在原机器上重新执行第 1 步。回放时用 `--topology` 指定新清单。

## 2. 运行探测负载

以下步骤面向 Ascend 950DT 八卡环境。设置 `CANN_ROOT` 指向含 `set_env.sh` 的 CANN 安装目录。编译需要 C 编译器、C++ 编译器、Bisheng 和驱动头文件。

```bash
source "$CANN_ROOT/set_env.sh"
export LD_LIBRARY_PATH="$CANN_ROOT/aarch64-linux/lib64:/usr/local/Ascend/driver/lib64/driver:/usr/local/Ascend/driver/lib64/common:${LD_LIBRARY_PATH:-}"
sh native/build.sh
sh probes/build.sh "$CANN_ROOT/aarch64-linux"

ubperf topo probe --inventory samples/topology.json --npu 0,5 --program ./ubperf-probe \
  --dcmi ./ubperf_dcmi.so --dir samples/probe-01
```

- `--kind both` 为默认值。Host 侧用同步 `aclrtMemcpy`，卡间用 AIV 写。可改为 `host` 或 `peer`。
- `--npu all` 逐对测试。启动前间隔一秒检查两次，两次都空闲才会启动。采样前后核对探测进程的 PID，采样期间轮询进程表。发现其他进程或无法确认占用时，丢弃该组结果。轮询可能漏掉短任务，建议在独占机器上标定。
- 每次运行使用新目录。仅执行可信探测程序。省略 `--dcmi` 时可跳过 `sh native/build.sh`。

升级后请重新编译 `ubperf-probe`。探测程序每轮以 `ready <字节数>` 上报传输量。默认用 128 MiB 缓冲区，分别传输 4 次和 8 次。负载准备完成后读取初始快照，设备同步后读取结束快照，最后逐字节校验。旧版程序只发送 `ready`，工具会拒绝这次探测。已有的采样文件仍可回放。

## 3. 生成标定库

每组结束后，工具将标定结果和失败原因写入 `status/topology.json`。单组失败不影响后续探测。只要有一组跳过或失败，命令最终返回非零。顶层的 `probe-*.json` 只保存通过校验和标定的样本。

```bash
ubperf topo show --html reports/topology.html
```

已有单独的探测样本时，也可以手动合并。这种方式只导入成功样本，不带入失败记录。

```bash
ubperf topo calibrate --inventory samples/topology.json samples/probe-01/probe-*.json -o samples/rebuilt.json
```

导入要求机器标识一致、至少两档有效载荷、校验通过且端口配对无冲突。每个窗口须满足以下条件。

| 检查项 | 条件 |
|---|---|
| 传输量 | 发送端 TX 和接收端 RX 各为有效载荷的 1–1.5 倍 |
| 两端偏差 | `abs(TX - RX) / max(TX, RX) ≤ 2%` |
| 唯一性 | 每轮恰好一对端口满足条件，且各轮配对一致 |
| 比例稳定性 | 取 `(TX + RX) / (2 × 有效载荷)`，各轮最大值不超过最小值的 1.03 倍 |

### Host 双端口分流

上表适用于单路径。Host 写入未匹配到单路径时，工具还会检查双端口分流。发送端和接收端各须恰好有两个端口承担至少 25% 的有效载荷，发送端须来自同一 CPU，两端总量各为有效载荷的 1–1.5 倍。

每轮按流量从小到大配对，单对偏差不得超过 0.1%。为避免把均分流量误配，两条路径之间的流量差在两端都须大于 4 × max(4 KiB, 最大配对误差字节数)。两档配对结果须一致，每对还须通过上表的比例稳定性检查。两对均通过后才写入标定库。以上阈值是实测筛选条件。

### 补测

`--missing` 只测试尚未标定、双端口分流缺一条记录或上次失败的设备组合。补测成功后，工具会清除对应的失败记录。

```bash
ubperf topo probe --npu all --missing \
  --program ./ubperf-probe --dcmi ./ubperf_dcmi.so --dir samples/probe-02
```

本轮有待测设备时，用 `samples/probe-02/status/topology.json` 查看累计进度或继续补测。若显示 `0 probe(s) remaining`，工具不会创建新目录，继续使用原标定库即可。

## 4. 跟踪已标定端口

将 `./benchmark` 换成实际负载。没有编译 DCMI 适配器时去掉 `--dcmi ./ubperf_dcmi.so`。

```bash
ubperf trace --pair npu:0,npu:5 \
  --dcmi ./ubperf_dcmi.so -o samples/trace.json --html reports/trace.html -- ./benchmark
ubperf report samples/trace.json --html reports/replay.html
```

记录内嵌标定库，支持异机回放。旧记录缺少机器标识时，手动指定 `--topology` 前需确认来源。示例文件已脱敏，仅供离线回放。换卡、改线、切换驱动或路由后应重新标定。

| 报告标记 | 含义 |
|---|---|
| 已标定 | 两端均已采集，本方向有流量且两端偏差 ≤ 2% |
| 两端计数偏差 | 已标定端口的两端偏差 > 2%。检查快照跨度和背景负载 |
| 候选 | 未标定端口相互唯一匹配。该方向 TX ≥ 1 MiB，偏差 ≤ 2%，反向容差取 4 KiB 与反向较大值的 2% 中较大者 |

双端均为零时不画箭头。已标定端口缺少对端读数时不参与候选匹配。候选可能来自背景流量，不能证明物理直连。
