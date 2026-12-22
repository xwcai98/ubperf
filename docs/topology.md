# UB 端口标定

[README](../README.md) · [命令与指标](reference.md) · [标定样本](../examples/probe.json)

标定库记录特定机器上经负载验证的端口对。设备可达性、端口配对和逐跳路由是三种不同信息。ubperf 提供前两项。

**首次测量新搬运机制时，不要用 `--pair` 限定端口。** A5-08 上，NPU 0 的 `aclrtMemcpy` 和 AIV 访问 Host 分别命中 Host P7 和 P6。只读 P7 会漏掉 AIV 主流量。

## 1. 发现设备

在 A5 主机的仓库根目录运行。此步骤只读取设备信息。

```bash
python3 build.py
sudo -v
./dist/ubperf topo discover -o topology.json
./dist/ubperf topo show topology.json
```

`topology.json` 保存机器标识摘要、UB 端口清单、`npu-smi` 报告的设备级 UB 连接和 sysfs 中的 NVMe 上游路径。新建清单没有已标定端口对。

NPU 枚举从 U0 P0 开始。遇到无效端口（退出码 13 且提示端口无效）时跳过该位置。遇到参数越界（退出码 8 且提示越界）时结束该单元，若 P0 越界则结束该卡。其他查询错误会终止发现。此逻辑假定 UB 单元编号连续。清单中的 UP / DOWN 是发现时的状态。

拓扑图按已标定的 Host 端口分组。没有唯一 CPU 对端的卡单独显示。点击 NPU 查看卡间连接。含 UB 测点且加载了已标定连接的报告可切换为纯物理拓扑。缺少标定时，报告隐藏物理拓扑页。分组不表示 NUMA 归属或实际转发跳数。

## 2. 运行探测负载

以下步骤面向 Ascend 950DT 八卡环境。设置 `CANN_ROOT` 指向含 `set_env.sh` 的 CANN 安装目录。编译需要 C 编译器、C++ 编译器、Bisheng 和驱动头文件。

```bash
source "$CANN_ROOT/set_env.sh"
export LD_LIBRARY_PATH="$CANN_ROOT/aarch64-linux/lib64:/usr/local/Ascend/driver/lib64/driver:/usr/local/Ascend/driver/lib64/common:${LD_LIBRARY_PATH:-}"
sh native/build.sh
sh probes/build.sh "$CANN_ROOT/aarch64-linux"

./dist/ubperf topo probe --npu 0,5 --program ./ubperf-probe \
  --dcmi ./ubperf_dcmi.so --dir samples
```

- `--kind both` 为默认值。Host 侧用同步 `aclrtMemcpy`，卡间用 AIV 写。可改为 `host` 或 `peer`。
- `--npu all` 逐对测试。每组开始前检查设备空闲状态，不提供独占锁。忙卡或状态未知的卡会跳过，命令最终返回非零。已完成样本保留。
- 每次运行使用新目录。仅执行可信探测程序。省略 `--dcmi` 时可跳过 `sh native/build.sh`。

每轮使用 128 MiB 缓冲区。两轮分别传输 4 次和 8 次。负载准备完成后读取初始快照，设备同步后读取结束快照，最后逐字节校验。两轮通过后写入带 `verified` 标记的 JSON。

## 3. 生成标定库

```bash
./dist/ubperf topo calibrate --inventory topology.json samples/*.json -o calibrated.json
./dist/ubperf topo show calibrated.json
./dist/ubperf topo show calibrated.json --html topology.html
```

导入要求机器标识一致、至少两档有效载荷、校验通过且端口配对无冲突。每个窗口须满足以下条件。

| 检查项 | 条件 |
|---|---|
| 传输量 | 发送端 TX 和接收端 RX 各为有效载荷的 1–1.5 倍 |
| 两端偏差 | `abs(TX - RX) / max(TX, RX) ≤ 2%` |
| 唯一性 | 每轮恰好一对端口满足条件，且各轮配对一致 |
| 比例稳定性 | 取 `(TX + RX) / (2 × 有效载荷)`，各轮最大值不超过最小值的 1.03 倍 |

阈值适用于单路径负载。多路径分流或背景流量可能导致标定失败。补测时用已有标定库作为输入。

```bash
./dist/ubperf topo calibrate --inventory calibrated.json more/*.json -o updated.json
```

## 4. 跟踪已标定端口

```bash
./dist/ubperf trace --topology calibrated.json --pair npu:0,npu:5 \
  --dcmi ./ubperf_dcmi.so -o trace.json --html trace.html -- ./benchmark
./dist/ubperf report trace.json --html replay.html
```

记录内嵌标定库，支持异机回放。旧记录缺少机器标识时，手动指定 `--topology` 前需确认来源。示例文件已脱敏，仅供离线回放。换卡、改线、切换驱动或路由后应重新标定。

| 报告标记 | 含义 |
|---|---|
| 已标定 | 两端均已采集，本方向有流量且两端偏差 ≤ 2% |
| 两端计数偏差 | 已标定端口的两端偏差 > 2%。检查快照跨度和背景负载 |
| 候选 | 未标定端口相互唯一匹配。该方向 TX ≥ 1 MiB，偏差 ≤ 2%，反向容差取 4 KiB 与反向较大值的 2% 中较大者 |

双端均为零时不画箭头。已标定端口缺少对端读数时不参与候选匹配。候选可能来自背景流量，不能证明物理直连。
