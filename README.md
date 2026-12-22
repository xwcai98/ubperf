# ubperf

Ascend 950DT 互连流量分析工具。采集 CPU / NPU 的 UB 端口、PCIe 和 SLLC 计数器，生成离线拓扑图、HTML 报告和 CSV。

[物理拓扑](examples/physical.html) · [流量拓扑](examples/aiv/fanout.html#physical) · [AIV 六场景](examples/aiv/index.html) · [命令参考](docs/reference.md) · [端口标定](docs/topology.md) · [实测记录](VALIDATION.md)

![CPU 与 NPU 端口拓扑](examples/physical.png)

## 快速开始

Python 3.8+。在仓库根目录运行，浏览器打开 `report.html`。

```bash
python3 build.py
./dist/ubperf report examples/aiv/fanout.json --topology examples/topology.json --html report.html
```

## A5 实机

```bash
./dist/ubperf doctor --source npu
./dist/ubperf stat --npu 0 --duration 5 -o run.json
./dist/ubperf report run.json
```

默认生成 `run.html`。在线采集使用目标机的工具和驱动。示例标定库仅供离线回放。
