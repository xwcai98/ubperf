# ubperf

在 Host 上同时观测 Host 和 NPU 的 UB 端口、PCIe 设备与 SLLC。用一个命令包住已有程序，获得端口流量、平均业务包长、控制开销、协议计数和链路错误。无需在 NPU 部署代理。采集面向 Ascend 950DT，离线分析只需 Python 3.8+ 标准库。

[8 卡全量报告](examples/full.html) · [四源联合报告](examples/interconnect.html) · [双端拷贝报告](examples/duplex.html) · [AIV 多目标 P2P 报告](examples/peer.html) · [实测记录与限制](VALIDATION.md)

![8 卡端口矩阵](examples/matrix.png)

## 先看一份实测报告

在本目录运行以下命令。用浏览器打开生成的 report.html。页面不访问网络。

```bash
python3 -m ubperf report examples/duplex.json --html report.html --csv ports.csv
```

选择窗口 1、2 查看发送和接收方向互换。切换到“包长与控制”检查平均业务包长。图表标题中显示的字节数是筛选后该侧的总量，趋势图始终展示所选端点的全部已采集端口。条形长度在同一张表内按最大方向速率归一化。

## 在 A5 上采集

在源码根目录运行 `python3 build.py`。只复制生成的 `dist/ubperf` 到服务器即可，目标机需有 Python 3.8+。也可在源码根目录用 `python3 -m ubperf`，或通过 `python3 -m pip install .` 安装命令和 Python 库。

```bash
# 仅 NPU。0 号卡的 UB 0 端口 0，每次快照后等待两秒。
./ubperf top --npu 0 --unit 0 --port 0 --interval 2 --count 5

# 需要 Host 时，先在同一交互终端授权 ubctl。
sudo -v
./ubperf list
./ubperf stat --target host:1:1:7 --target npu:0:0:0 -o run.json --html run.html -- ./benchmark

# 不确定流量走哪个口时，首次可扩大范围。
./ubperf stat --host all --npu 0 --duration 5 --limit 20
./ubperf record --npu 1,2,3 --unit 1 --port 5,6 --interval 2 --count 6 -o p2p.json
./ubperf report p2p.json --html p2p.html --csv p2p.csv
```

| 选择方式 | 说明 |
|---|---|
| 不指定设备或 -a | 扫描两侧全部端口。A5-08 上一次全机快照约需 9 秒 |
| --host 0,1 | 只选 Host，编号为 chip_id。可同时指定 --npu |
| --npu 0,3 | 只选 NPU，编号来自 /dev/davinciN |
| --unit 1 --port 5,6 | 在选择的两侧同时筛选控制器和端口 |
| --target host:1:1:7 | Host 的 chip_id、die_id、port_id。可重复使用 --target |
| --target npu:0:0:0 | NPU 的 device、UB、port。精确指定时跳过拓扑枚举 |

Host 由 `ubctl ls` 发现，包括 down 的端口。NPU 的 profile 表示按 A5-08 每设备 2 个 UB、各 9 个端口列出的候选位置，不代表链路已连接。其他配置优先用 --target。工具会检查返回的 port_id。精确选择只验证实际请求的端口。

非 root 进程通过 `sudo -n ubctl` 读取 Host。NPU 使用 `hccn_tool`。工具不保存口令，不给被测程序提权。SSH 无终端时 sudo 缓存可能按父进程隔离，建议打开交互终端再执行。权限不足时可先只用 --npu。默认关闭 Host NL，显式使用 --host-nl 前请确认没有其他采集器争读。

## 怎样读数

- 每个端口的 TX 表示发送，RX 表示接收。不要把同一传输两端的字节相加。这里观测整条端口，后台业务也会计入。不能仅凭计数确定进程、报文分布或 API 内部实现。
- 业务字节等于业务 Flit 增量乘 20。平均业务包长等于业务字节除以业务包增量，包含封装与填充。控制占比为控制字节除以业务和控制字节之和。NPU 未暴露的指标以 — 或空值显示。
- 已知程序在单个端口、单个方向的有效字节数时，可给 stat 或 report 增加 `--payload host:1:1:7/tx=67108864`。适用于每个窗口都有同一有效字节数的场景。平均载荷用已知字节数除以业务包数，有效占比用已知字节数除以业务加控制字节。多路径时不要把整机有效字节直接归给单口。
- --baseline 2 在运行前增加 2 秒背景采样。结果保留原值，额外给出逐端口逐方向扣除背景速率后的估算，最低为零。背景发生变化时该估算可能失真。
- --host-nl 在 A5-08 按区间语义取末读值，首读划窗。未证实所有固件均如此。NPU 协议字段和两端 DL 字段按累计差分。NL 与 DL 可能描述同一批流量，不能相加。协议读数与 DL 的采样时间不同。
- stat 先取完整快照，再启动程序并等待退出，最后取第二份快照。程序要自行等待异步工作完成。窗口时间只包含被测程序或等待时间。速率采用各端口两次读取时间中点之间的间隔，单位 B/s。报告给出两次快照中较长的一次跨度。跨度超过窗口的 25% 时提示，阈值仅供参考。
- record 和 top 复用相邻快照。--interval 为每轮最短等待秒数，实际周期包含采集开销。--duration 从首份快照结束计时，末次读取可能超出该时限。--workers 默认 6，范围 1 到 32。无导出的 top 只保留末窗。导出时会在内存中保留已完成窗口，长记录建议用 --count 分段。
- stat 透传子程序退出码。工具失败返回 2，Ctrl+C 返回 130。仅有完整窗口才写出原始 JSON。计数下降或端口不齐会报错，不猜回绕位宽。导出同名文件会被原子替换，各输出请使用独立路径。

