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

下载 [report.html](examples/report.html)，用浏览器打开。右上角可切换三个独立场景。

| 场景 | 观测结果 |
|---|---|
| AIV 双目标直发 | NPU 0 向 NPU 1、2 各写入 512 MiB。每条链路的 TX 为 560 MiB，包含封装等额外流量。 |
| D2D 多卡分流 | `aclrtMemcpyAsync`，128 MiB × 32。NPU 0 到 NPU 1 匹配到 1 组已标定连接和 6 组疑似中转。 |
| 疑似 Host 中转 | `aclrtMemcpy`，128 MiB × 16。CPU 1 的两个端口分别接收和发送相近的流量。 |

后两个场景缺少端口读取时间戳，只显示计数。端口计数无法确认实际转发路径或数据是否写入 Host DRAM。
