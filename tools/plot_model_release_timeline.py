#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from build_release_date_index import write_dates


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INDEX = ROOT / "docs/data/direct_qa/index.json"
DEFAULT_DATES = ROOT / "docs/data/direct_qa/model_release_dates.csv"
DEFAULT_DATE_JSON = ROOT / "docs/data/direct_qa/model_release_dates.json"
DEFAULT_OPEN_WEIGHTS = ROOT / "docs/data/direct_qa/open_weights.json"
DEFAULT_OUTPUT = ROOT / "docs/assets/direct_qa_score_vs_release_date.png"

PROVIDER_STYLE = {
    "anthropic": ("Anthropic", "#D97757"),
    "openai": ("OpenAI", "#10A37F"),
    "google": ("Google", "#4285F4"),
    "alibaba": ("Qwen", "#FF6A00"),
    "qwen": ("Qwen", "#6C5CE7"),
    "xai": ("xAI", "#000000"),
    "bytedance": ("ByteDance", "#325AB4"),
    "zhipu": ("Zhipu AI", "#000000"),
    "xiaomi": ("Xiaomi", "#FF6700"),
    "moonshot": ("Moonshot", "#7C5CC4"),
    "thinkingmachines": ("Thinking Machines", "#D946EF"),
    "stepfun": ("StepFun", "#4F46E5"),
    "minimax": ("MiniMax", "#E01878"),
    "meta": ("Meta", "#0668E1"),
    "deepseek": ("DeepSeek", "#4D6BFE"),
    "mistral": ("Mistral", "#FF7000"),
    "nvidia": ("NVIDIA", "#76B900"),
    "amazon": ("Amazon", "#FF9900"),
    "tencent": ("Tencent", "#0052D9"),
}

LABEL_OFFSETS = {
    "claude_sonnet_46": (-8, 8),
    "claude_fable_5": (-8, 8),
    "claude_opus_48": (-8, -13),
    "gemini_31": (-8, 30),
    "gemini_35_flash": (-8, 13),
    "gemini_25_flash_lite": (8, -15),
    "gemma_4_31b_it": (-8, -12),
    "claude_haiku_45": (8, 18),
    "doubao_seed_21_pro": (-8, 14),
    "gpt_54_mini": (8, -10),
    "gpt_55": (-8, 4),
    "llama_4_maverick": (-8, 0),
    "minimax_m3": (8, 12),
    "qwen_37_plus": (-8, 14),
    "qwen3_vl_235b_a22b_instruct": (8, 18),
}

# Recent models are labelled in a column right of the plot, stacked in score order.
RECENT_LABEL_KEYS = {
    "claude_opus_55", "claude_opus_5_high", "gpt_6_astra", "gpt_6_sol", "claude_opus_5_xhigh", "muse_spark_12",
    "claude_opus_5", "claude_opus_5_medium", "qwen_38_max", "gemini_36_flash", "gemini_37_flash",
    "gpt_56", "gpt_56_terra", "grok_45", "grok_46", "gpt_56_luna", "qwen_37_flash", "kimi_k3",
    "inkling_small", "inkling", "claude_fable_51", "qwen_38_27b", "deepseek_v41_flash",
}
RECENT_LABEL_TOP = 101.5
LABEL_LINE_HEIGHT = 2.5  # score-axis units per text line


