# 命令与指标

[README](../README.md) · [端口标定](topology.md) · [实测记录](../VALIDATION.md)

在仓库根目录执行 `python3 build.py` 生成 `./dist/ubperf`。也可用 `python3 -m pip install .` 安装。

## 命令

| 命令 | 行为 |
|---|---|
| `doctor` | Host 和 NPU 各试读一个端口。PCIe 和 SLLC 逐项试读所选事件。任一失败返回 2 |
| `topology [文件]` | 指定文件时离线显示。省略文件时现场发现设备。可加 `--html topology.html` |
| `list` | 枚举所选端口和性能监测单元（PMU） |
| `stat` / `trace` | 测量一个窗口。指定 `--duration 秒数` 或 `-- 程序 参数`，默认等待 1 秒 |
| `top` | 连续刷新终端。不导出时只保留最近一个窗口 |
| `record` | 连续采样，必须用 `-o` 指定 JSON 文件 |
| `report` | 离线重算 JSON。终端显示末窗，HTML 和 CSV 包含全部窗口 |
| `topo` | 发现设备、运行探测负载、生成或查看标定库 |

```bash
sudo -v
./dist/ubperf doctor --source host npu
./dist/ubperf stat --target host:1:1:7 --target npu:0:0:0 \
  --baseline 2 -o copy.json -- ./benchmark

./dist/ubperf record --npu 1,2,3 --unit 1 --port 5,6 \
  --interval 2 --count 6 -o p2p.json

./dist/ubperf report current.json \
  --compare baseline.json --html compare.html
```

`stat` 返回被测程序退出码。工具错误返回 2，Ctrl+C 返回 130。

## 文件与内存

- `report run.json` 生成 `run.html`。同名文件已存在时，显式指定 `--html` 可覆盖。只看终端用 `--terminal-only`。
- `top` 和 `record` 指定 `-o` 后逐窗写入临时文件。正常结束、Ctrl+C 或采集失败时，已写完的窗口会替换目标文件。断电或强制终止可能丢失记录。
- 长时间采集建议只写 JSON，内存中仅保留最新窗口。回放、导出 HTML 或 CSV 需要加载全部窗口。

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
| `--topology calibrated.json --linked` | 在已选范围内，只读两端都入选的已标定端口对 |
| `--topology calibrated.json --pair npu:0,npu:5` | 仅采标定库中连接两个设备的 UB 端口 |

`--target` 可重复，跳过 UB 枚举，不能与其他 UB 选择参数混用。`--target` 和 `--pair` 均可追加 `--pcie`、`--sllc`。单独使用 `--pcie` 或 `--sllc` 时默认选择该类全部目标。

## 权限与依赖

- **Host UB** 使用 `ubctl ls` 枚举，保留 DOWN 端口。非 root 进程通过 `sudo -n ubctl` 查询。先在同一交互终端执行 `sudo -v`。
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

`--workers` 范围 1–32，默认 6，DCMI 默认 8，启用 `--dcmi-by-unit` 后默认 16。Host 命令串行执行。累计计数读取遇到 DCMI 状态 `-8005`、`ubctl` 退出码 5 或 `hccn_tool` 退出码 242 时最多重试两次。重试写入标准错误，成功样本记录 `retries`。Host NL 读数不重试。

### 端口对调度

`stat`、`top` 和 `record` 加载本机标定库后自动配对。两个端口都有空闲线程和可用查询资源时，调度器连续提交两次读取。其他端口照常采集。单线程按顺序读取。驱动仍逐端口返回计数，实际时差见报告中的「边界时差」。

| 需求 | 参数 | A5-08 采集范围 |
|---|---|---|
| 查未知流量 | `--npu all` | 152 个 NPU 端口 |
| 缩短全量扫描 | `--npu all --dcmi-by-unit` | 152 个 NPU 端口，UB0 和 UB1 可并发 |
| 观察已标定卡间连接 | `--npu all --linked` | 28 对，56 个端口 |
| 观察已标定的 Host 和卡间连接 | `--linked` | 36 对，72 个端口 |

```bash
export UBPERF_DCMI="$PWD/ubperf_dcmi.so"
./dist/ubperf record --topology calibrated.json --npu all --dcmi-by-unit \
  --interval 1 --count 5 -o full.json
./dist/ubperf top --topology calibrated.json --npu all --linked
```

- `--linked` 需要 `--topology`，不能与 `--all`、`--pair` 或 `--target` 同用。筛选后没有完整端口对时返回错误。未标定路径即使有流量也会被排除。
- DCMI 默认每卡串行。`--dcmi-by-unit` 允许同一卡的 UB0 和 UB1 并发，同一单元仍串行。此模式在 A5-08 上验证。出现长尾或频繁重试时，去掉该选项或减少 `--workers`。
- Python 调用方可传入 `Session(ports, links=inventory["links"], reader=reader)`。用 `DcmiReader(path, by_unit=True)` 开启单元并发。调用方需核对标定库与采集主机一致。

## 采样窗口

`stat` 依次读取初始快照、运行负载、读取结束快照。负载须在退出前等待异步操作完成。PMU 初读位于 UB 初读之后，末读位于 UB 末读之前。不同来源没有同步锁存。

`top` 和 `record` 复用相邻快照。实际周期包含 `--interval` 指定的等待时间和采集耗时。首份快照完成后开始计算 `--duration`，末次读取可能超过该时限。连续采集的 PMU 窗口包含 UB 查询开销。

| 指标 | 计算方式 |
|---|---|
| 快照跨度 | 同一快照最晚读完时间减最早开始时间。报告取前后两次较大值，超过窗口时长的 25% 时提示 |
| 边界时差 | 起止两次快照分别计算两个 UB 端口读取中点的时间差，取绝对值较大者。单位为 ms |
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

[示例报告](../examples/report.html) 可离线打开。

| 视图 | 读数规则 |
|---|---|
| 物理拓扑 | 展开「两端计数核对」查看每个方向的 TX、RX 和偏差。偏差超过 2% 时自动展开。见[端口标定](topology.md) |
| 流量拓扑 | 选择设备对或切换方向。TX 只累计源端，RX 只累计目标端。虚线框标记疑似中转设备。 |
| 端口热力图 | 显示每个已采集测点。按数据源独立着色。百分比相对当前窗口同源峰值，不代表链路利用率 |
| 时间轴 | 仅在有多个窗口时显示。每列对应一次采样。每行 TX、RX 共用刻度，峰值可能来自不同测点 |
| 实验对比 | A 为参考窗口，B 为主记录当前窗口。按同一测点、方向和事件比较原始速率 |

流量拓扑只使用两端计数偏差不超过 2% 的已标定端口对。对两台 NPU 之间的流量，工具在同一窗口内匹配中间设备的 RX 和 TX。两段链路的主方向流量均须达到 1 MiB，匹配方向须同为主方向或同为反向。收发量相差不超过 2% 且双向查找结果唯一时，图中标出一个疑似中转设备。并发传输也可能满足这些条件，端口计数无法证明实际转发路径。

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
