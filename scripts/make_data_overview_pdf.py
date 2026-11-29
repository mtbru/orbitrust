"""Render a one-page pitch-ready flow chart of the damage models.

Usage:
    python scripts/make_data_overview_pdf.py --out docs/damage-models-overview.pdf
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

COL_DEP = "#2b6cb0"
COL_C12 = "#2f855a"
COL_ORD = "#6b46c1"
COL_OPT = "#b83280"
COL_DATA = "#1a365d"
COL_TRAIN = "#b7791f"
COL_GREY = "#4a5568"


def draw(path: Path) -> None:
    fig = plt.figure(figsize=(16, 9))
    fig.patch.set_facecolor("white")

    fig.text(0.5, 0.96, "How we detect damage",
             ha="center", va="top", fontsize=22, weight="bold", color="#1a202c")
    fig.text(0.5, 0.915,
             "Four models, each with its own job.  Two check each other for every certificate.",
             ha="center", va="top", fontsize=12, color="#555555")

    axis = fig.add_axes([0.02, 0.04, 0.96, 0.86])
    axis.set_xlim(0, 100)
    axis.set_ylim(0, 100)
    axis.axis("off")

    # 4-column grid; columns A..D
    col_x = [2, 27, 52, 77]
    col_w = 21

    # ─── Row 1: data sources ───
    y_src = 78
    h_src = 12
    sources = [
        ("Sentinel-1", "radar, every ~6 days", "#e6f0fb", COL_DATA),
        ("UNOSAT labels", "damage grades\n(training only)", "#fef4d6", COL_TRAIN),
        ("OSM buildings", "footprints of\nundamaged buildings\n(training only)", "#fef4d6", COL_TRAIN),
        ("Sentinel-2", "optical, when\nclouds allow", "#fde9f3", COL_DATA),
    ]
    for i, (title, sub, fc, ec) in enumerate(sources):
        x = col_x[i]
        axis.add_patch(FancyBboxPatch((x, y_src), col_w, h_src,
                                       boxstyle="round,pad=0.5",
                                       fc=fc, ec=ec, lw=1.5))
        axis.text(x + col_w / 2, y_src + h_src - 2.5, title,
                  ha="center", va="top", fontsize=13, weight="bold", color=ec)
        axis.text(x + col_w / 2, y_src + h_src - 6.0, sub,
                  ha="center", va="top", fontsize=10, color=ec,
                  linespacing=1.3)

    # ─── Row 2: models ───
    y_mod = 42
    h_mod = 20
    models = [
        ("departure", "classical scorer",
         "Looks at radar\nchange vs. normal.",
         COL_DEP),
        ("cnn_c12", "binary CNN",
         "Learned reader of\nthe same radar signal.",
         COL_C12),
        ("cnn_ord_sm", "ordinal CNN (prototype)",
         "Grades damage on\n5 levels, not just yes/no.",
         COL_ORD),
        ("optical_change", "optical delta",
         "Shows where the roof\nlooks different.",
         COL_OPT),
    ]
    for i, (title, sub, body, colour) in enumerate(models):
        x = col_x[i]
        axis.add_patch(FancyBboxPatch((x, y_mod), col_w, h_mod,
                                       boxstyle="round,pad=0.5",
                                       fc=colour, ec=colour, lw=0))
        axis.text(x + col_w / 2, y_mod + h_mod - 3, title,
                  ha="center", va="top", fontsize=15, weight="bold",
                  color="white", family="monospace")
        axis.text(x + col_w / 2, y_mod + h_mod - 7.0, sub,
                  ha="center", va="top", fontsize=10, style="italic", color="white")
        axis.text(x + col_w / 2, y_mod + h_mod - 11.5, body,
                  ha="center", va="top", fontsize=10.5, color="white", linespacing=1.5)

    # Arrows: data → models
    # Sentinel-1 feeds departure, cnn_c12, cnn_ord_sm
    for target in [0, 1, 2]:
        axis.add_patch(FancyArrowPatch(
            (col_x[0] + col_w / 2, y_src),
            (col_x[target] + col_w / 2, y_mod + h_mod),
            arrowstyle="-|>", mutation_scale=18,
            color=COL_DATA, lw=2.0, shrinkA=3, shrinkB=3))

    # Sentinel-2 feeds optical_change (same column, straight down)
    axis.add_patch(FancyArrowPatch(
        (col_x[3] + col_w / 2, y_src),
        (col_x[3] + col_w / 2, y_mod + h_mod),
        arrowstyle="-|>", mutation_scale=18,
        color=COL_DATA, lw=2.0, shrinkA=3, shrinkB=3))

    # Training: UNOSAT → cnn_c12 and cnn_ord_sm (dashed yellow)
    for target in [1, 2]:
        axis.add_patch(FancyArrowPatch(
            (col_x[1] + col_w / 2, y_src),
            (col_x[target] + col_w * 0.35, y_mod + h_mod),
            arrowstyle="-|>", mutation_scale=16,
            color=COL_TRAIN, lw=2.0, linestyle="--", shrinkA=3, shrinkB=3))
    # OSM → cnn_c12 and cnn_ord_sm
    for target in [1, 2]:
        axis.add_patch(FancyArrowPatch(
            (col_x[2] + col_w / 2, y_src),
            (col_x[target] + col_w * 0.65, y_mod + h_mod),
            arrowstyle="-|>", mutation_scale=16,
            color=COL_TRAIN, lw=2.0, linestyle="--", shrinkA=3, shrinkB=3))

    # Label "trains" in the gap, with a leader
    axis.text(50, 72, "trains",
              ha="center", va="center", fontsize=11, style="italic",
              color=COL_TRAIN, weight="bold")

    # Cross-check: departure ↔ cnn_c12
    y_cx = y_mod + h_mod / 2
    axis.add_patch(FancyArrowPatch(
        (col_x[0] + col_w + 0.8, y_cx), (col_x[1] - 0.8, y_cx),
        arrowstyle="<|-|>", mutation_scale=26,
        color="#7b341e", lw=3.5))
    axis.text((col_x[0] + col_w + col_x[1]) / 2, y_mod + h_mod + 1.8,
              "check each other",
              ha="center", va="bottom", fontsize=12, weight="bold",
              color="#7b341e", style="italic")

    # Gate: cnn_c12 → cnn_ord_sm
    axis.add_patch(FancyArrowPatch(
        (col_x[1] + col_w + 0.5, y_cx), (col_x[2] - 0.5, y_cx),
        arrowstyle="-|>", mutation_scale=18,
        color=COL_GREY, lw=1.8, linestyle="--"))
    axis.text((col_x[1] + col_w + col_x[2]) / 2, y_mod - 1.5,
              "gates", ha="center", va="top", fontsize=9.5,
              style="italic", color=COL_GREY)

    # ─── Row 3: outputs ───
    y_out = 8
    h_out = 18
    outputs = [
        ("Certificate verdict", "supported / inconclusive /\ndate differs / not detectable", COL_DEP, "#ebf4fd"),
        ("Review order", "which claim an\nassessor sees first", COL_C12, "#e6f6ea"),
        ("Destruction level", "how badly a\nbuilding was hit", COL_ORD, "#f1e9fa"),
        ("Visual overlay", "a human-eye check\non the map", COL_OPT, "#fbe6f1"),
    ]
    for i, (title, sub, ec, fc) in enumerate(outputs):
        x = col_x[i]
        axis.add_patch(FancyBboxPatch((x, y_out), col_w, h_out,
                                       boxstyle="round,pad=0.5",
                                       fc=fc, ec=ec, lw=1.8))
        axis.text(x + col_w / 2, y_out + h_out - 3, title,
                  ha="center", va="top", fontsize=13, weight="bold", color=ec)
        axis.text(x + col_w / 2, y_out + h_out - 8, sub,
                  ha="center", va="top", fontsize=11, color=ec, linespacing=1.4)

    # Model → output arrows
    for i, colour in enumerate([COL_DEP, COL_C12, COL_ORD, COL_OPT]):
        axis.add_patch(FancyArrowPatch(
            (col_x[i] + col_w / 2, y_mod),
            (col_x[i] + col_w / 2, y_out + h_out),
            arrowstyle="-|>", mutation_scale=18,
            color=colour, lw=2.3, shrinkA=3, shrinkB=3))

    path.parent.mkdir(parents=True, exist_ok=True)
    with PdfPages(path) as pdf:
        pdf.savefig(fig, bbox_inches="tight")
    plt.close(fig)
    print(f"wrote {path}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=Path("docs/damage-models-overview.pdf"))
    args = parser.parse_args(argv)
    draw(args.out)


if __name__ == "__main__":
    main()
