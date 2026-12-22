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
from matplotlib.transforms import Bbox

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
    "qwen": ("Qwen", "#FF6A00"),
    "xai": ("xAI", "#111827"),
    "bytedance": ("ByteDance", "#325AB4"),
    "zhipu": ("Zhipu AI", "#2563EB"),
    "xiaomi": ("Xiaomi", "#FF6700"),
    "moonshot": ("Moonshot", "#7C5CC4"),
    "thinkingmachines": ("Thinking Machines", "#D946EF"),
    "stepfun": ("StepFun", "#4F46E5"),
    "minimax": ("MiniMax", "#E01878"),
    "meta": ("Meta", "#0668E1"),
    "deepseek": ("DeepSeek", "#4D6BFE"),
    "mistral": ("Mistral", "#F59E0B"),
    "nvidia": ("NVIDIA", "#76B900"),
    "amazon": ("Amazon", "#EA580C"),
    "tencent": ("Tencent", "#0052D9"),
    "nexagi": ("Nex AGI", "#0D9488"),
}

# Notable non-frontier models to label in addition to every overall & open-weights frontier point.
EXTRA_LABEL_KEYS = {
    "claude_opus_56",
    "claude_sonnet_56",
    "gemini_4_neon",
    "gemini_helium",
    "claude_fable_52",
    "gpt_6_3_astra",
    "gpt_6_2_sol",
    "deepseek_v41_flash_1214",
    "qwen_4_max",
    "glm_5_4",
    "nova_pro",
}

# Compact display names for a few verbose frontier labels so the chart stays crisp.
SHORT_LABELS = {
    "gpt_4o_2024_05_13": "GPT-4o (May '24)",
    "gpt_4o": "GPT-4o (Aug '24)",
    "gpt_4o_2024_11_20": "GPT-4o (Nov '24)",
    "qwen25_vl_72b_instruct": "Qwen2.5-VL-72B",
}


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
        key = str(release["model_key"])
        label = SHORT_LABELS.get(key, model["display_name"])
        if name_counts[model["display_name"]] > 1:
            label = f"{label} ({model['thinking_effort']})"
        rows.append(
            {
                **release,
                "release_date": datetime.strptime(release["release_date"], "%Y-%m-%d").date(),
                "score": float(model["summary"]["scores"]["overall"]["active"]["score_percent"]),
                "label": label,
            }
        )
    return rows


