# 命令与指标

[README](../README.md) · [端口标定](topology.md) · [实测记录](../VALIDATION.md)

本文使用仓库根目录下的 `./dist/ubperf`。执行 `python3 build.py` 生成该文件。也可用 `python3 -m ubperf` 直接运行，或执行 `python3 -m pip install .` 安装。

## 命令

| 命令 | 行为 |
|---|---|
| `doctor` | 按源检查实际读取权限。可用 `--source host npu` 限定范围，任一失败返回 2 |
| `topology [文件]` | 指定文件时离线显示。省略文件时现场发现设备。可加 `--html topology.html` |
| `list` | 枚举所选端口和性能监测单元（PMU） |
| `stat` / `trace` | 测量一个窗口。指定 `--duration 秒数` 或 `-- 程序 参数`，默认等待 1 秒 |
| `top` | 连续刷新终端。不导出时只保留最近一个窗口 |
| `record` | 连续采样，必须用 `-o` 指定 JSON 文件 |
| `report` | 离线重算 JSON。终端显示末窗，HTML 和 CSV 包含全部窗口 |
| `topo` | 发现设备、运行探测负载、生成或查看标定库 |

```bash
sudo -v
./dist/ubperf stat --target host:1:1:7 --target npu:0:0:0 \
  --baseline 2 -o copy.json -- ./benchmark

./dist/ubperf record --npu 1,2,3 --unit 1 --port 5,6 \
  --interval 2 --count 6 -o p2p.json

./dist/ubperf report examples/aiv/host-read.json \
  --compare examples/aiv/host-write.json --html compare.html
```

`stat` 返回被测程序退出码。工具错误返回 2，Ctrl+C 返回 130。

`top` 和 `record` 使用 `-o` 时逐窗写入同目录临时文件。正常结束、Ctrl+C 或采集报错时，已写完的窗口以原子替换方式发布到指定路径。强制终止或断电不保证恢复。只记录 JSON 时内存中保留最新窗口。导出 HTML / CSV 或回放时需要容纳整段记录。

`report run.json` 自动生成 `run.html`。默认路径已存在时会报错。显式指定 `--html` 或 `--csv` 时仅写指定文件，允许替换同名输出。`--terminal-only` 只输出到终端。

`doctor` 在 Host 和 NPU 各试读一个端口，对 PCIe 和 SLLC 尝试打开并读取全部选中事件。自检不运行探测负载，不保证后续每个窗口都可用。

## 选择数据源

| 参数 | 范围 |
|---|---|
| 无选择参数 | 全部 Host 和 NPU UB 端口 |
| `-a` / `--all` | 两端 UB、全部本地 NVMe 控制器和 SLLC 监测点 |
| `--source pcie,sllc` | 只采指定类别。可选 `host,npu,pcie,sllc` |
| `--host 0,1` / `--npu 0,3` | Host 芯片或 NPU 设备。支持逗号列表和 `all` |
| `--unit 1 --port 5,6` | 同时过滤已选两端的 Die 或 UB 单元及端口 |
| `--target host:1:1:7` | `host:芯片:Die:端口` |
| `--target npu:0:0:0` | `npu:设备:UB单元:端口` |
| `--pcie nvme0,nvme1` | NVMe 控制器名或 PCI 地址，例如 `0000:a4:00.0`。只支持域 0000 |
| `--sllc hisi_sccl9_sllc2` | 指定 SLLC 监测点，可用逗号分隔 |
| `--topology calibrated.json --pair npu:0,npu:5` | 仅采标定库中连接两个设备的 UB 端口 |

`--target` 可重复，跳过 UB 枚举，不能与其他 UB 选择参数混用。`--target` 和 `--pair` 均可追加 `--pcie`、`--sllc`。单独使用 `--pcie` 或 `--sllc` 时默认选择该类全部目标。

### 权限与依赖

- **Host UB** 使用 `ubctl ls` 枚举，保留 down 端口。非 root 进程通过 `sudo -n ubctl` 查询。先在同一交互终端执行 `sudo -v`。
- **NPU UB** 默认调用 `hccn_tool`。设备号来自 `/dev/davinciN`。用 `hccn_tool -g -link` 逐卡查询 UB 单元和端口，保留 DOWN 端口。指定 `--topology` 时复用本机清单。指定 `--target` 时直接读取目标端口。
- **PCIe / SLLC** 需要 Linux AArch64、兼容的 HiSilicon sysfs 事件和系统级 perf 权限。工具直接调用 `perf_event_open`，无需安装 perf 命令。

使用 `sudo` 启动整个工具时，输出归 root，随附的程序也以 root 运行。普通用户负载可在独立终端运行，配合定时采样。

CLI 按设备缓存 NPU 端口及链路状态 300 秒，重启后失效。缓存位于 `$XDG_CACHE_HOME/ubperf` 或 `~/.cache/ubperf`。用 `list --npu all --refresh` 强制重新扫描。`topo discover` 直接查询硬件。标定结果和流量计数不进缓存。