def recent_label_positions(rows: list[dict[str, object]]) -> dict[str, float]:
    """Stack the right-hand labels from the top in score order so leader lines never cross."""
    recent = sorted((r for r in rows if r["model_key"] in RECENT_LABEL_KEYS), key=lambda r: -float(r["score"]))
    positions: dict[str, float] = {}
    y, prev_half = RECENT_LABEL_TOP, 0.0
    for row in recent:
        half = LABEL_LINE_HEIGHT * (str(row["label"]).count("\n") + 1) / 2
        y -= prev_half + half if positions else 0.0
        positions[str(row["model_key"])] = y
        prev_half = half
    return positions


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Plot active Direct QA score against model release date."
    )
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--dates", type=Path, default=DEFAULT_DATES)
    parser.add_argument("--date-json", type=Path, default=DEFAULT_DATE_JSON)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def load_rows(index_path: Path, dates_path: Path) -> list[dict[str, object]]:
    index = json.loads(index_path.read_text())
    models = {model["model_key"]: model for model in index["models"]}
    with dates_path.open(newline="") as handle:
        date_rows = list(csv.DictReader(handle))

    date_keys = [row["model_key"] for row in date_rows]
    if len(date_keys) != len(set(date_keys)):
        duplicates = sorted(key for key, count in Counter(date_keys).items() if count > 1)
        raise ValueError(f"Duplicate model keys in release-date table: {duplicates}")
    missing = set(models) - set(date_keys)
    extra = set(date_keys) - set(models)
    if missing or extra:
        raise ValueError(
            "Release-date coverage mismatch: "
            f"missing={sorted(missing)}, extra={sorted(extra)}"
        )

    rows: list[dict[str, object]] = []
    name_counts = Counter(model["display_name"] for model in models.values())
    for release in date_rows:
        model = models[release["model_key"]]
        if release["display_name"] != model["display_name"]:
            raise ValueError(
                f"Display-name mismatch for {release['model_key']}: "
                f"{release['display_name']!r} != {model['display_name']!r}"
            )
        label = model["display_name"]
        if name_counts[label] > 1:
            label = f"{label}\nEffort: {model['thinking_effort']}"
        rows.append(
            {
                **release,
                "release_date": datetime.strptime(release["release_date"], "%Y-%m-%d").date(),
                "score": float(model["summary"]["scores"]["overall"]["active"]["score_percent"]),
                "label": label,
            }
        )
    return rows


def annotate(ax: plt.Axes, row: dict[str, object], recent_y: dict[str, float]) -> None:
    key = str(row["model_key"])
    if key in recent_y:
        ax.annotate(
            str(row["label"]),
            (row["release_date"], row["score"]),
            xytext=(1.018, recent_y[key]),
            textcoords=ax.get_yaxis_transform(),
            ha="left",
            va="center",
            fontsize=13.5,
            color="#111827",
            linespacing=1.05,
            arrowprops={"arrowstyle": "-", "color": "#9CA3AF", "lw": 0.6},
            bbox={"boxstyle": "square,pad=0.12", "fc": "white", "ec": "none", "alpha": 0.9},
            annotation_clip=False,
            clip_on=False,
            zorder=4,
        )
        return
    dx, dy = LABEL_OFFSETS.get(key, (7, 5))
    horizontal_alignment = "right" if dx < 0 else "left"
    ax.annotate(
        str(row["label"]),
        (row["release_date"], row["score"]),
        xytext=(dx, dy),
        textcoords="offset points",
        ha=horizontal_alignment,
        va="center",
        fontsize=13.5,
        color="#111827",
        linespacing=1.05,
        arrowprops={"arrowstyle": "-", "color": "#9CA3AF", "lw": 0.55},
        bbox={"boxstyle": "square,pad=0.12", "fc": "white", "ec": "none", "alpha": 0.88},
        annotation_clip=False,
        clip_on=False,
        zorder=4,
    )


def style_axis(ax: plt.Axes) -> None:
    ax.set_ylim(35, 97)
    ax.set_yticks(range(40, 101, 10))
    ax.grid(axis="y", color="#E5E7EB", linewidth=0.8)
    ax.grid(axis="x", color="#F0F2F5", linewidth=0.7)
    ax.tick_params(colors="#6B7280", labelsize=20)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#D1D5DB")
    ax.spines["bottom"].set_color("#D1D5DB")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))


