"""Phase 5 Baseline A: handcrafted change features + HistGradientBoostingClassifier.

For each (18, 32, 32) chip we compute ~30 features summarising damage-relevant
signals (dNBR, CVA, S1 VV/VH log-ratio, band differences, pre/post σ⁰) over
both the full chip and a 3×3 centre window. Train on UKR1 + UKR2, evaluate on
UKR6 (whole-city holdout). Reports precision/recall/F1/ROC-AUC/PR-AUC, writes
the confusion matrix, saves the trained model and feature importances.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import zarr
from joblib import dump
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (
    average_precision_score, confusion_matrix, f1_score,
    precision_recall_fscore_support, roc_auc_score,
)
from tqdm import tqdm

ZARR_PATH = Path("data/processed/chips.zarr")
INDEX_CSV = Path("data/processed/chips_index.csv")
OUT_MODEL = Path("outputs/baseline_gbm.joblib")
OUT_PRED = Path("outputs/baseline_gbm_predictions.csv")
OUT_METRICS = Path("outputs/baseline_gbm_metrics.json")
OUT_FIG = Path("outputs/baseline_gbm_eval.png")

# Channel indices (matches build_chips.CHANNELS).
# Pre S2: 0..6 (B02, B03, B04, B08, B8A, B11, B12)
# Pre S1: 7 VV, 8 VH
# Post S2: 9..15
# Post S1: 16 VV, 17 VH
S2_PRE = slice(0, 7); S2_POST = slice(9, 16)
VV_PRE, VH_PRE = 7, 8
VV_POST, VH_POST = 16, 17
B_NAMES = ["B02", "B03", "B04", "B08", "B8A", "B11", "B12"]

CENTER_SLICE = (slice(14, 18), slice(14, 18))  # 4×4 at the chip centre


def chip_features(chip: np.ndarray) -> dict:
    """Extract damage-relevant features for one (18, 32, 32) chip."""
    f = {}
    s2p = chip[S2_PRE].astype(np.float32) / 10_000.0
    s2q = chip[S2_POST].astype(np.float32) / 10_000.0
    vv_p = np.clip(chip[VV_PRE], 1e-4, None); vv_q = np.clip(chip[VV_POST], 1e-4, None)
    vh_p = np.clip(chip[VH_PRE], 1e-4, None); vh_q = np.clip(chip[VH_POST], 1e-4, None)

    # Core indices (2D arrays).
    nbr_p = (s2p[4] - s2p[6]) / (s2p[4] + s2p[6] + 1e-6)
    nbr_q = (s2q[4] - s2q[6]) / (s2q[4] + s2q[6] + 1e-6)
    dnbr = nbr_p - nbr_q
    cva = np.sqrt(((s2q - s2p) ** 2).sum(axis=0))
    lr_vv = 10.0 * np.log10(vv_q / vv_p)
    lr_vh = 10.0 * np.log10(vh_q / vh_p)

    for name, arr in [("dnbr", dnbr), ("cva", cva), ("lr_vv", lr_vv), ("lr_vh", lr_vh)]:
        f[f"{name}_mean"] = float(np.nanmean(arr))
        f[f"{name}_std"] = float(np.nanstd(arr))
        f[f"{name}_p90"] = float(np.nanpercentile(arr, 90))
        c = arr[CENTER_SLICE]
        f[f"{name}_c_mean"] = float(np.nanmean(c))
        f[f"{name}_c_std"] = float(np.nanstd(c))

    # Per-band reflectance change (centre window).
    for i, bname in enumerate(B_NAMES):
        f[f"d{bname}_c_mean"] = float(np.nanmean(s2q[i, 14:18, 14:18] - s2p[i, 14:18, 14:18]))

    # Absolute σ⁰ levels — intact metal roofs have high VV; collapsed rubble has lower.
    f["vv_pre_c_db"] = float(10.0 * np.log10(np.nanmean(vv_p[14:18, 14:18])))
    f["vv_post_c_db"] = float(10.0 * np.log10(np.nanmean(vv_q[14:18, 14:18])))
    f["vh_pre_c_db"] = float(10.0 * np.log10(np.nanmean(vh_p[14:18, 14:18])))
    f["vh_post_c_db"] = float(10.0 * np.log10(np.nanmean(vh_q[14:18, 14:18])))
    return f


def extract_all_features(z, idx_df: pd.DataFrame) -> pd.DataFrame:
    arr = z["chips"]
    rows = []
    for ci in tqdm(idx_df["chip_idx"].to_numpy(), desc="features"):
        rows.append(chip_features(arr[int(ci)]))
    feats = pd.DataFrame(rows)
    feats.replace([np.inf, -np.inf], np.nan, inplace=True)
    return feats


def main() -> None:
    idx = pd.read_csv(INDEX_CSV)
    z = zarr.open(str(ZARR_PATH), mode="r")

    train_mask = idx["aoi"].isin(["UKR1", "UKR2"])
    test_mask = idx["aoi"] == "UKR6"
    print(f"Train (UKR1+UKR2): {train_mask.sum():,}  "
          f"({idx[train_mask]['label'].sum():,} pos)")
    print(f"Test  (UKR6     ): {test_mask.sum():,}  "
          f"({idx[test_mask]['label'].sum():,} pos)")

    print("\nExtracting features...")
    X = extract_all_features(z, idx)
    y = idx["label"].to_numpy()

    X_tr, y_tr = X[train_mask].to_numpy(), y[train_mask.to_numpy()]
    X_te, y_te = X[test_mask].to_numpy(), y[test_mask.to_numpy()]
    feature_names = X.columns.tolist()

    # HistGradientBoostingClassifier handles NaN natively — important given
    # occasional NaNs from edge chips / empty building masks.
    print("\nTraining HistGradientBoostingClassifier...")
    pos_w = (y_tr == 0).sum() / max(1, (y_tr == 1).sum())
    sample_weight = np.where(y_tr == 1, pos_w, 1.0)
    clf = HistGradientBoostingClassifier(
        max_iter=400, max_depth=6, learning_rate=0.05,
        l2_regularization=1.0, early_stopping=True, random_state=0,
    )
    clf.fit(X_tr, y_tr, sample_weight=sample_weight)
    dump({"model": clf, "feature_names": feature_names}, OUT_MODEL)

    # Predict on test.
    proba_te = clf.predict_proba(X_te)[:, 1]
    pred_te = (proba_te >= 0.5).astype(int)

    prec, rec, f1, _ = precision_recall_fscore_support(y_te, pred_te, average="binary", zero_division=0)
    roc = roc_auc_score(y_te, proba_te)
    pr = average_precision_score(y_te, proba_te)
    cm = confusion_matrix(y_te, pred_te).tolist()
    metrics = {
        "test_aoi": "UKR6",
        "n_test": int(len(y_te)),
        "n_test_pos": int(y_te.sum()),
        "precision@0.5": prec, "recall@0.5": rec, "f1@0.5": f1,
        "roc_auc": roc, "pr_auc": pr, "confusion@0.5": cm,
    }
    # Operating-point sweep: find F1-max threshold on test too (informational).
    taus = np.linspace(0.05, 0.95, 19)
    f1s = [f1_score(y_te, (proba_te >= t).astype(int), zero_division=0) for t in taus]
    best_t = float(taus[int(np.argmax(f1s))])
    metrics["best_threshold_test_f1"] = best_t
    metrics["best_f1_test"] = float(max(f1s))

    print("\n=== Baseline A (GBM) results on UKR6 holdout ===")
    for k, v in metrics.items():
        print(f"  {k}: {v}")

    OUT_METRICS.parent.mkdir(parents=True, exist_ok=True)
    OUT_METRICS.write_text(json.dumps(metrics, indent=2))

    # Save predictions for the test set.
    pred_df = idx[test_mask].copy()
    pred_df["prob"] = proba_te
    pred_df["pred"] = pred_te
    pred_df.to_csv(OUT_PRED, index=False)

    # Eval figure: 4-panel.
    fig, axes = plt.subplots(1, 4, figsize=(17, 4.3))

    # 1. Confusion matrix.
    cmat = np.array(cm)
    axes[0].imshow(cmat, cmap="Blues")
    for i in range(2):
        for j in range(2):
            axes[0].text(j, i, str(cmat[i, j]), ha="center", va="center",
                         color="white" if cmat[i, j] > cmat.max() / 2 else "black", fontsize=14)
    axes[0].set_xticks([0, 1]); axes[0].set_yticks([0, 1])
    axes[0].set_xticklabels(["pred 0", "pred 1"]); axes[0].set_yticklabels(["true 0", "true 1"])
    axes[0].set_title(f"Confusion @0.5\nP={prec:.3f} R={rec:.3f} F1={f1:.3f}")

    # 2. Score histogram by class.
    bins = np.linspace(0, 1, 40)
    axes[1].hist(proba_te[y_te == 0], bins=bins, alpha=0.6, label="negatives", color="#3bb")
    axes[1].hist(proba_te[y_te == 1], bins=bins, alpha=0.6, label="positives", color="#c33")
    axes[1].axvline(0.5, color="k", ls="--", lw=1)
    axes[1].set_xlabel("P(damage)"); axes[1].set_ylabel("count")
    axes[1].set_title(f"UKR6 score distribution  ROC-AUC={roc:.3f}  PR-AUC={pr:.3f}")
    axes[1].legend()

    # 3. F1 vs threshold curve.
    axes[2].plot(taus, f1s, marker="o")
    axes[2].axvline(best_t, color="k", ls="--", lw=1, label=f"best τ={best_t:.2f}")
    axes[2].set_xlabel("threshold"); axes[2].set_ylabel("F1 (test)")
    axes[2].set_title(f"Threshold sweep  (best F1={max(f1s):.3f})")
    axes[2].legend()

    # 4. Top-15 feature importances via permutation (on test, 1 run — cheap because tree model).
    # Use model's gain-based feature importance when available (HistGradientBoosting has none,
    # so fall back to a cheap permutation on a subset).
    rng = np.random.default_rng(0)
    base = roc_auc_score(y_te, clf.predict_proba(X_te)[:, 1])
    drops = []
    sub = rng.choice(len(X_te), size=min(len(X_te), 1200), replace=False)
    X_sub = X_te[sub].copy(); y_sub = y_te[sub]
    for k in range(X_sub.shape[1]):
        saved = X_sub[:, k].copy()
        rng.shuffle(X_sub[:, k])
        new_auc = roc_auc_score(y_sub, clf.predict_proba(X_sub)[:, 1])
        drops.append(base - new_auc)
        X_sub[:, k] = saved
    imp = pd.Series(drops, index=feature_names).sort_values(ascending=True).tail(15)
    axes[3].barh(imp.index, imp.values, color="#555")
    axes[3].set_title("Top-15 feature importances (perm ΔROC-AUC)")
    axes[3].set_xlabel("ΔROC-AUC when shuffled")

    fig.suptitle(
        f"Baseline A: HistGradientBoostingClassifier · train UKR1+UKR2, test UKR6",
        y=1.02,
    )
    fig.tight_layout()
    OUT_FIG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_FIG, dpi=140, bbox_inches="tight")
    print(f"\nSaved model      -> {OUT_MODEL}")
    print(f"Saved metrics    -> {OUT_METRICS}")
    print(f"Saved predictions-> {OUT_PRED}")
    print(f"Saved eval figure-> {OUT_FIG}")


if __name__ == "__main__":
    main()
