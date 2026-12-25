# ubperf

ubperf 用于分析 Ascend 950 上的 UB 互连流量。运行一次 Host 与 NPU 之间的拷贝，或两张 NPU 之间的传输，就能在报告里查看哪些端口参与了收发、各端口分担了多少流量，以及是否记录到 URMA 或 UBMEM 报文。

[示例报告](examples/report.html) · [快速开始](#快速开始) · [使用指南](docs/usage.md) · [命令参考](docs/reference.md) · [English summary](#english-summary)

可以直接监测已有任务，也可以用 `ubperf record` 启动测试程序。排查带宽变化时，用 `ubperf compare` 对比多轮采集的端口速率、控制报文和硬件计数。端口计数包含同一时段的其他流量，不能单独证明数据经过了哪台中间设备。

## 快速开始

在 A5 主机上进入仓库根目录，使用 Python 3.8 或更高版本。把 `./benchmark` 换成要测的程序。

```bash
python3 build.py
export PATH="$PWD/dist:$PATH"
ubperf record --npu 0 -- ./benchmark
```

首次采集无需提前检查拓扑。已有[本机标定库](docs/topology.md#本机拓扑缓存)时，换目录运行也会自动加载。

打开终端打印的 `samples/run-…/trace.html`。同目录的 `trace.json` 可以回放。若采集失败，用 `ubperf doctor --source npu` 检查访问权限。

| 任务 | 命令 |
|---|---|
| 启动程序并生成报告 | `ubperf record --npu 0 -- ./benchmark` |
| 观察已运行的任务 5 秒 | `ubperf stat --npu 0 --duration 5` |
| 持续刷新终端 | `ubperf top --npu 0` |
| 连续记录 10 个窗口 | `ubperf record --npu 0 --count 10 -o run.json` |
| 采集内存控制器读写事件 | `ubperf stat --ddrc --duration 5` |
| [对比多次实验](docs/usage.md#多场景对比) | `ubperf compare a.json b.json -o compare.html` |
| 离线回放 | `ubperf report run.json` |

要区分读取、写入和校验，见 [C/C++ 分阶段采样](docs/integration.md)。核对 CPU 与 NPU 的流量时，需要[同时采集两端](docs/usage.md#同时观察-cpu-和-npu)并加载[本机标定库](docs/topology.md)。

## 报告示例

下载 [report.html](examples/report.html) 后可直接用浏览器打开，无需连接 A5 主机。切换场景会保留当前视图。在右上角选择 **D2D 多卡分流**，点击 **流量拓扑**，查看一次从 NPU 0 到 NPU 1 的异步拷贝。

![NPU 0 的七个端口各发送约 603 MiB，NPU 1 的七个端口分别收到相近的流量](docs/images/d2d.png)

这次拷贝调用了 32 次 `aclrtMemcpyAsync`，每次传输 128 MiB。图中左侧是 NPU 0 的发送量（TX），右侧是 NPU 1 的接收量（RX）。两端各计入约 4,220 MiB。七个发送端口都记录到了 URMA 报文。切换到 AIV 双目标直发，可看到 UBMEM 报文。详见[协议计数](docs/metrics.md#urma-和-ubmem)。

- **第一行**的两个 P7 是已标定的端口对。
- **其余六行**中，NPU 2–7 各有一组收发量与两端匹配。虚线框表示可能经过的设备，仅凭计数无法确定实际转发路径。

切换到 **D2D 同步拷贝**，可以看到 CPU 1 的 P7 接收了约 2,115 MiB，P5 发送了约 2,110 MiB。点击两颗 CPU 之间的 HCCS，查看[跨 CPU 读取标定](docs/topology.md#跨-cpu-读取标定)。要比较两次实验的条件和结果，见[卡间拷贝复测](docs/validation/transfers.md#d2d-拷贝复测)。

选择 **NDS 异步读** 或 **NDS 异步写**，在流量拓扑中查看经过 Host 缓冲区的读写方向。切换到物理拓扑，可对照 Server 上 nvme3 的 PCIe 事件和 NPU 0 的 UB 端口流量。详见 [NDS 异步读写](docs/validation/transfers.md#nds-异步读写)。

选择 **AIV URMA 读 Host · 双口**，打开 **端口分流**，可以看到两个端口分别接收了 50.01% 和 49.99% 的业务流量。打开 **实验对比**，选单口读作为参考，比较两次传输的应用吞吐和端口分布。详见[单口与双口对比](docs/validation/transfers.md#aiv-urma-单口与双口对比)。

## 文档

| 主题 | 内容 |
|---|---|
| [使用指南](docs/usage.md) | 监测运行中的任务、跟踪一次拷贝、导出 CSV、对比实验 |
| [C/C++ 接入](docs/integration.md) | 编译示例、标记采样范围、处理超时和异常退出 |
| [命令参考](docs/reference.md) | 数据源、端口选择、采样参数、权限和 Python API |
| [指标说明](docs/metrics.md) | 端口计数与有效载荷的差别、速率计算、采样误差 |
| [拓扑与端口标定](docs/topology.md) | 查看设备连接和网卡归属、标定 UB 端口、补测缺失的连接 |
| [常见问题](docs/faq.md) | 排查权限错误、拓扑缺失和两端计数偏差 |
| [实测记录](docs/validation.md) | A5 八卡环境下的传输实验与采集开销 |
| [项目架构](docs/architecture.md) | 模块职责、数据流、打包和示例报告生成 |

## English summary

ubperf measures UB traffic between a host and Ascend 950 NPUs and between pairs of NPUs. It shows how traffic is distributed across ports and reports URMA and UBMEM packet counts when the driver exposes them. On supported Linux AArch64 hosts, it can also collect PCIe, SLLC, HHA and DDRC events.

Run `ubperf record --npu 0 -- ./benchmark` to capture a workload, or open the [sample report](examples/report.html) in a browser. Use `ubperf compare a.json b.json` to compare runs offline with Python 3.8 or later. Offline analysis requires no Ascend hardware or drivers.

## License

[MIT](LICENSE) · Copyright (c) 2026 xwcai98
