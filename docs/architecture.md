# 项目架构

[README](../README.md) · [命令参考](reference.md) · [实测记录](validation.md)

## 从采集到报告

```mermaid
flowchart LR
    A[CLI 或 Python API] --> B[Session]
    B --> C[采集端口和性能事件]
    C --> D[原始记录]
    D --> E[计算增量和速率]
    E --> F[匹配端口和流量]
    G[本机标定库] --> F
    F --> H[终端和 CSV]
    F --> I[离线 HTML]
    J[网页模板和脚本] --> I
```


命令行入口为 `ubperf.cli.main`。Python 调用方可从 `ubperf` 导入 `Session`、`Port`、`CaptureError`、`discover` 和 `discover_pmus`。保存原始数据和生成报告的接口见 [Python API](reference.md#python-api)。

| 目录或模块 | 职责 |
|---|---|
| `ubperf/collectors/` | `host.py`、`npu.py` 分别处理端口发现和命令构造。`backends.py` 统一解析计数并记录读取时间。`dcmi.py` 和 `pmu.py` 管理原生接口 |
| `ubperf/session.py` | 在负载前后采样，管理采集资源，生成 `ubperf/1` 原始记录 |
| `ubperf/collectors/acquisition.py` | 组织命令行负载、连续采样、实时显示和原始记录写入 |
| `include/ubperf.h`、`ubperf/collectors/phases.py` | C/C++ 发送阶段标记，采集器在完成快照后回复 |
| `ubperf/topology/` | 发现设备、校验清单、运行探测并标定端口对。`cache.py` 短期缓存端口状态，`store.py` 按机器保存清单和标定库 |
| `ubperf/analysis/` | 从快照计算增量、速率、采样质量和链路匹配，再按设备对归纳流量 |
| `ubperf/output/` | 写入原始 JSON、渲染终端、导出 CSV、生成单文件 HTML |
| `ubperf/web/` | 存放 HTML 模板、样式、场景状态及交互视图 |
| `native/`、`probes/` | 提供按需单独编译的原生采集接口和探测负载 |

离线回放从 `analysis.metrics.analyze` 开始。`analysis.paths.attach` 使用提供的标定库计算端口关联和疑似中转。两步都能在没有 Ascend 硬件的机器上运行。跨端口时间差来自真实的读取起止时间，不能由负载时长推算。

## 采样窗口

`stat` 和普通命令采集使用一个 `Session` 窗口。连续采集复用前一窗口的结束快照。`record --phases` 通过 Linux 本地套接字接收子进程的阶段标记，每个阶段使用独立的起止快照。子进程的标准输入输出保留给业务程序。

原始窗口可包含 `phase` 和 `workload`。`phase` 用于报告标题和 CSV。可选的 [workload 元数据](reference.md#为采样窗口添加负载信息)描述设备、方向、有效字节和应用计时。端口分流视图按单台设备和单个方向归纳流量，应用吞吐只使用程序提供的计时。

## 文件存放位置

| 位置 | 用途 |
|---|---|
| `ubperf/web/index.html` | 页面模板，生成报告时填入样式、脚本和数据 |
| `examples/report.html` | 唯一发布的示例报告，包含十个独立场景 |
| `examples/data/` | 示例和测试共用的实测 JSON。`topology.json` 是标定库，`duplex.json` 是 ACL 拷贝记录，`aiv/duplex.json` 是 AIV 双向负载记录 |
| `samples/` | 本地采集的 JSON，Git 忽略 |
| `reports/` | 本地生成的 HTML 和 CSV，Git 忽略 |

默认执行 `report` 会在输入文件旁生成 HTML。回放仓库样本时，显式指定输出路径可保持样本目录整洁。

```bash
mkdir -p reports
ubperf report examples/data/d2d-sync.json --topology examples/data/topology.json --html reports/d2d-sync.html
```

## 更新示例

真实记录和标定库存放在 `examples/data/`。在 `examples/generate.py` 的 `SCENES` 中指定单窗口记录、标题和初始视图。生成脚本将 `nds.json` 的读、写窗口分别展示为两个场景，并从 `urma/` 读取单口和双口的四份读写记录。独立场景通过 `scene` 指定首次打开时的视图。切换场景时保留当前视图，目标场景不支持时才回到默认视图。连续采样窗口不设置该字段。旧记录的计数展示逻辑保留在 `web/app.js`。

修改示例数据或网页资源后，在仓库根目录执行以下命令。CI 会重新生成报告并检查是否与仓库中的版本一致。

```bash
python3 examples/generate.py
python3 -m unittest discover -s tests
node tests/dashboard.cjs
```

浏览器测试需要 Node.js、playwright-core 和 Chromium，详见[回归测试](validation/performance.md#回归测试)。

## 打包

`python3 build.py` 递归收集 Python 模块和网页资源，生成 `dist/ubperf`，并将 C/C++ 头文件复制到 `dist/include/ubperf.h`。`python3 -m pip install .` 根据 `pyproject.toml` 安装相同的包和命令。新增网页资源类型时同步更新两处文件规则，并在 `output/html.py` 中内联资源。生成的报告无需网络或本地服务器。
