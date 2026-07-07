# Mini CoAgent 技术报告

**作者：Zhang Xiuqi，东北大学 / Northeastern University**

## 背景与目标

现代 LLM Agent 系统常把复杂任务拆分给多个子 Agent 并发完成。CoAgent 论文指出，当这些 Agent 同时读写同一个代码仓库、集群对象、数据库行或协作文档时，系统会遇到典型的并发控制问题：完全串行执行正确但慢；没有控制的并发执行很快，但可能让后序 Agent 基于旧状态继续行动，产生最终状态错误。

Mini CoAgent 的目标不是完整复现论文系统，而是提炼论文中的核心系统思想，做成一个可运行、可测试、可评测、可汇报的小型原型：多个确定性脚本 Agent 并发读写共享工作区，运行时记录每次工具调用的 read set、write set、资源版本和 undo payload；当检测到违反预定义串行顺序的 stale read 冲突时，撤销受影响写入，再按 logical order 重放，最终恢复到与串行参考一致的状态。

## 简化后的 CoAgent 思想

原论文中的 CoAgent 采用固定的 multi-agent serialization order，并允许 Agent speculative execution。工具写入可以先落地；一旦发现低顺序 Agent 的写入影响了高顺序 Agent 之前读到的状态，就由运行时定位受影响轨迹，并结合工具 inverse 执行补偿与修复。

本项目做了三点简化：

1. 不接入真实 LLM API，Agent 使用 deterministic scripted agents，保证实验可复现。
2. 不复现完整在线通知协议，而是在并发执行结束后的 quiescence 阶段集中检测和修复。
3. 不要求通用语义推理，而是通过 ToolSmith 风格工具注册表显式声明 read/write footprint 与 inverse/undo。

这些简化保留了作业最关注的系统机制：投机并发、版本化读写、冲突检测、undo 和 replay。

## 系统架构

项目包含五个核心模块：

- `Workspace`：维护两类共享状态，分别是 `KVStore` 和 `FileWorkspace`。资源统一命名为 `kv:key` 或 `file:path`，每个资源都有单调递增版本号。
- `ToolRegistry`：注册工具的 forward、inverse/undo、read set 和 write set 逻辑，对应论文中 ToolSmith 的思想。
- `Runtime`：实现 `serial`、`uncontrolled` 和 `coagent` 三种执行模式。
- `Conflict Detector`：根据 ToolCall 中记录的读版本和写集合检测 stale read。
- `Replay Engine`：对受影响写操作逆序 undo，再按 logical order replay 原始语义工具调用。

每次 `ToolCall` 都记录 `call_id`、`agent_id`、`logical_order`、`tool_name`、`args`、`read_set`、`write_set`、`undo_payload`、`before_snapshot`、`after_snapshot`、`status` 和耗时信息。写工具执行前保存旧值和旧版本；undo 时恢复旧值，但仍递增当前版本，使系统历史保持可审计。

## 冲突检测与 Undo/Replay

设一个 logical order 更小的调用写了资源 `R`，并把版本从 `v1` 改为 `v2`。若 logical order 更大的调用此前读到的仍是 `v1`，则说明该调用基于旧前提继续执行，发生读写冲突。运行时将该 stale reader 加入 affected set，并继续传播到依赖它写集合的后续调用。

修复分为两步：

1. 按完成时间逆序 undo affected writes，模拟 saga-style compensation。
2. 按 logical order replay affected calls，重新执行原始工具语义。

Replay 不是简单地把旧值再写一遍，而是重新执行工具。例如 `kv_compute_total(quantity, price, output)` 会重新读取当前价格并计算订单总价；`sync_readme_symbol(source, readme)` 会重新读取 refactor 后的源码符号并同步 README。这一点保证了 replay 能表达 Agent 工具调用的语义意图。

## 工作负载与评测

项目包含两个 demo workload：

- `kv_inventory`：Agent B 的逻辑顺序更早，应先把 `price` 从 100 更新为 120；Agent A 随后应计算 `order_total = inventory * price = 360`。无控制并发会让 Agent A 先读到旧价格，最终得到错误总价。
- `file_refactor`：Agent A 应先把函数名 `calculate_total` 改成 `compute_total`；Agent B 再从源码同步 README。无控制并发会让 README 保留旧符号，形成跨文件不一致。

评测脚本 `scripts/bench.py` 对比三种模式：

| mode | 含义 | 预期 |
| --- | --- | --- |
| `serial` | 按 `logical_order` 完全串行 | 正确性基准 |
| `uncontrolled` | Agent 并发执行，不做控制 | 至少一个 workload 偏离 serial |
| `coagent` | 并发执行 + 冲突检测 + undo/replay | 所有 workload 匹配 serial |

当前测试结果中，`uncontrolled` 在两个 workload 上均 `matches_serial=False`；`coagent` 在两个 workload 上均 `matches_serial=True`，并分别记录到 1 次 conflict、1 次 undo 和 1 次 replay。这说明原型达到了“并发投机执行，同时最终状态等价于预定义串行顺序”的目标。

## 复现方式

本地测试：

```bash
python -m pytest tests -q
```

本地评测：

```bash
python scripts/bench.py
```

Docker 复现：

```bash
docker build -t mini-coagent .
docker run --rm mini-coagent
```

如果 Docker Hub 基础镜像拉取失败，也可以使用本地已有的 Python 3.11 镜像：

```bash
docker build --build-arg BASE_IMAGE=espressif/idf-rust:all_latest -t mini-coagent-check .
docker run --rm mini-coagent-check
```

## 局限与改进

当前版本在 quiescence 阶段集中修复，而不是像论文那样在线通知受影响 Agent 自修复；依赖传播基于资源 footprint，尚不能表达所有语义依赖；Workspace 是内存实现，还没有覆盖真实 shell、git、Kubernetes 或外部服务副作用。后续可以加入 SQLite 持久化日志、真实代码仓库 workload、在线 repair notification、非幂等 RMW 工具处理，以及 replay 后自动运行测试的闭环。

## LLM 使用说明

项目整体思路、系统边界、运行时抽象、工作负载设计和评测标准由作者基于作业要求与论文理解确定。LLM 只在少量辅助环节使用，包括概念核对、文档润色、候选代码片段建议和调试检查。最终代码、测试结论、图表解释和报告表述均经过人工审查。更完整说明见 `LLM_USAGE.md`。

## References

[1] H. Lyu, D. Zhang, M. Wu, X. Wei, and H. Chen, “CoAgent: Concurrency Control for Multi-Agent Systems,” arXiv:2606.15376, 2026.

[2] H. T. Kung and J. T. Robinson, “On optimistic methods for concurrency control,” ACM Transactions on Database Systems, 1981.

[3] H. Garcia-Molina and K. Salem, “Sagas,” Proceedings of ACM SIGMOD, 1987.