## Python 接口

```python
from ubperf import Session
from ubperf.output import html, raw

s = Session(["host:1:1:7", "npu:0:0:0"])
with s:
    run_workload()   # 替换为自己的调用，包含设备同步
raw("run.json", s.trace)
html("run.html", s.report())
```

同一个 Session 可顺序使用多个窗口。可在进入窗口前调用 `s.baseline(2)`。通过 `Session(ports, reader=...)` 注入其他读取器，返回格式见样例。一个 Session 由一个调用方管理，端口并发由内部线程池完成。

## 实现与测试

- backends.py 负责拓扑和只读查询，把原始数字及单调时间戳按端口、层次保存。
- session.py 管理并发和窗口屏障。metrics.py 只处理数据，离线回放不调用设备命令。
- output.py 负责终端、JSON、CSV 和离线 HTML。cli.py 管理参数和进程生命周期。
- `python3 -m unittest discover -s tests -v` 可在无硬件环境验证。实机检查见 [VALIDATION.md](VALIDATION.md)。

## PCIe 和 SLLC

默认采集 Host 和 NPU 的 UB 端口。显式使用 `--all` 会同时加入本地 NVMe 控制器和所有 SLLC 监测点。若只需要一个设备，优先指定它，缩短快照时间。

```bash
./ubperf list --source pcie,sllc
sudo ./ubperf top --source pcie,sllc --limit 16
sudo ./ubperf stat --pcie nvme0 --sllc --duration 3 --html io.html
sudo ./ubperf record --target host:1:1:7 --target npu:0:0:0 --pcie nvme0 --sllc --count 5 -o mixed.json
./ubperf report mixed.json --html mixed.html --csv mixed.csv
sudo ./ubperf stat --all --duration 30 --html full.html
```

实时 PMU 采集要求 Linux AArch64、兼容的 HiSilicon sysfs 事件和系统级 perf 权限。无需安装 perf 命令。用 sudo 启动整个工具时，输出归 root，随附的被测命令也以 root 运行。普通用户负载建议另开终端运行，用定时窗口采样。离线报告无需权限。

- `--pcie nvme0,nvme1` 也接受完整 PCI 地址，如 `--pcie 0000:a4:00.0`。当前支持域 0000。自动枚举范围是 NVMe 控制器。程序按上游根端口匹配 PMU，使用设备 BDF 过滤。单个目标采集 MRd、MWr、Cpl 双向 Flux。多个目标共享同一 PMU 时，每个目标只采集 rx_mwr_flux 和 tx_cpl_flux。计数器被分时复用或未调度时，工具拒绝计算速率，请减少设备或关闭竞争的采集任务。
- `--sllc hisi_sccl9_sllc2` 可用逗号选择多个监测点。采集双向 data 和 req。计数包含同一监测点的其他负载。
- PMU 表展示原始增量和每秒计数。速率使用 perf 的实际运行时间。基线校正值见 HTML 和 CSV。不要将 Flux 当成字节数，也不要跨层相加。趋势下拉框可选择单个监测点和事件族。
- stat 在 UB 初始快照后读取 PMU，任务结束先读 PMU。连续采集复用边界快照，PMU 窗口会覆盖 UB 查询开销。各源没有硬件同步锁存。
- Python 接口可用 `Session([], monitors=discover_pmus("nvme0", "all"))`。从 ubperf 导入 Session 和 discover_pmus。

## 从总览定位测点

[拓扑热力图](examples/topology.png) · [多源时间轴](examples/timeline.png) · [端口矩阵](examples/matrix.png) · [实验对比](examples/compare.png)

- 拓扑热力图按 PCIe 核、SCCL、Host 芯片与 Die、NPU 与 UB 单元分组。每行左侧显示峰值速率、方向和测点。每类数据源使用独立色阶，深色表示速率高。默认用平方根色阶，可切换对数色阶查看小流量。每个 NPU UB 单元展示所选方向速率最高的端口。分组不推断物理连线。
- 多源时间轴用等宽列对齐窗口。每行分别取 TX、RX 速率最高的测点。蓝色和绿色条形共用行内峰值，旁边显示实际速率。两个方向可能来自不同端口。悬停查看测点和数值，点击切换窗口。展开单端点趋势可追踪同一个测点。
- NPU 矩阵按 UB 单元分组。行表示设备编号，列表示端口。默认展示十进制 B/s，可切换到相对峰值。灰色 0 表示没有流量，虚线框表示未采集。百分比表示该测点速率相对当前窗口全部已选 NPU 端口峰值的比例。它不表示链路利用率。点击色块筛选下方明细，清空筛选框恢复。
- 实验对比支持同一记录的不同窗口和多份独立记录。A 为下拉框选中的参考窗口，B 为主记录当前窗口。按相同测点、方向和事件比较原始速率。双向取峰值时，两次的最高方向可能不同。研究单向变化时请选择 TX 或 RX。条形长度在每一行独立归一化。默认按百分比变化的绝对值降序排序，也可按数据源分组查看速率差的绝对值，或按测点名称排序。参考速率为零时，界面标记从零增加或显示横线。检查快照跨度和退出状态后再解释差异。

先用相同测点和负载规模分别记录不同机制，再运行以下命令。用文件名标明实验机制，工具不会从流量推断发起方式。

```bash
./ubperf report aiv.json --compare urma.json --compare ubmem.json --compare sdma.json --html compare.html
```

对比只影响 HTML。终端和 CSV 展示主记录。所有记录都嵌入 HTML，不需要联网。
