# 使用指南

[README](../README.md) · [命令参考](reference.md) · [指标说明](metrics.md) · [常见问题](faq.md)

先按[快速开始](../README.md#快速开始)配置 `ubperf`，再在仓库根目录执行 `mkdir -p samples reports`。以下示例用 `samples/` 存原始记录，用 `reports/` 存导出文件。重复实验时换用新的文件名。

## 离线回放

在有 Python 3.8 或更高版本的机器上，用仓库中的异步拷贝记录生成报告。此步骤无需 A5 硬件。

```bash
ubperf report examples/data/d2d-async.json \
  --topology examples/data/topology.json --html reports/d2d.html
```

打开 `reports/d2d.html` 查看流量拓扑。示例记录缺少机器标识，工具会提示核对标定库。这份记录与随附标定库来自同一台测试机。

回放自己采集的单卡记录时，可直接运行 `ubperf report samples/run.json --html reports/replay.html`。不要把示例标定库套用到其他机器的记录上。

## 多场景对比

用仓库里的两次卡间拷贝记录生成对比表。

```bash
ubperf compare examples/data/d2d-sync.json examples/data/d2d-async.json \
  -o reports/compare.html --csv reports/compare.csv
```

在页面上选择指标和参考场景，输入端口名或 PMU 名筛选测点。每列是一个文件中的一个阶段。没有阶段名时，同一文件的所有窗口归为一组。每格列出中位数、范围和有效窗口数。报告按测点名称和方向对齐数据，缺测显示「—」。

同一阶段跑多轮时，可以复用阶段名。已把轮次写进名称的记录可加 `--merge-rounds`。例如 `NUMA1 H2D round0` 和 `NUMA1 H2D round1` 会归入 `NUMA1 H2D`，D2H 仍单独统计。

比较控制流量时，先选同一个 Host 端口和方向。等量传输可看「控制包/业务包」，不同包长可看「控制 flit/业务 KiB」。再切换到「控制包/s」，检查总数增加是否与采样时间变长有关。具体口径见[指标说明](metrics.md)。

## 采集内存控制器事件

```bash
ubperf doctor --source ddrc
ubperf list --ddrc
ubperf record --host all --npu 0 --ddrc --hha --sllc -- ./benchmark
```

需要系统级 perf 权限及 Host UB 读取权限。只看 DDRC 时可运行 `ubperf stat --ddrc --duration 5`。在报告中展开原始数据，查看各 SCCL 已选通道的读写事件合计和各通道明细。SCCL 编号与 NUMA 编号的对应关系取决于机器拓扑。

## 观察正在运行的任务

```bash
ubperf doctor --source npu
ubperf list --npu 0
ubperf top --npu 0 --interval 1 --count 5
```

先用 `list` 查看端口，再用 `top` 找出收发量较大的端口。`--interval 1` 表示两次采集之间等待 1 秒，加上读取计数器的时间，实际刷新间隔会更长。

## 运行程序并保存报告

```bash
ubperf record --npu 0 -- ./benchmark
```

工具先检查程序路径，枚举所选端口，读取初始计数，再启动程序。程序退出后读取结束计数，生成 JSON 和 HTML。程序应在退出前等待设备操作完成。输出目录默认为 `samples/run-…/`，每次运行单独保存。用 `-o samples/test.json` 指定文件时，报告默认写入 `samples/test.html`。

首次测量先保留整张卡的端口。指定 `--npu 0` 只采这张卡，查看 CPU 对端时再加 `--host all`，先执行 `sudo -v`。工具优先读取[本机标定库](topology.md#本机拓扑缓存)。找不到标定结果时，`record -- COMMAND` 依次检查当前目录下的 `samples/calibrated.json` 和 `calibrated.json`，校验通过后存入本机缓存。可用 `--topology` 指定其他标定库。没有可用标定库时，工具尝试获取设备拓扑，保留端口计数，不自动运行标定负载。换卡或改线后请重新标定。

短任务可使用[DCMI 适配器](reference.md#dcmi)。以下示例适用于已确认流量经过 NPU 0 的 UB0 P0 和 UB1 P0 的场景。

```bash
sh native/build.sh
export UBPERF_DCMI="$PWD/ubperf_dcmi.so"
ubperf record --npu 0 --port 0 --repeat 8 -- ./benchmark
```

`--port 0` 只采两个 UB 单元的 P0，其他端口的流量不会出现在报告中。`--repeat 8` 在同一对快照之间依次启动程序 8 次，计时包括每次启动和退出。不适合有一次性副作用的命令。若程序本身支持循环，优先在程序内重复传输。对比[快照开销实测](validation/performance.md#命令采集的快照开销)。

## 按阶段采集

已接入 [C/C++ 分阶段采样](integration.md)的程序可以在一次运行中生成多个窗口。以下命令同时记录 CPU、NPU 和 SSD 的 PCIe 事件。根据本机设备修改参数。

```bash
sudo -v
ubperf record --phases --npu 0 --host all --pcie nvme3 -- ./benchmark
```

## 跟踪一次卡间拷贝

把 `./benchmark` 换成自己的程序。程序退出前应等待异步拷贝完成。

```bash
ubperf stat --npu all -o samples/copy.json -- ./benchmark
ubperf report samples/copy.json --html reports/copy.html
```

第一次测量建议保留所有卡。只采源卡和目标卡会漏掉其他卡上的流量。已有[本机标定库](topology.md)时，`stat` 会自动加载，报告可按已标定连接核对两端计数。

## 同时观察 CPU 和 NPU

```bash
sudo -v
ubperf doctor --source host npu
ubperf stat --source host,npu --duration 5 -o samples/host.json
ubperf report samples/host.json --html reports/host.html
```

在另一个终端运行负载。向卡上写数据时，先找 Host 发送量较大的端口，再看 NPU 接收量。反向拷贝则看 NPU 发送和 Host 接收。不同拷贝方式可能使用不同端口。

## 记录一段时间并导出 CSV

```bash
ubperf record --npu 0,1 --interval 2 --count 6 -o samples/series.json
ubperf report samples/series.json --html reports/series.html --csv reports/series.csv
```

HTML 时间轴和 CSV 包含全部六个窗口，终端只显示最后一个。长时间运行时先保存 JSON，结束后再导出，采集进程只需保留最新窗口。

## 查看端口分流

打开[双口读 Host](../examples/report.html#scene-8)，选择「端口分流」。默认显示 NPU 0 的 RX。两个端口分别接收 263.89 MiB 和 263.75 MiB，合计 527.64 MiB。切换到 CPU 1 的 TX 可以核对发送量。收发两端记录的是同一批数据，不要相加。

程序用 25.841 ms 读取 512 MiB，应用吞吐为 19.35 GiB/s。两个端口的读取间隔都超过 439 ms，速率合计只有 1.17 GiB/s。短时传输建议先看字节数和分流占比，再看程序计时。计算方法见[分流与带宽](metrics.md#分流与带宽)。

## 对比两次实验

示例报告中，右上角选择当前场景 B，再打开「实验对比」选择参考场景 A。可对比单口与双口、URMA 与 UBMEM、D2D 同步与异步拷贝。若两次的端口范围或载荷不同，报告会提示差异。

也可以用两份原始记录生成对比报告。

```bash
ubperf report examples/data/urma/dual-read.json \
  --compare examples/data/urma/single-read.json --html reports/urma-compare.html
```

选择「实验对比」，左侧是单口，右侧是双口。两次读取的有效载荷均为 512 MiB，双口这次的应用吞吐比单口高 4.52%。这是一组单次记录，不能据此判断长期收益。

以下示例使用随仓库提供的两次 AIV 写入记录，一次写入 NPU 1，另一次均分给 NPU 1 和 NPU 2。

```bash
ubperf report examples/data/aiv/fanout.json \
  --compare examples/data/aiv/peer-write.json --html reports/compare.html
```

打开「实验对比」。A 是 `--compare` 指定的单目标记录，B 是双目标记录。对照 NPU 0 的 UB1 P7 和 P6 时，先核对采集范围。某个端口未采集时不能按零流量处理。
