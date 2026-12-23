# A5 实测记录

[README](../README.md) · [指标说明](metrics.md) · [端口标定](topology.md)

| 记录 | 内容 |
|---|---|
| [机型与端口标定](validation/hardware.md) | Pod 与 Server 的设备清单、端口配对、待测连接 |
| [传输实验](validation/transfers.md) | AIV、URMA 单双口、NDS、D2D、PCIe 与 SLLC |
| [采集开销与回归测试](validation/performance.md) | DCMI、快照跨度、并行调度、C++ 作用域验证 |

## 主要结果

- [端口配对](validation/hardware.md#端口配对)覆盖 28 对卡间连接和 8 对 Host 与 NPU 的连接。每对都用 512 MiB 和 1 GiB 两档传输校验过。
- [卡间拷贝复测](validation/transfers.md#d2d-拷贝复测)中，异步拷贝在七组端口上分流。同步拷贝时，CPU 1 的两个端口分别接收和发送约 2.1 GiB。两次实验都通过了目标缓冲区校验。
- [采集开销](validation/performance.md#采集开销)随读取方式和采集范围变化。全量读取时，命令行后端和 DCMI 的快照跨度中位数分别为 9.45 秒和 1.02 秒。仅采两个已标定端口时，DCMI 的中位数为 49.3 毫秒。

以上数据来自 A5-08 Server。换用其他驱动、固件或负载时，端口分布和采集耗时都可能变化。
