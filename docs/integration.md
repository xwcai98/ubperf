# C/C++ 分阶段采样

只想测整个程序时，直接用 `ubperf record --npu 0 -- ./benchmark`。如果初始化、校验也会产生流量，可以在程序中标出需要测量的代码段，运行时加 `--phases`。

## 先跑示例

在仓库根目录执行。需要 Linux、Python 3.8+ 和支持 C++11 的编译器。示例只依赖 [ubperf.h](../include/ubperf.h)，无需额外链接库。

```bash
python3 build.py
export PATH="$PWD/dist:$PATH"
c++ -std=c++11 -Idist/include examples/cpp/phases.cpp -o dist/phases
./dist/phases
```

单独运行时会打印 `Completed Read and Write`。在有 NPU 的机器上，执行以下命令采集两个阶段。

```bash
ubperf record --phases --npu 0 -- ./dist/phases
```

打开终端打印的 HTML，切换到「1 · Read」或「2 · Write」。[示例程序](../examples/cpp/phases.cpp)用两次等待演示标记顺序，不产生设备拷贝。接入实际负载时，把等待换成请求提交和完成同步。

使用 `pip install .` 安装后，头文件通常在安装前缀的 `include/ubperf.h`。虚拟环境中可用 `-I"$VIRTUAL_ENV/include"`。也可以直接把源码仓库的 `include/` 加到项目头文件搜索路径。

## C++ 作用域

下面展示异步读写的标记位置。提交、等待和校验函数由业务程序提供。

```cpp
#include <ubperf.h>

int benchmark() {
    prepare_buffers();
    {
        ubperf::Scope read("NDS Read");
        if (read.error()) return 1;
        submit_reads();
        wait_for_reads();
    }
    verify_reads();
    {
        ubperf::Scope write("NDS Write");
        if (write.error()) return 1;
        submit_writes();
        wait_for_writes();
    }
    return verify_writes();
}
```

构造函数等待初始快照，析构函数等待结束快照。提前返回和异常展开都会执行析构。异步请求要在作用域内等到完成。进入第一个作用域前，也要等初始化请求结束。

| 接口 | 行为 |
|---|---|
| `ubperf_enabled()` | 非零表示进程收到了采样通道配置 |
| `scope.active()` | 初始快照成功且尚未结束时返回 true |
| `scope.error()` | 返回错误码，0 表示没有错误。未启用采样时也返回 0 |
| `scope.finish()` | 提前结束并返回错误码。重复调用不会再次采样。需要检查结束状态时使用 |

构造、析构和 `finish()` 不抛异常，保留调用方的 `errno`。通信失败会向标准错误输出原因。需要让业务程序感知结束失败时，在离开作用域前检查 `finish()` 的返回值。

## C 接口

```c
#include <ubperf.h>

int measured_read(int (*read_and_wait)(void)) {
    if (ubperf_begin("Read") != 0) return -1;
    int rc = read_and_wait();
    int end_rc = ubperf_end();
    return rc != 0 ? rc : end_rc;
}
```

开始和结束成功时返回 0，失败时返回 -1 并设置 `errno`。开始成功后，即使请求失败也要结束采样。没有采集器时，正常的起止调用直接返回 0。

## 边界与故障处理

- 一个进程内由一个线程顺序标记，不支持嵌套或并行交叠。名称使用 1–255 字节可打印 UTF-8 文本，不能全为空白。
- 默认每次等待快照确认最多 60 秒。编译时可用 `-DUBPERF_TIMEOUT_MS=120000` 改为 120 秒。超时关闭采样通道，错误码为 `ETIMEDOUT`。这个限制不约束两次标记之间的业务耗时。
- 每个阶段单独读取两次快照。JSON 和 CSV 的 `phase` 字段保存名称。HTML 用序号区分同名阶段。窗口时间包含进程间通知开销，不能代替设备计时。
- 采集失败或标记顺序错误时，采集器会停止本次启动的子进程。已有完整阶段会写入 JSON，可用 `ubperf report` 回放。没有完整阶段时不生成报告。
