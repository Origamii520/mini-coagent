# Mini CoAgent Submission Checklist

## Required Files

- `mini_coagent/`: source code for Workspace, ToolRegistry, Runtime, conflict detection, replay, workloads, and CLI.
- `tests/`: pytest test suite.
- `scripts/bench.py`: one-command benchmark for serial, uncontrolled, and coagent modes.
- `scripts/generate_figures.py`: reproducible figure generation.
- `README.md`: setup, run, test, benchmark, and output explanation.
- `REPORT.md`: Markdown technical report.
- `REPORT.pdf`: compiled PDF technical report.
- `LLM_USAGE.md`: required LLM usage statement.
- `Dockerfile`: reproducible Linux environment.
- `.devcontainer/devcontainer.json`: VS Code DevContainer environment.
- `report/figures/`: generated scientific figures.
- `report/results/bench_results.csv`: benchmark result table.

## Verified Acceptance Criteria

- `python -m pytest tests -q` passes.
- `python scripts/bench.py` prints the three-mode comparison table.
- `uncontrolled` has `matches_serial=False` on both included workloads.
- `coagent` has `matches_serial=True` on all included workloads.
- CoAgent rows report nonzero conflict, undo, and replay counts.
- Dockerfile and DevContainer are present.

## Suggested Submission

Submit the whole `mini-coagent` directory or `mini-coagent-submission.zip`.
Keep `REPORT.pdf`, `README.md`, and `LLM_USAGE.md` at the project root so the
reviewer can inspect the project quickly.
