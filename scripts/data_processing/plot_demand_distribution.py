#!/usr/bin/env python3
"""Plot the distribution of total demand interaction across stop clusters."""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MATRIX = ROOT / "data/processed/irun/demand_matrix_relative.csv"
DEFAULT_OUT = ROOT / "data/processed/irun/demand_distribution.png"


def read_row_totals(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    if not rows or len(rows) != len(rows[0]):
        raise SystemExit(f"Demand matrix must be a nonempty square CSV: {path}")
    ids = rows[0][1:]
    if len(ids) != len(rows) - 1:
        raise SystemExit(f"Demand matrix has a mismatched number of rows and columns: {path}")
    try:
        row_ids = [row[0] for row in rows[1:]]
        values = [[float(value) for value in row[1:]] for row in rows[1:]]
    except (ValueError, IndexError) as exc:
        raise SystemExit(f"Invalid numeric values in demand matrix {path}: {exc}") from exc
    if row_ids != ids or any(len(row) != len(ids) for row in values):
        raise SystemExit(f"Demand matrix row and column IDs must match in the same order: {path}")
    return ids, [sum(row) for row in values]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demand-matrix", type=Path, default=DEFAULT_MATRIX,
                        help="square relative OD matrix to summarize")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT,
                        help="output image path (PNG by default)")
    args = parser.parse_args()

    cluster_ids, totals = read_row_totals(args.demand_matrix)
    if not totals:
        raise SystemExit("Demand matrix contains no clusters")
    ordered = sorted(zip(totals, cluster_ids), reverse=True)
    values = [item[0] for item in ordered]
    mean = sum(totals) / len(totals)
    median = (sorted(totals)[len(totals) // 2] if len(totals) % 2 else
              (sorted(totals)[len(totals) // 2 - 1] + sorted(totals)[len(totals) // 2]) / 2)
    cv = (math.sqrt(sum((v - mean) ** 2 for v in totals) / len(totals)) / mean) if mean else 0

    fig, (hist_ax, rank_ax) = plt.subplots(1, 2, figsize=(12, 5.5), constrained_layout=True)
    fig.suptitle(f"Demand distribution by stop cluster\n{args.demand_matrix.name}", fontsize=14)

    hist_ax.hist(totals, bins="auto", color="#2878a8", edgecolor="white")
    hist_ax.axvline(mean, color="#d1495b", linestyle="--", linewidth=1.5, label=f"Mean {mean:.4f}")
    hist_ax.axvline(median, color="#ed9b40", linestyle=":", linewidth=1.8, label=f"Median {median:.4f}")
    hist_ax.set_title("Histogram")
    hist_ax.set_xlabel("Total relative demand interaction (OD row sum)")
    hist_ax.set_ylabel("Number of clusters")
    hist_ax.legend(frameon=False)

    rank_ax.plot(range(1, len(values) + 1), values, marker="o", markersize=3,
                 linewidth=1.5, color="#2878a8")
    rank_ax.axhline(mean, color="#d1495b", linestyle="--", linewidth=1.5, label="Mean")
    rank_ax.set_title("Clusters ranked by demand")
    rank_ax.set_xlabel("Rank (highest to lowest)")
    rank_ax.set_ylabel("Total relative demand interaction")
    rank_ax.grid(alpha=.25)
    rank_ax.legend(frameon=False)

    fig.text(.5, -.015,
             f"{len(totals)} clusters · min {min(totals):.4f} · median {median:.4f} · "
             f"mean {mean:.4f} · max {max(totals):.4f} · coefficient of variation {cv:.2f}",
             ha="center", fontsize=9)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(args.out, dpi=180, bbox_inches="tight")
    plt.close(fig)
    print(f"Plotted demand distribution for {len(totals)} clusters to {args.out}")


if __name__ == "__main__":
    main()
