# Mini CoAgent

Mini CoAgent 是一个 AI Systems 方向的小型系统实践项目，参考论文
**CoAgent: Concurrency Control for Multi-Agent Systems**。本项目不追求完整复现论文系统，
而是提炼其核心思想，做成一个可运行、可测试、可评测、可汇报的最小原型。

项目核心目标：

- 多个确定性脚本 Agent 并发执行；
- 共享状态包含两类资源：`KVStore` 和 `FileWorkspace`；
- 工具采用 ToolSmith 风格注册表，记录 read set、write set 和 undo payload；
- 使用预定义 `logical_order` 作为目标串行顺序；
- Agent 可以投机执行，不用全局锁串行化所有工具调用；
- 运行时通过资源版本检测 stale read；
- 对受影响写操作执行 undo，再按 logical order replay；
- 对比 `serial`、`uncontrolled`、`coagent` 三种运行模式。

## 目录结构

```text
mini_coagent/
  workspace.py          # 带版本号的 KVStore + FileWorkspace
  tools.py              # Tool、ToolCall、ToolResult、ToolRegistry、undo
  runtime.py            # SerialRuntime、UncontrolledRuntime、CoAgentRuntime
  agents.py             # 确定性脚本 Agent
  conflict.py           # 基于版本号的 stale-read 冲突检测
  replay.py             # saga-style undo 和 replay
  workloads.py          # 两个 demo workload
  metrics.py            # 评测结果汇总
  cli.py                # 命令行入口
tests/                  # pytest 测试
examples/               # 单独 workload 示例
scripts/bench.py        # 三种模式对比评测
scripts/generate_figures.py
report/                 # LaTeX 报告、图表、CSV 结果
```

## 设计概览

项目实现三种运行模式：

- `serial`：按 `logical_order` 完全串行执行，作为正确性参考。
- `uncontrolled`：多个 Agent 并发投机执行，写入立即生效，但不做冲突检测和修复。
- `coagent`：同样允许并发投机执行，但记录每次工具调用的 read/write footprint；当发现低顺序写入使高顺序调用读到旧版本时，执行 undo + replay，将最终状态修复到与 serial 等价。

论文中的真实 CoAgent 会借助 LLM 判断受影响计划并在线修复。本项目不接入真实 LLM API，而是使用确定性的“语义工具”表达可 replay 的意图。例如：

- `kv_compute_total(quantity_key, price_key, output_key)` 会根据当前 `price` 重新计算订单总价；
- `sync_readme_symbol(source_path, readme_path)` 会根据当前源码重新同步 README。

这样 replay 时不会重复写入旧值，而是重新读取修复后的共享状态。

## Workloads

### `kv_inventory`

- 初始状态：`inventory=3`、`price=100`、`order_total=0`。
- Agent B 的逻辑顺序更早，应该先把 `price` 更新为 `120`。
- Agent A 应该之后计算 `order_total = inventory * price = 360`。
- uncontrolled 模式会让 Agent A 先读到旧价格，得到错误结果 `300`。
- coagent 模式检测到 stale read 后 replay，最终恢复为 `360`。

### `file_refactor`

- 初始文件包含 `src/utils.py`、`src/app.py` 和 `README.md`。
- Agent A 应先把函数名 `calculate_total` 改成 `compute_total`。
- Agent B 应之后从 `src/utils.py` 同步 README。
- uncontrolled 模式可能让 README 记录旧函数名。
- coagent 模式通过 undo + replay 让 README 与 refactor 后的源码保持一致。

## 安装

推荐 Python 3.11+。

```bash
python -m pip install -r requirements.txt
```

## 运行测试

```bash
python -m pytest tests -q
```

期望输出：

```text
9 passed
```

## 运行评测

```bash
python scripts/bench.py
```

示例输出：

```text
workload       mode          elapsed_ms  final_state_hash  matches_serial  conflict_count  undo_count  replay_count  status
-------------  ------------  ----------  ----------------  --------------  --------------  ----------  ------------  ------
kv_inventory   serial        ...         264ac85f33e3f767  True            0               0           0             pass
kv_inventory   uncontrolled  ...         078c366c6f2e2ecf  False           0               0           0             pass
kv_inventory   coagent       ...         264ac85f33e3f767  True            1               1           1             pass
file_refactor  serial        ...         30361d011eef8d20  True            0               0           0             pass
file_refactor  uncontrolled  ...         65ac27aacd9c4182  False           0               0           0             pass
file_refactor  coagent       ...         30361d011eef8d20  True            1               1           1             pass
```

重点看三列：

- `matches_serial=False`：说明 uncontrolled 模式出现错误最终状态；
- `matches_serial=True`：说明 coagent 模式恢复到 serial 等价状态；
- `conflict_count / undo_count / replay_count`：说明 coagent 触发了冲突检测和修复。

保存 CSV：

```bash
python scripts/bench.py --csv report/results/bench_results.csv
```

## 生成图表和报告

生成科研图表：

```bash
python scripts/generate_figures.py
```

输出文件：

- `report/results/bench_results.csv`
- `report/figures/architecture.png`
- `report/figures/latency_by_mode.png`
- `report/figures/correctness_heatmap.png`
- `report/figures/repair_counts.png`

根目录的 `REPORT.pdf` 是已经编译好的两页提交报告。若本地安装了 TeXLive，可重新生成：

```bash
cd report
xelatex -interaction=nonstopmode mini_coagent_report.tex
xelatex -interaction=nonstopmode mini_coagent_report.tex
```

## 命令行示例

```bash
python -m mini_coagent.cli list
python -m mini_coagent.cli run --workload kv_inventory --mode coagent --show-state
python -m mini_coagent.cli run --workload file_refactor --mode uncontrolled
```

## Docker 复现

标准方式：

```bash
docker build -t mini-coagent .
docker run --rm mini-coagent
```

容器会自动运行：

```bash
python -m pytest tests -q
python scripts/bench.py
```

如果本地访问 Docker Hub 较慢，Dockerfile 支持临时替换基础镜像：

```bash
docker build --build-arg BASE_IMAGE=espressif/idf-rust:all_latest -t mini-coagent .
docker run --rm mini-coagent
```

这是本地调试便利选项。正式默认基础镜像仍为 `python:3.11-slim`。

## DevContainer

项目提供 `.devcontainer/devcontainer.json`。在 VS Code 中选择 **Reopen in Container** 即可进入统一环境。

## 建议阅读顺序

1. `workloads.py`：理解两个并发异常。
2. `runtime.py`：理解 serial、uncontrolled、coagent 三种模式。
3. `conflict.py`：理解 stale-read 检测。
4. `replay.py`：理解 undo + replay。
5. `tools.py`：理解 ToolSmith 风格工具注册和 undo payload。
