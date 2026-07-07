from __future__ import annotations

import asyncio
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import matplotlib.pyplot as plt
from matplotlib.colors import ListedColormap
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

from scripts.bench import HEADERS, collect_summaries


FIG_DIR = ROOT / "report" / "figures"
RESULT_DIR = ROOT / "report" / "results"
MODE_ORDER = ["serial", "uncontrolled", "coagent"]
MODE_COLORS = {
    "serial": "#4267AC",
    "uncontrolled": "#E76F51",
    "coagent": "#2A9D8F",
}


def _style() -> None:
    plt.rcParams.update(
        {
            "figure.dpi": 160,
            "savefig.dpi": 240,
            "font.size": 10,
            "axes.titlesize": 12,
            "axes.labelsize": 10,
            "legend.fontsize": 9,
            "axes.facecolor": "#FAFBFC",
            "figure.facecolor": "white",
            "grid.color": "#D7DEE8",
            "grid.linestyle": "--",
            "grid.linewidth": 0.7,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )
    try:
        plt.style.use("seaborn-v0_8-whitegrid")
    except OSError:
        plt.style.use("default")


def write_results_csv(rows) -> Path:
    RESULT_DIR.mkdir(parents=True, exist_ok=True)
    path = RESULT_DIR / "bench_results.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(HEADERS)
        for row in rows:
            writer.writerow(row.as_row())
    return path


def plot_latency(rows) -> Path:
    workloads = sorted({row.workload for row in rows})
    width = 0.24
    x = list(range(len(workloads)))
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    for offset, mode in enumerate(MODE_ORDER):
        values = [
            next(row.elapsed_ms for row in rows if row.workload == workload and row.mode == mode)
            for workload in workloads
        ]
        positions = [pos + (offset - 1) * width for pos in x]
        bars = ax.bar(
            positions,
            values,
            width=width,
            label=mode,
            color=MODE_COLORS[mode],
            edgecolor="#233142",
            linewidth=0.6,
        )
        ax.bar_label(bars, fmt="%.1f", padding=2, fontsize=8)
    ax.set_xticks(x, workloads)
    ax.set_ylabel("Elapsed time (ms)")
    ax.set_title("Execution Time by Runtime Mode")
    ax.legend(ncols=3, loc="upper left", frameon=True)
    ax.grid(axis="y", alpha=0.85)
    ax.margins(y=0.18)
    path = FIG_DIR / "latency_by_mode.png"
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_correctness_heatmap(rows) -> Path:
    workloads = sorted({row.workload for row in rows})
    values = []
    labels = []
    for workload in workloads:
        row_values = []
        row_labels = []
        for mode in MODE_ORDER:
            row = next(r for r in rows if r.workload == workload and r.mode == mode)
            ok = bool(row.matches_serial)
            row_values.append(1 if ok else 0)
            row_labels.append("match" if ok else "diverge")
        values.append(row_values)
        labels.append(row_labels)

    fig, ax = plt.subplots(figsize=(7.0, 2.7))
    cmap = ListedColormap(["#B11226", "#006D3C"])
    ax.imshow(values, cmap=cmap, vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(range(len(MODE_ORDER)), MODE_ORDER)
    ax.set_yticks(range(len(workloads)), workloads)
    ax.set_title("Final State Equivalence to Serial Reference")
    ax.set_xticks([i - 0.5 for i in range(1, len(MODE_ORDER))], minor=True)
    ax.set_yticks([i - 0.5 for i in range(1, len(workloads))], minor=True)
    ax.grid(which="minor", color="white", linestyle="-", linewidth=1.2)
    ax.tick_params(which="minor", bottom=False, left=False)
    for y, row in enumerate(labels):
        for x, text in enumerate(row):
            ax.text(x, y, text, ha="center", va="center", color="white", weight="bold")
    for spine in ax.spines.values():
        spine.set_visible(True)
        spine.set_linewidth(0.8)
        spine.set_edgecolor("#444444")
    path = FIG_DIR / "correctness_heatmap.png"
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_repair_counts(rows) -> Path:
    coagent_rows = [row for row in rows if row.mode == "coagent"]
    workloads = [row.workload for row in coagent_rows]
    metrics = ["conflict_count", "undo_count", "replay_count"]
    colors = ["#8E6C8A", "#E76F51", "#2A9D8F"]
    width = 0.22
    x = list(range(len(workloads)))

    fig, ax = plt.subplots(figsize=(7.0, 3.4))
    for offset, metric in enumerate(metrics):
        values = [getattr(row, metric) for row in coagent_rows]
        positions = [pos + (offset - 1) * width for pos in x]
        bars = ax.bar(
            positions,
            values,
            width=width,
            label=metric.replace("_", " "),
            color=colors[offset],
            edgecolor="#2F2F2F",
            linewidth=0.6,
        )
        ax.bar_label(bars, padding=3, fontsize=8)
    ax.set_xticks(x, workloads)
    ax.set_ylabel("Count")
    ax.set_title("CoAgent Repair Activity")
    ax.set_ylim(0, max(2, max(row.conflict_count for row in coagent_rows) + 1.2))
    ax.grid(axis="y", alpha=0.85)
    ax.legend(ncols=3, loc="upper left", frameon=True)
    path = FIG_DIR / "repair_counts.png"
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


def plot_architecture() -> Path:
    fig, ax = plt.subplots(figsize=(8.0, 4.4))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6)
    ax.axis("off")
    boxes = [
        ("Scripted\nAgents", 0.5, 3.7, 1.7, 1.0, "#D8E8FF"),
        ("Runtime\nserial\nuncontrolled\ncoagent", 3.0, 3.65, 2.2, 1.2, "#DDF1E8"),
        ("ToolRegistry\nforward + inverse", 6.0, 3.7, 2.0, 1.0, "#FFE4C7"),
        ("Versioned Workspace\nKVStore + FileWorkspace", 3.2, 1.5, 3.8, 1.1, "#F8D6E3"),
        ("Conflict Detector\nread/write versions", 0.7, 1.5, 2.0, 1.1, "#E5DCF5"),
        ("Undo + Replay\nsaga repair", 7.5, 1.5, 1.9, 1.1, "#CDEDEA"),
    ]
    for text, x, y, w, h, color in boxes:
        patch = FancyBboxPatch(
            (x, y),
            w,
            h,
            boxstyle="round,pad=0.04,rounding_size=0.08",
            fc=color,
            ec="#233142",
            lw=1.1,
        )
        ax.add_patch(patch)
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", weight="bold")

    arrows = [
        ((2.2, 4.25), (3.0, 4.25)),
        ((5.2, 4.25), (6.0, 4.25)),
        ((7.0, 3.7), (6.0, 2.6)),
        ((5.1, 3.7), (5.1, 2.6)),
        ((3.2, 2.1), (2.7, 2.1)),
        ((7.0, 2.1), (7.5, 2.1)),
        ((8.4, 2.6), (7.4, 3.7)),
    ]
    for start, end in arrows:
        ax.add_patch(
            FancyArrowPatch(
                start,
                end,
                arrowstyle="-|>",
                mutation_scale=13,
                linewidth=1.2,
                color="#233142",
            )
        )
    ax.text(
        5,
        5.45,
        "Mini CoAgent Control Path",
        ha="center",
        va="center",
        fontsize=14,
        weight="bold",
    )
    path = FIG_DIR / "architecture.png"
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path


async def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    _style()
    rows = await collect_summaries()
    csv_path = write_results_csv(rows)
    paths = [
        plot_architecture(),
        plot_latency(rows),
        plot_correctness_heatmap(rows),
        plot_repair_counts(rows),
    ]
    print(f"wrote CSV: {csv_path}")
    for path in paths:
        print(f"wrote figure: {path}")


if __name__ == "__main__":
    asyncio.run(main())