def plot(rows: list[dict[str, object]], output: Path) -> None:
    recent_y = recent_label_positions(rows)
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "axes.titleweight": "bold",
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    })
    figure, ax = plt.subplots(
        figsize=(20, 15),
        dpi=180,
    )
    max_release = max(row["release_date"] for row in rows)
    timeline_end = max(date(2026, 10, 31), max_release + timedelta(days=20))
    ax.set_xlim(date(2024, 4, 15), timeline_end)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[3, 6, 9, 12]))
    style_axis(ax)

    best_by_date: dict[date, dict[str, object]] = {}
    for row in rows:
        release_date = row["release_date"]
        previous = best_by_date.get(release_date)
        if previous is None or row["score"] > previous["score"]:
            best_by_date[release_date] = row
    frontier = []
    running_best = float("-inf")
    for row in sorted(best_by_date.values(), key=lambda item: item["release_date"]):
        if row["score"] > running_best:
            frontier.append(row)
            running_best = float(row["score"])
    frontier_dates = [row["release_date"] for row in frontier] + [timeline_end]
    frontier_scores = [row["score"] for row in frontier] + [running_best]
    ax.step(
        frontier_dates,
        frontier_scores,
        where="post",
        color="#64748B",
        linewidth=2.0,
        linestyle=(0, (5, 4)),
        alpha=0.85,
        zorder=2,
    )

    open_weights = set(json.loads(DEFAULT_OPEN_WEIGHTS.read_text(encoding="utf-8"))) if DEFAULT_OPEN_WEIGHTS.exists() else set()
    open_best_by_date: dict[date, dict[str, object]] = {}
    for row in rows:
        if row["model_key"] not in open_weights:
            continue
        release_date = row["release_date"]
        previous = open_best_by_date.get(release_date)
        if previous is None or row["score"] > previous["score"]:
            open_best_by_date[release_date] = row
    open_frontier = []
    open_running = float("-inf")
    for row in sorted(open_best_by_date.values(), key=lambda item: item["release_date"]):
        if row["score"] > open_running:
            open_frontier.append(row)
            open_running = float(row["score"])
    if open_frontier:
        of_dates = [row["release_date"] for row in open_frontier] + [timeline_end]
        of_scores = [row["score"] for row in open_frontier] + [open_running]
        ax.step(
            of_dates,
            of_scores,
            where="post",
            color="#0D9488",
            linewidth=1.9,
            linestyle="-",
            alpha=0.82,
            zorder=2.5,
        )

    for row in rows:
        _, color = PROVIDER_STYLE[str(row["provider"])]
        ax.scatter(
            row["release_date"],
            row["score"],
            s=72,
            color=color,
            edgecolor="white",
            linewidth=1.4,
            zorder=5,
        )
        annotate(ax, row, recent_y)

    ax.set_ylabel("Active Overall Score (%)", fontsize=26, fontweight="bold", color="#111827")
    figure.supxlabel("Model Release Date", y=0.105, fontsize=26, fontweight="bold", color="#111827")
    figure.suptitle(
        "Razavi-Bench: Multimodal QA",
        x=0.055,
        y=0.972,
        ha="left",
        fontsize=40,
        fontweight="bold",
        color="#0B1220",
    )
    providers = []
    seen = set()
    for row in rows:
        legend_name, color = PROVIDER_STYLE[str(row["provider"])]
        if legend_name in seen:
            continue
        seen.add(legend_name)
        providers.append(
            Line2D([0], [0], marker="o", color="none", markerfacecolor=color,
                   markeredgecolor="white", markersize=9, label=legend_name)
        )
    providers.append(
        Line2D([0], [0], color="#64748B", linewidth=2.0,
               linestyle=(0, (5, 4)), label="Score frontier")
    )
    if open_frontier:
        providers.append(
            Line2D([0], [0], color="#0D9488", linewidth=1.9,
                   linestyle="-", label="Open-weights frontier")
        )
    legend = ax.legend(
        handles=providers,
        loc="upper left",
        bbox_to_anchor=(0.015, 0.985),
        ncol=3,
        frameon=True,
        facecolor="white",
        edgecolor="#CBD5E1",
        framealpha=0.96,
        fontsize=19,
        handletextpad=0.4,
        columnspacing=1.3,
    )
    legend.get_frame().set_linewidth(1.0)

    output.parent.mkdir(parents=True, exist_ok=True)
    figure.subplots_adjust(left=0.06, right=0.76, top=0.88, bottom=0.18)
    figure.savefig(output, bbox_inches="tight", facecolor="white")
    plt.close(figure)


def main() -> None:
    args = parse_args()
    rows = load_rows(args.index, args.dates)
    if not rows:
        raise ValueError("No active configurations found")
    plot(rows, args.output)
    count = write_dates(args.index, args.dates, args.date_json)
    print(f"wrote {args.output} ({len(rows)} points)")
    print(f"wrote {args.date_json} ({count} dates)")


if __name__ == "__main__":
    main()