def compute_frontier(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    best_by_date: dict[date, dict[str, object]] = {}
    for row in rows:
        release_date = row["release_date"]
        previous = best_by_date.get(release_date)
        if previous is None or float(row["score"]) > float(previous["score"]):
            best_by_date[release_date] = row
    frontier: list[dict[str, object]] = []
    running_best = float("-inf")
    for row in sorted(best_by_date.values(), key=lambda item: item["release_date"]):
        if float(row["score"]) > running_best:
            frontier.append(row)
            running_best = float(row["score"])
    return frontier


def expand_bbox(box: Bbox, pad_x: float = 5.0, pad_y: float = 4.0) -> Bbox:
    return Bbox.from_extents(box.x0 - pad_x, box.y0 - pad_y, box.x1 + pad_x, box.y1 + pad_y)


def overlaps_any(candidate: Bbox, obstacles: list[Bbox]) -> bool:
    return any(candidate.overlaps(obs) for obs in obstacles)


def inside_bounds(candidate: Bbox, bounds: Bbox) -> bool:
    return (
        candidate.x0 >= bounds.x0
        and candidate.x1 <= bounds.x1
        and candidate.y0 >= bounds.y0
        and candidate.y1 <= bounds.y1
    )


def place_labels(
    figure: plt.Figure,
    ax: plt.Axes,
    labeled_rows: list[dict[str, object]],
    all_rows: list[dict[str, object]],
    legend_bbox: Bbox,
    frontier_keys: set[str],
) -> None:
    """Place labels with automatic bounding-box collision avoidance."""
    renderer = figure.canvas.get_renderer()
    ax_bbox = ax.get_window_extent(renderer=renderer)
    # Allow a modest right margin outside ax for the latest top-right cluster,
    # while keeping all labels strictly inside the plot's vertical and left bounds.
    fig_bbox = figure.bbox
    label_bounds = Bbox.from_extents(
        ax_bbox.x0 + 4,
        ax_bbox.y0 + 4,
        fig_bbox.x1 - 12,
        ax_bbox.y1 + 12,
    )

    obstacles: list[Bbox] = [expand_bbox(legend_bbox, pad_x=10, pad_y=8)]

    # Precompute pixel coordinates of all points so labels avoid sitting right on dots.
    point_coords = [
        ax.transData.transform((mdates.date2num(row["release_date"]), float(row["score"])))
        for row in all_rows
    ]
    point_boxes = [Bbox.from_extents(px - 6, py - 6, px + 6, py + 6) for px, py in point_coords]

    # Candidate offsets in points: (dx, dy, ha, va), ordered by visual preference.
    candidates: list[tuple[float, float, str, str]] = [
        (-10, 10, "right", "bottom"),
        (10, 8, "left", "bottom"),
        (10, -8, "left", "top"),
        (-10, -10, "right", "top"),
        (0, 13, "center", "bottom"),
        (0, -13, "center", "top"),
        (-16, 0, "right", "center"),
        (16, 0, "left", "center"),
        (-18, 18, "right", "bottom"),
        (18, 16, "left", "bottom"),
        (18, -16, "left", "top"),
        (-18, -18, "right", "top"),
        (-28, 24, "right", "bottom"),
        (26, 20, "left", "bottom"),
        (26, -22, "left", "top"),
        (-28, -24, "right", "top"),
        (-42, 14, "right", "center"),
        (-42, -14, "right", "center"),
        (36, 0, "left", "center"),
        (-48, 30, "right", "bottom"),
        (-48, -30, "right", "top"),
        (36, 32, "left", "bottom"),
        (36, -32, "left", "top"),
        (-65, 22, "right", "bottom"),
        (-65, -22, "right", "top"),
        (55, 18, "left", "bottom"),
        (55, -24, "left", "top"),
        (70, -40, "left", "top"),
        (-80, 36, "right", "bottom"),
        (-80, -36, "right", "top"),
    ]

    # Split latest top-right cluster into a neat right-margin column (sorted by score)
    # so dense late-2026 top models never collide.
    max_date = max(row["release_date"] for row in all_rows)
    right_cutoff = max_date - timedelta(days=75)
    right_col_rows = sorted(
        (r for r in labeled_rows if r["release_date"] >= right_cutoff and float(r["score"]) >= 78.0),
        key=lambda r: -float(r["score"]),
    )
    right_col_keys = {str(r["model_key"]) for r in right_col_rows}

    if right_col_rows:
        y_top = 100.2
        step = 3.2
        placed_y: list[float] = []
        for idx, row in enumerate(right_col_rows):
            target_y = min(y_top, float(row["score"]))
            if placed_y:
                target_y = min(target_y, placed_y[-1] - step)
            placed_y.append(target_y)
            is_frontier = str(row["model_key"]) in frontier_keys
            ann = ax.annotate(
                str(row["label"]),
                (row["release_date"], float(row["score"])),
                xytext=(1.018, target_y),
                textcoords=ax.get_yaxis_transform(),
                ha="left",
                va="center",
                fontsize=11.5,
                fontweight="semibold" if is_frontier else "normal",
                color="#0F172A" if is_frontier else "#334155",
                arrowprops={"arrowstyle": "-", "color": "#94A3B8", "lw": 0.75, "shrinkA": 2, "shrinkB": 4},
                bbox={"boxstyle": "round,pad=0.18", "fc": "white", "ec": "none", "alpha": 0.9},
                annotation_clip=False,
                clip_on=False,
                zorder=6,
            )
            box = ann.get_window_extent(renderer=renderer)
            obstacles.append(expand_bbox(box, pad_x=4, pad_y=3))

    # Place remaining labels inside the plot with strict non-overlap search.
    interior_rows = sorted(
        (r for r in labeled_rows if str(r["model_key"]) not in right_col_keys),
        key=lambda r: (str(r["model_key"]) not in frontier_keys, -float(r["score"])),
    )

    for row in interior_rows:
        is_frontier = str(row["model_key"]) in frontier_keys
        x_val = row["release_date"]
        y_val = float(row["score"])
        best_ann = None
        best_score = float("inf")
        best_box = None

        for idx, (dx, dy, ha, va) in enumerate(candidates):
            ann = ax.annotate(
                str(row["label"]),
                (x_val, y_val),
                xytext=(dx, dy),
                textcoords="offset points",
                ha=ha,
                va=va,
                fontsize=11.0,
                fontweight="semibold" if is_frontier else "normal",
                color="#0F172A" if is_frontier else "#334155",
                arrowprops={"arrowstyle": "-", "color": "#94A3B8", "lw": 0.7, "shrinkA": 2, "shrinkB": 4},
                bbox={"boxstyle": "round,pad=0.16", "fc": "white", "ec": "none", "alpha": 0.88},
                annotation_clip=True,
                zorder=6,
            )
            box = ann.get_window_extent(renderer=renderer)
            padded = expand_bbox(box, pad_x=3, pad_y=2)
            in_ok = inside_bounds(box, label_bounds)
            obs_hit = overlaps_any(padded, obstacles)
            dot_hits = sum(1 for pb in point_boxes if box.overlaps(pb))

            if in_ok and not obs_hit and dot_hits == 0:
                best_ann = ann
                best_box = padded
                break

            # Fallback cost if every candidate touches a dot: never accept legend/label overlap if avoidable.
            penalty = (0 if in_ok else 10000) + (5000 if obs_hit else 0) + dot_hits * 120 + idx * 5
            if penalty < best_score:
                if best_ann is not None:
                    best_ann.remove()
                best_ann = ann
                best_score = penalty
                best_box = padded
            else:
                ann.remove()

        if best_box is not None:
            obstacles.append(best_box)


def style_axis(ax: plt.Axes) -> None:
    ax.set_ylim(18, 103)
    ax.set_yticks(range(20, 101, 10))
    ax.grid(axis="y", color="#E5E7EB", linewidth=0.8)
    ax.grid(axis="x", color="#F1F5F9", linewidth=0.7)
    ax.tick_params(colors="#64748B", labelsize=14)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))


