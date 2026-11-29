"""Phase 4 deliverable: grid of example chips per class.

For a handful of random positives and negatives, render 4 panels per chip:
  pre true-colour | post true-colour | pre S1 VV σ⁰ | post S1 VV σ⁰
"""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import zarr

ZARR_PATH = Path("data/processed/chips.zarr")
INDEX_CSV = Path("data/processed/chips_index.csv")
OUT = Path("outputs/phase4_example_chips.png")

N_PER_CLASS = 6
# Channel indices in the stored (18, 32, 32) chip:
# 0..6 = pre S2 (B02, B03, B04, B08, B8A, B11, B12)
# 7, 8 = pre S1 (VV, VH)
# 9..15 = post S2
# 16, 17 = post S1
IDX = {"pre_B04": 2, "pre_B03": 1, "pre_B02": 0, "pre_VV": 7,
       "post_B04": 11, "post_B03": 10, "post_B02": 9, "post_VV": 16}


def true_colour(chip: np.ndarray, kind: str) -> np.ndarray:
    r = chip[IDX[f"{kind}_B04"]]
    g = chip[IDX[f"{kind}_B03"]]
    b = chip[IDX[f"{kind}_B02"]]
    img = np.stack([r, g, b], axis=-1) / 10_000.0
    # Per-chip percentile stretch for visibility.
    lo, hi = np.nanpercentile(img, [2, 98])
    return np.clip((img - lo) / (hi - lo + 1e-6), 0, 1)


def vv_db(chip: np.ndarray, kind: str) -> np.ndarray:
    v = chip[IDX[f"{kind}_VV"]]
    return 10.0 * np.log10(np.clip(v, 1e-4, None))


def main() -> None:
    idx = pd.read_csv(INDEX_CSV)
    z = zarr.open(str(ZARR_PATH), mode="r")
    arr = z["chips"]

    rng = np.random.default_rng(0)
    pos_ids = rng.choice(idx[idx["label"] == 1]["chip_idx"].to_numpy(), size=N_PER_CLASS, replace=False)
    neg_ids = rng.choice(idx[idx["label"] == 0]["chip_idx"].to_numpy(), size=N_PER_CLASS, replace=False)

    fig, axes = plt.subplots(
        2 * N_PER_CLASS, 4, figsize=(10, 2.5 * N_PER_CLASS),
        gridspec_kw={"wspace": 0.05, "hspace": 0.3},
    )
    for row, ids in enumerate([pos_ids, neg_ids]):
        for j, cid in enumerate(ids):
            chip = arr[int(cid)]
            r_i = row * N_PER_CLASS + j
            axes[r_i, 0].imshow(true_colour(chip, "pre"))
            axes[r_i, 1].imshow(true_colour(chip, "post"))
            axes[r_i, 2].imshow(vv_db(chip, "pre"), cmap="viridis", vmin=-25, vmax=0)
            axes[r_i, 3].imshow(vv_db(chip, "post"), cmap="viridis", vmin=-25, vmax=0)

            meta = idx.loc[idx["chip_idx"] == cid].iloc[0]
            label = f"POS  {meta['aoi']}  d={meta['damage_class']}" if row == 0 else f"neg  {meta['aoi']}"
            axes[r_i, 0].set_ylabel(label, fontsize=8)
            for k in range(4):
                axes[r_i, k].set_xticks([]); axes[r_i, k].set_yticks([])

    for col, title in enumerate(["pre RGB", "post RGB", "pre VV (dB)", "post VV (dB)"]):
        axes[0, col].set_title(title, fontsize=10)

    fig.suptitle(
        f"Phase 4 chips — {N_PER_CLASS} positives (top) / {N_PER_CLASS} negatives (bottom) · 32×32 @ 10 m",
        y=0.995, fontsize=11,
    )
    OUT.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT, dpi=150, bbox_inches="tight")
    print(f"Saved {OUT}")


if __name__ == "__main__":
    main()