### DCMI

驱动需提供 `dcmi_interface_api.h` 和 `dcmiv2_get_port_pkt_stats_info`。在目标机编译，按需设置 `ASCEND_DRIVER_PATH` 和 `DCMI_LIB_DIR`。仅加载可信的本地适配器。常规采集和自检优先使用 `--dcmi`，其次读取环境变量 `UBPERF_DCMI`，均未配置时使用 `hccn_tool`。指定的适配器失败时直接报错。NPU 动态枚举仍需要 `hccn_tool`。

```bash
sh native/build.sh
./dist/ubperf top --npu all --dcmi ./ubperf_dcmi.so --count 5
```

`--workers` 范围 1–32，默认 6，启用 DCMI 后默认 8。同一卡的 DCMI 查询串行执行，Host 命令也串行执行。累计计数读取遇到 DCMI 状态 `-8005`、`ubctl` 退出码 5 或 `hccn_tool` 退出码 242 时最多重试两次。重试写入标准错误，成功样本记录 `retries`。Host NL 读数不重试。

## 采样窗口

`stat` 依次读取初始快照、运行负载、读取结束快照。负载须在退出前等待异步操作完成。PMU 初读位于 UB 初读之后，末读位于 UB 末读之前。不同来源没有同步锁存。

`top` 和 `record` 复用相邻快照。实际周期包含 `--interval` 指定的等待时间和采集耗时。首份快照完成后开始计算 `--duration`，末次读取可能超过该时限。连续采集的 PMU 窗口包含 UB 查询开销。

| 指标 | 计算方式 |
|---|---|
| 快照跨度 | 同一快照最晚读完时间减最早开始时间。报告取前后两次较大值，超过窗口时长的 25% 时提示 |
| 边界时差 | 起止两次快照分别计算两个 UB 端口读取中点的时间差，取绝对值较大者。不同于整批快照跨度 |
| 两端计数偏差 | 同方向 TX 与 RX 的差值绝对值除以较大值。超过 2% 时提示，不能据此判定丢包 |
| UB 业务字节 | 业务 Flit 增量 × 20 B |
| UB 速率 | 业务字节 ÷ 该端口前后两次读取中点的时间差 |
| 平均业务包长 | 业务字节 ÷ 业务包增量，含封装与填充 |
| 控制占比 | 控制字节 ÷（控制字节 + 业务字节） |
| PMU 速率 | 事件增量 ÷ perf 实际运行时间 |

端口计数包含后台负载。缺测或分母为零时显示 `—` 或空值。计数下降、端口集合变化、PMU 未调度或分时复用时分析报错。遇到 PMU 竞争时减少设备数或停止其他采集任务。

- `--baseline 2` 先采集 2 秒背景流量。保留原始速率，另算扣除背景后的速率，最低为零。
- `--payload host:1:1:7/tx=67108864` 指定每个窗口该端口该方向的有效字节。平均载荷为有效字节除以业务包数，有效占比为有效字节除以业务与控制字节之和。多路径传输需先拆分载荷。
- `--host-nl` 启用 Host 网络层计数。A5-08 上首次读取划窗，末次取区间值，可能影响其他采集器。不同固件需复核。两端链路层和 NPU 协议字段按累计值差分。网络层和链路层计数不可相加。
- PCIe 按上游根端口匹配 PMU，按设备地址过滤。单目标采集双向 MRd、MWr、Cpl Flux。多个目标共享 PMU 时，每个目标只读 `rx_mwr_flux` 和 `tx_cpl_flux`。SLLC 采集双向 data、req。两类事件均未标定为字节。

## 报告

| 视图 | 读数规则 |
|---|---|
| [物理拓扑](../examples/paths.png) | 展开「两端计数核对」查看每个方向的 TX、RX 和偏差。偏差超过 2% 时自动展开。见[端口标定](topology.md) |
| [端口热力图](../examples/matrix.png) | 显示每个已采集测点。按数据源独立着色。百分比相对当前窗口同源峰值，不代表链路利用率 |
| [时间轴](../examples/timeline.png) | 仅在有多个窗口时显示。每列对应一次采样。每行 TX、RX 共用刻度，峰值可能来自不同测点 |
| [实验对比](../examples/compare.png) | A 为参考窗口，B 为主记录当前窗口。按同一测点、方向和事件比较原始速率 |

`--compare` 可重复，只影响 HTML。终端和 CSV 仅展示主记录。HTML 内嵌所有输入数据，无需网络。

## Python API

```python
from ubperf import Session
from ubperf.output import html, raw

session = Session(["npu:0:0:0"])
session.sample(2)
raw("run.json", session.trace)
html("run.html", session.report())
```

用 `with session:` 包围自定义负载和设备同步。单个调用方可顺序复用同一会话。用 `session.baseline(2)` 增加基线。用 `Session(ports, reader=...)` 注入读取器。仅采 PMU 时可从 `ubperf` 导入 `discover_pmus`，使用 `Session([], monitors=discover_pmus("nvme0", "all"))`。