def plot(rows: list[dict[str, object]], output: Path) -> None:
    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "axes.titleweight": "bold",
        "figure.facecolor": "white",
        "axes.facecolor": "white",
    })
    figure, ax = plt.subplots(figsize=(18, 10.5), dpi=180)
    max_release = max(row["release_date"] for row in rows)
    timeline_end = max(date(2026, 11, 30), max_release + timedelta(days=18))
    ax.set_xlim(date(2024, 4, 15), timeline_end)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[3, 6, 9, 12]))
    style_axis(ax)

    frontier = compute_frontier(rows)
    frontier_keys = {str(r["model_key"]) for r in frontier}
    frontier_dates = [row["release_date"] for row in frontier] + [timeline_end]
    frontier_scores = [float(row["score"]) for row in frontier] + [float(frontier[-1]["score"])]
    ax.step(
        frontier_dates,
        frontier_scores,
        where="post",
        color="#64748B",
        linewidth=2.0,
        linestyle=(0, (5, 4)),
        alpha=0.88,
        zorder=2,
    )

    open_weights = set(json.loads(DEFAULT_OPEN_WEIGHTS.read_text(encoding="utf-8"))) if DEFAULT_OPEN_WEIGHTS.exists() else set()
    open_frontier = compute_frontier([r for r in rows if str(r["model_key"]) in open_weights])
    open_frontier_keys = {str(r["model_key"]) for r in open_frontier}
    if open_frontier:
        of_dates = [row["release_date"] for row in open_frontier] + [timeline_end]
        of_scores = [float(row["score"]) for row in open_frontier] + [float(open_frontier[-1]["score"])]
        ax.step(
            of_dates,
            of_scores,
            where="post",
            color="#0D9488",
            linewidth=2.0,
            linestyle="-",
            alpha=0.86,
            zorder=2.5,
        )

    all_frontier_keys = frontier_keys | open_frontier_keys
    # Plot non-frontier points first, then frontier points on top.
    for is_f in (False, True):
        for row in rows:
            key = str(row["model_key"])
            if (key in all_frontier_keys) != is_f:
                continue
            _, color = PROVIDER_STYLE[str(row["provider"])]
            ax.scatter(
                row["release_date"],
                float(row["score"]),
                s=92 if is_f else 56,
                color=color,
                edgecolor="white",
                linewidth=1.5 if is_f else 1.0,
                alpha=1.0 if is_f else 0.8,
                zorder=5 if is_f else 4,
            )

    ax.set_ylabel("Active Overall Score (%)", fontsize=18, fontweight="bold", color="#0F172A", labelpad=10)
    ax.set_xlabel("Model Release Date", fontsize=18, fontweight="bold", color="#0F172A", labelpad=12)
    ax.set_title(
        f"Razavi-Bench: Direct QA Score vs. Release Date ({len(rows)} Models)",
        loc="left",
        fontsize=24,
        fontweight="bold",
        color="#0F172A",
        pad=18,
    )

    # Build legend with deduplicated provider labels, sorted cleanly.
    providers: list[Line2D] = []
    seen: set[str] = set()
    for row in sorted(rows, key=lambda r: -float(r["score"])):
        legend_name, color = PROVIDER_STYLE[str(row["provider"])]
        if legend_name in seen:
            continue
        seen.add(legend_name)
        providers.append(
            Line2D(
                [0], [0], marker="o", color="none",
                markerfacecolor=color, markeredgecolor="white",
                markersize=8.5, label=legend_name,
            )
        )
    providers.append(
        Line2D([0], [0], color="#64748B", linewidth=2.0, linestyle=(0, (5, 4)), label="Score frontier")
    )
    if open_frontier:
        providers.append(
            Line2D([0], [0], color="#0D9488", linewidth=2.0, linestyle="-", label="Open-weights frontier")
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
        fontsize=12.5,
        handletextpad=0.4,
        columnspacing=1.1,
        borderpad=0.6,
    )
    legend.get_frame().set_linewidth(0.9)

    figure.subplots_adjust(left=0.065, right=0.82, top=0.91, bottom=0.10)
    figure.canvas.draw()
    legend_bbox = legend.get_window_extent(renderer=figure.canvas.get_renderer())

    label_keys = all_frontier_keys | EXTRA_LABEL_KEYS
    labeled_rows = [r for r in rows if str(r["model_key"]) in label_keys]
    place_labels(figure, ax, labeled_rows, rows, legend_bbox, all_frontier_keys)

    output.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(output, bbox_inches="tight", pad_inches=0.25, facecolor="white")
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
