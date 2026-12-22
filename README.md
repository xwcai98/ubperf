# ubperf

采集 Ascend 950DT 的 CPU 和 NPU 互连端口计数，以及 PCIe、SLLC 性能事件。支持终端监测、JSON 记录、CSV 导出和离线 HTML 报告。

[示例报告](examples/report.html) · [命令与指标](docs/reference.md) · [UB 端口标定](docs/topology.md) · [实测数据](VALIDATION.md)

## 采集

需要 Python 3.8+。在 A5 主机上采集 NPU 0 的 5 秒流量。

```bash
python3 build.py
./dist/ubperf doctor --source npu
./dist/ubperf stat --npu 0 --duration 5 -o run.json
./dist/ubperf report run.json
```

用浏览器打开 `run.html`。采集 CPU 端口需要 `ubctl` 权限。显示 CPU 与 NPU 的连接需要[本机标定库](docs/topology.md)。

## 离线查看

下载 [report.html](examples/report.html) 后用浏览器打开。示例中，NPU 0 向 NPU 1 和 NPU 2 各写入 512 MiB。每条链路的发送计数为 560 MiB，包含应用数据以外的流量。

物理拓扑显示设备和端口连接。流量拓扑按源设备和目标设备汇总收发量，点击设备可返回物理拓扑。
