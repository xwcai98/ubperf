# 命令参考

[README](../README.md) · [指标说明](metrics.md) · [端口标定](topology.md) · [实测记录](validation.md)

首次使用请先按[快速开始](../README.md#快速开始)配置 `ubperf`。

## 命令

| 命令 | 行为 |
|---|---|
| `doctor` | Host 和 NPU 各试读一个端口。PCIe、SLLC、HHA、DDRC 逐项试读所选事件。任一失败返回 2 |
| `topology [文件]` | 指定文件时离线显示。省略文件时现场发现设备。可加 `--html reports/topology.html` |
| `list` | 枚举所选端口和性能监测单元（PMU） |
| `stat` / `trace` | 测量一个窗口。指定 `--duration 秒数` 或 `-- 程序 参数`，默认等待 1 秒 |
| `top` | 连续刷新终端。不导出时只保留最近一个窗口 |
| `record` | 带 `-- 程序 参数` 时生成 JSON 和 HTML，默认一个窗口。省略程序时连续采样，必须指定 `-o` |
| `report` | 离线重算 JSON。终端显示末窗，HTML 和 CSV 包含全部窗口 |
| `compare 文件…` | [多场景对比](usage.md#多场景对比)。默认写入 `compare.html`，用 `-o` 改路径，`--csv` 同时导出汇总表 |
| `topo` | 发现设备、运行探测负载、生成或查看标定库 |

查看子命令支持的完整参数可运行 `ubperf stat --help` 或 `ubperf topo probe --help`。常用命令组合见[使用指南](usage.md)。

`doctor --source host npu` 用空格分隔数据源。`list`、`stat`、`top` 和 `record` 使用逗号，例如 `stat --source host,npu`。

`stat` 和带程序的 `record` 返回被测程序退出码。工具错误返回 2，Ctrl+C 返回 130。

## 时间与输出参数

| 参数 | 用法 |
|---|---|
| `--duration 5` | 定时采集 5 秒。测量单个命令时改用 `-- 程序 参数` |
| `--phases` | `record -- 程序` 按 [C/C++ 标记](integration.md)生成多个独立窗口。不能与 `--repeat`、`--duration`、`--count`、`--interval` 同用 |
| `--repeat 8` | 仅用于 `record -- 程序`。同一窗口内依次执行 8 次，首次失败即停止。JSON 窗口的 `runs` 记录实际执行次数 |
| `--interval 2 --count 6` | 连续采集 6 个窗口，每次等待 2 秒。默认等待 1 秒 |
| `--baseline 2` | 负载开始前测 2 秒背景流量，保留原始速率和扣除背景后的速率 |
| `-o samples/run.json` | 保存原始记录，可用于回放 |
| `--html reports/run.html` | 生成离线报告，显式指定路径时可替换已有文件 |
| `--csv reports/run.csv` | 每个窗口、每个测点一行 |
| `--limit 12` | 设定终端每侧显示的行数，默认 12 |
| `--compare samples/base.json` | 回放时添加参考记录，可重复使用，需同时指定 `--html` |

## 文件与内存

先用 `mkdir -p samples reports` 创建输出目录。

- `report run.json` 生成 `run.html`。同名文件已存在时，显式指定 `--html` 可覆盖。只看终端用 `--terminal-only`。
- `top` 和连续采样的 `record` 指定 `-o` 后逐窗写入临时文件。正常结束、Ctrl+C 或采集失败时，已写完的窗口会替换目标文件。断电或强制终止可能丢失记录。
- 长时间采集建议只写 JSON，内存中仅保留最新窗口。回放、导出 HTML 或 CSV 需要加载全部窗口。

## 选择数据源

| 参数 | 范围 |
|---|---|
| 无选择参数 | 全部 Host 和 NPU UB 端口 |
| `-a` / `--all` | 两端 UB、全部本地 NVMe 控制器和 SLLC 监测点 |
| `--source pcie,sllc` | 只采指定类别。可选 `host,npu,pcie,sllc,hha,ddrc` |
| `--host-nl` | 采集 Host 端口的 [URMA 和 UBMEM 包数](metrics.md#urma-和-ubmem)。读取可能影响其他采集器 |
| `--host 0,1` / `--npu 0,3` | Host 芯片或 NPU 设备。支持逗号列表和 `all` |
| `--unit 1 --port 5,6` | 同时过滤已选两端的 Die 或 UB 单元及端口 |
| `--target host:1:1:7` | `host:芯片:Die:端口` |
| `--target npu:0:0:0` | `npu:设备:UB单元:端口` |
| `--pcie nvme0,nvme1` | NVMe 控制器名或 PCI 地址，例如 `0000:a4:00.0`。只支持域 0000 |
| `--ddrc` | 读取 `flux_rd`、`flux_wr`，默认全部通道。可指定逗号分隔的 PMU 名，如 `--ddrc hisi_sccl0_ddrc0_0`。需显式启用 |
| `--hha` | 读取全部 HHA 的 `rx_outer`，也可指定逗号分隔的 PMU 名称。需要显式启用，`--all` 保持原采集范围 |
| `--sllc hisi_sccl9_sllc2` | 指定 SLLC 监测点，可用逗号分隔 |
| `--linked` | 在已选范围内，只读两端都入选的已标定端口对 |
| `--pair npu:0,npu:5` | 仅采标定库中连接两个设备的 UB 端口 |

`--target` 可重复，跳过 UB 枚举，不能与其他 UB 选择参数混用。`--target` 和 `--pair` 均可追加 `--pcie`、`--sllc`、`--hha`、`--ddrc`。单独使用任一选项 时默认选择该类全部目标。

## 权限与依赖

- **Host UB** 使用 `ubctl ls` 枚举，保留 DOWN 端口。非 root 进程通过 `sudo -n ubctl` 查询。先在同一交互终端执行 `sudo -v`。
- **NPU UB** 设备号来自 `/dev/davinciN`。通过驱动逐卡查询 UB 单元和端口，保留 DOWN 端口。指定 `--topology` 时复用本机清单。指定 `--target` 时直接读取目标端口。
- **PCIe / SLLC / HHA / DDRC** 需要 Linux AArch64、兼容的 HiSilicon sysfs 事件和系统级 perf 权限。工具直接调用 `perf_event_open`，无需安装 perf 命令。

使用 `sudo` 启动整个工具时，输出归 root，随附的程序也以 root 运行。普通用户负载可在独立终端运行，配合定时采样。

CLI 按设备缓存 NPU 端口及链路状态 300 秒，重启后失效。缓存位于 `$XDG_CACHE_HOME/ubperf` 或 `~/.cache/ubperf`。用 `list --npu all --refresh` 强制重新扫描。`topo discover` 直接查询硬件。整机清单和标定结果按[本机拓扑缓存](topology.md#本机拓扑缓存)单独保存。缓存不含采样窗口的流量计数。

### DCMI

驱动需提供 `dcmi_interface_api.h` 和 `dcmiv2_get_port_pkt_stats_info`。在目标机编译，按需设置 `ASCEND_DRIVER_PATH` 和 `DCMI_LIB_DIR`。仅加载可信的本地适配器。常规采集和自检优先使用 `--dcmi`，其次读取环境变量 `UBPERF_DCMI`，均未配置时使用 `hccn_tool`。指定的适配器失败时直接报错。NPU 动态枚举仍需要 `hccn_tool`。

```bash
sh native/build.sh
ubperf top --npu all --dcmi ./ubperf_dcmi.so --count 5
```

`--workers` 范围 1–32，默认 6，DCMI 默认 8，启用 `--dcmi-by-unit` 后默认 16。Host 命令串行执行。累计计数读取遇到 DCMI 状态 `-8005`、`ubctl` 退出码 5 或 `hccn_tool` 退出码 242 时最多重试两次。重试写入标准错误，成功样本记录 `retries`。Host NL 读数不重试。

### 端口对调度

`stat`、`top` 和 `record` 加载本机标定库后自动配对。两个端口都有空闲线程和可用查询资源时，调度器连续提交两次读取。其他端口照常采集。单线程按顺序读取。驱动仍逐端口返回计数，实际时差见报告中的「边界时差」。

| 需求 | 参数 | 双路 Server 采集范围 |
|---|---|---|
| 查未知流量 | `--npu all` | 152 个 NPU 端口 |
| 缩短全量扫描 | `--npu all --dcmi-by-unit` | 152 个 NPU 端口，UB0 和 UB1 可并发 |
| 观察已标定卡间连接 | `--npu all --linked` | 28 对，56 个端口 |
| 观察已标定的 Host 和卡间连接 | `--linked` | 44 对，88 个端口 |

```bash
export UBPERF_DCMI="$PWD/ubperf_dcmi.so"
ubperf record --topology samples/calibrated.json --npu all --dcmi-by-unit \
  --interval 1 --count 5 -o samples/full.json
ubperf top --topology samples/calibrated.json --npu all --linked
```

- `--linked` 需要本机标定库或显式指定的 `--topology`，不能与 `--all`、`--pair` 或 `--target` 同用。筛选后没有完整端口对时返回错误。未标定路径即使有流量也会被排除。
- `record -- 程序` 配置 DCMI 后默认按 UB 单元并行，`--workers 1` 可切回串行。其他模式下 DCMI 默认每卡串行。`--dcmi-by-unit` 允许同一卡的 UB0 和 UB1 并发，同一单元仍串行。此模式在 双路 Server 上验证。出现长尾或频繁重试时，去掉该选项或减少 `--workers`。
- Python 调用方可传入 `Session(ports, links=inventory["links"], reader=reader)`。用 `DcmiReader(path, by_unit=True)` 开启单元并发。调用方需核对标定库与采集主机一致。

## Python API

```python
from ubperf import Session
from ubperf.output import html, raw

session = Session(["npu:0:0:0"])
session.sample(2)
raw("samples/run.json", session.trace)
html("reports/run.html", session.report())
```

用 `with session:` 包围自定义负载和设备同步。单个调用方可顺序复用同一会话。用 `session.baseline(2)` 增加基线。用 `Session(ports, reader=...)` 注入读取器。仅采 PMU 时可从 `ubperf` 导入 `discover_pmus`，使用 `Session([], monitors=discover_pmus("nvme0", "all"))`。

## 为采样窗口添加负载信息

外部程序可以在 `ubperf/1` 的每个窗口中写入可选的 `workload` 对象。下面的 Python 示例使用当前窗口对应的实测值。

```python
session.trace["windows"][-1]["workload"] = {
    "label": "Host → NPU 0",
    "device": "npu:0",
    "direction": "rx",
    "bytes": 536870912,
    "elapsed_ms": 25.841,
}
```

`device` 填已采集的 `npu:编号` 或 `host:编号`。`direction` 填该设备的 `tx` 或 `rx`。`bytes` 是本次传输的有效字节总数，须为正整数。`label` 和 `elapsed_ms` 可省略。计时须为正数，单位为毫秒。负载失败时请保留退出码，省略负载信息。

回放时，只有选中匹配的设备和方向才会显示载荷与端口流量的差额。`--payload` 仍用于给单个端口指定载荷。

## 多场景汇总

`ubperf compare 文件… [-o 对比页] [--csv 汇总表] [--merge-rounds]` 读取原始采集 JSON。至少需要两个场景，可以来自同一文件的不同阶段。负载退出码非零时停止比较。默认按文件和完整阶段名分组。`--merge-rounds` 只去掉独立的轮次标记（如 `R2`、`round3`，不区分大小写）。

CSV 以首个文件的首个阶段为参考。每行对应一个场景、测点和指标。`delta` 为中位数之差，`change_pct` 为差值除以参考中位数再乘 100。参考值为零时百分比留空。网页中切换参考场景不会修改 CSV。原有 `report --compare` 仍用于逐窗口查看速率变化。
