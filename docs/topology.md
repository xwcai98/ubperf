# UB 端口标定

[README](../README.md) · [命令参考](reference.md)

标定库保存本机经过传输验证的 UB 端口对。拓扑图按 Host 端口连接给 NPU 分组，无法确定唯一 CPU 的卡单独显示。连线不表示 NUMA 归属或中间转发路径。

首次测试一种搬运方式时，采集两端全部 UB 端口。A5-08 上，NPU 0 通过 `aclrtMemcpy` 访问 Host 时使用 P7，AIV 使用 P6。用 `--pair` 限定到 P7 会漏掉 AIV 流量。

## 哪些步骤会产生流量？

```mermaid
flowchart LR
    A[发现设备] --> B[本机端口清单]
    B --> C[运行两档探测负载]
    C --> D[校验数据和两端计数]
    D --> E[保存已标定端口对]
```

只有第 2 步会主动传输测试数据。已有本机标定库时可直接跳到[第 4 步](#4-跟踪已标定端口)。只想查看设备清单时，完成第 1 步即可。

## 1. 发现设备

在 A5 主机的仓库根目录运行。此步骤只读取设备信息。

```bash
python3 build.py
mkdir -p samples reports
sudo -v
./dist/ubperf topo discover -o samples/topology.json
./dist/ubperf topo show samples/topology.json
```

`samples/topology.json` 保存机器标识摘要、UB 端口清单、`npu-smi` 报告的设备级 UB 连接和 sysfs 中的 NVMe 上游路径。新建清单没有已标定端口对。

NPU 枚举从 U0 P0 开始。遇到无效端口（退出码 13 且提示端口无效）时跳过该位置。遇到参数越界（退出码 8 且提示越界）时结束该单元，若 P0 越界则结束该卡。其他查询错误会终止发现。此逻辑假定 UB 单元编号连续。清单中的 UP / DOWN 是发现时的状态。

报告包含 UB 测点，且清单中有已标定连接或 NIC 时，可以打开「物理拓扑」。点击 NPU 展开卡间连接。

### 网卡拓扑

如果驱动能列出网卡，报告会显示网卡图标和可达矩阵。矩阵每行代表一块网卡，每列代表一张 NPU。

```bash
./dist/ubperf topology samples/topology.json --html reports/topology.html
```

![Pod 物理拓扑，选中 NIC2 后高亮通过 UB 可达的 8 张 NPU](images/pod.png)

点击网卡图标或矩阵行，查看接口和可达的 NPU。点击 NPU 图标或矩阵列头，查看对应的网卡和端口明细。上图以 Pod 为例，NIC2 有两个接口 `hrn5_4` 和 `hrn5_5`，可通过 UB 访问 8 张 NPU。

蓝色点划线和矩阵中的 UB 表示设备可达。紫色虚线表示根据端口计数匹配的候选连接。仅凭可达关系无法判断实际流量和转发端口。当前工具不采集网卡收发计数。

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

./dist/ubperf topo probe --inventory samples/topology.json --npu 0,5 --program ./ubperf-probe \
  --dcmi ./ubperf_dcmi.so --dir samples/probe-01
```

- `--kind both` 为默认值。Host 侧用同步 `aclrtMemcpy`，卡间用 AIV 写。可改为 `host` 或 `peer`。
- `--npu all` 逐对测试。每组开始前检查设备空闲状态，不提供独占锁。忙卡或状态未知的卡会跳过，命令最终返回非零。已完成样本保留。
- 每次运行使用新目录。仅执行可信探测程序。省略 `--dcmi` 时可跳过 `sh native/build.sh`。

每轮使用 128 MiB 缓冲区。两轮分别传输 4 次和 8 次。负载准备完成后读取初始快照，设备同步后读取结束快照，最后逐字节校验。两轮通过后写入带 `verified` 标记的 JSON。

## 3. 生成标定库

```bash
./dist/ubperf topo calibrate --inventory samples/topology.json samples/probe-01/*.json -o samples/calibrated.json
./dist/ubperf topo show samples/calibrated.json
./dist/ubperf topo show samples/calibrated.json --html reports/topology.html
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

`--missing` 跳过已有配对的设备组合。以下命令会在空闲卡上运行主动探测。使用新目录，确认探测完成后再合并。更换硬件或改线后需要重新发现和标定，不要复用旧库。

```bash
./dist/ubperf topo probe --inventory samples/calibrated.json --npu all --missing \
  --program ./ubperf-probe --dcmi ./ubperf_dcmi.so --dir samples/probe-02
```

若没有待测设备，命令显示 `0 probe(s) remaining`，无需合并。

```bash
./dist/ubperf topo calibrate --inventory samples/calibrated.json samples/probe-02/*.json -o samples/updated.json
```

## 4. 跟踪已标定端口

将 `./benchmark` 换成实际负载。没有编译 DCMI 适配器时去掉 `--dcmi ./ubperf_dcmi.so`。

```bash
./dist/ubperf trace --topology samples/calibrated.json --pair npu:0,npu:5 \
  --dcmi ./ubperf_dcmi.so -o samples/trace.json --html reports/trace.html -- ./benchmark
./dist/ubperf report samples/trace.json --html reports/replay.html
```

记录内嵌标定库，支持异机回放。旧记录缺少机器标识时，手动指定 `--topology` 前需确认来源。示例文件已脱敏，仅供离线回放。换卡、改线、切换驱动或路由后应重新标定。

| 报告标记 | 含义 |
|---|---|
| 已标定 | 两端均已采集，本方向有流量且两端偏差 ≤ 2% |
| 两端计数偏差 | 已标定端口的两端偏差 > 2%。检查快照跨度和背景负载 |
| 候选 | 未标定端口相互唯一匹配。该方向 TX ≥ 1 MiB，偏差 ≤ 2%，反向容差取 4 KiB 与反向较大值的 2% 中较大者 |

双端均为零时不画箭头。已标定端口缺少对端读数时不参与候选匹配。候选可能来自背景流量，不能证明物理直连。
