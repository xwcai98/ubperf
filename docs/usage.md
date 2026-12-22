# 使用指南

[README](../README.md) · [命令参考](reference.md) · [指标说明](metrics.md) · [常见问题](faq.md)

在仓库根目录执行 `python3 build.py` 和 `mkdir -p samples reports`。以下示例用 `samples/` 存原始记录，用 `reports/` 存导出文件。重复实验时换用新的文件名。

## 离线回放

在有 Python 3.8 或更高版本的机器上，用仓库中的异步拷贝记录生成报告。此步骤无需 A5 硬件。

```bash
./dist/ubperf report examples/data/d2d-async.json \
  --topology examples/data/topology.json --html reports/d2d.html
```

打开 `reports/d2d.html` 查看流量拓扑。示例记录缺少机器标识，工具会提示核对标定库。这份记录与随附标定库来自同一台测试机。

回放自己采集的单卡记录时，可直接运行 `./dist/ubperf report samples/run.json --html reports/replay.html`。不要把示例标定库套用到其他机器的记录上。

## 观察正在运行的任务

```bash
./dist/ubperf doctor --source npu
./dist/ubperf list --npu 0
./dist/ubperf top --npu 0 --interval 1 --count 5
```

先用 `list` 查看端口，再用 `top` 找出收发量较大的端口。`--interval 1` 表示两次采集之间等待 1 秒，加上读取计数器的时间，实际刷新间隔会更长。

## 跟踪一次卡间拷贝

把 `./benchmark` 换成自己的程序。程序退出前应等待异步拷贝完成。

```bash
./dist/ubperf stat --npu all -o samples/copy.json -- ./benchmark
./dist/ubperf report samples/copy.json --html reports/copy.html
```

第一次测量建议保留所有卡。只采源卡和目标卡会漏掉其他卡上的流量。已有[本机标定库](topology.md)时，在 `stat` 的 `--` 前加 `--topology samples/calibrated.json`，报告才能按已标定连接核对两端计数。

## 同时观察 CPU 和 NPU

```bash
sudo -v
./dist/ubperf doctor --source host npu
./dist/ubperf stat --source host,npu --duration 5 -o samples/host.json
./dist/ubperf report samples/host.json --html reports/host.html
```

在另一个终端运行负载。向卡上写数据时，先找 Host 发送量较大的端口，再看 NPU 接收量。反向拷贝则看 NPU 发送和 Host 接收。不同拷贝方式可能使用不同端口。

## 记录一段时间并导出 CSV

```bash
./dist/ubperf record --npu 0,1 --interval 2 --count 6 -o samples/series.json
./dist/ubperf report samples/series.json --html reports/series.html --csv reports/series.csv
```

HTML 时间轴和 CSV 包含全部六个窗口，终端只显示最后一个。长时间运行时先保存 JSON，结束后再导出，采集进程只需保留最新窗口。

## 对比两次实验

以下示例使用随仓库提供的两次 AIV 写入记录，一次写入 NPU 1，另一次均分给 NPU 1 和 NPU 2。

```bash
./dist/ubperf report examples/data/aiv/fanout.json \
  --compare examples/data/aiv/peer-write.json --html reports/compare.html
```

打开「实验对比」。A 是 `--compare` 指定的单目标记录，B 是双目标记录。对照 NPU 0 的 UB1 P7 和 P6 时，先核对采集范围。某个端口未采集时不能按零流量处理。
