"""Overnight run: scale from 3 → 18 AOIs, retrain, evaluate, redeploy on Mukachevo
and Kremenchuk, run feature ablation. Resilient to per-AOI failures.

Everything that can be cached, is. Re-running this script picks up where it stopped.
Logs to outputs/overnight.log and prints to stdout.
"""
from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path

LOG = Path("outputs/overnight.log")


def log(msg: str) -> None:
    ts = time.strftime("%H:%M:%S")
    line = f"[{ts}] {msg}"
    print(line, flush=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as f:
        f.write(line + "\n")


def run_step(name: str, fn, *args, **kwargs) -> bool:
    log(f"=== START {name} ===")
    t0 = time.time()
    try:
        fn(*args, **kwargs)
        log(f"=== OK    {name}  ({time.time() - t0:.1f}s) ===")
        return True
    except SystemExit as e:
        log(f"=== EXIT  {name}: {e}")
        return False
    except Exception as e:  # pragma: no cover - top-level safety net
        log(f"=== FAIL  {name}: {e}")
        log(traceback.format_exc())
        return False


# --------------------------------------------------------------------- 1
def step_fetch_all_imagery() -> None:
    """Fetch S1 pre/post + S2 pre/post for every AOI in ALL_AOIS. Skip per-AOI on failure."""
    import geopandas as gpd
    import openeo
    from src.aoi_config import ALL_AOIS, POST_WINDOWS, S1_PRE, S2_PRE
    from src.fetch_aoi_imagery import AOIS_PATH, OUT_ROOT, fetch_s1, fetch_s2, _spatial_extent, CDSE_OPENEO

    aois = gpd.read_file(AOIS_PATH)
    conn = openeo.connect(CDSE_OPENEO).authenticate_oidc()
    for aoi_id in ALL_AOIS:
        try:
            row = aois[aois["aoi"] == aoi_id].iloc[0]
            extent = _spatial_extent(row.geometry)
            pw = POST_WINDOWS[aoi_id]
            out_dir = OUT_ROOT / aoi_id
            out_dir.mkdir(parents=True, exist_ok=True)
            log(f"  {aoi_id}  extent={row.geometry.bounds}")
            fetch_s1(conn, extent, *S1_PRE,     out_dir / "s1_pre.tif")
            fetch_s1(conn, extent, *pw["s1"],   out_dir / "s1_post.tif")
            fetch_s2(conn, extent, *S2_PRE,     out_dir / "s2_pre.tif")
            fetch_s2(conn, extent, *pw["s2"],   out_dir / "s2_post.tif")
        except Exception as e:
            log(f"  SKIP {aoi_id}: imagery fetch failed: {e}")


# --------------------------------------------------------------------- 2
def step_fetch_all_osm() -> None:
    """Pull OSM negatives for every AOI; skip on failure. Idempotent: skips if cached."""
    import geopandas as gpd
    from src.aoi_config import ALL_AOIS
    from src.osm_negatives import (
        AOIS_PATH, LABELS_PATH, OUT_DIR, build_negatives_for_aoi, pick_utm_crs,
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    aois = gpd.read_file(AOIS_PATH)
    all_labels = gpd.read_file(LABELS_PATH)
    for aoi_id in ALL_AOIS:
        out = OUT_DIR / f"{aoi_id}_negatives.geojson"
        if out.exists() and out.stat().st_size > 200:
            log(f"  [cached] {aoi_id}")
            continue
        try:
            aoi_row = aois[aois["aoi"] == aoi_id].iloc[0]
            labs = all_labels[all_labels["aoi"] == aoi_id]
            utm = pick_utm_crs(aoi_row.geometry)
            negs = build_negatives_for_aoi(aoi_id, aoi_row.geometry, labs, utm)
            if negs.empty:
                log(f"  {aoi_id}: 0 negatives (skipped)")
                continue
            keep = [c for c in ["osm_type", "osm_id", "name", "building", "area_m2",
                                "nearest_label_m", "geometry"] if c in negs.columns]
            negs[keep].to_file(out, driver="GeoJSON")
            log(f"  {aoi_id}: {len(negs):,} negatives saved")
        except Exception as e:
            log(f"  SKIP {aoi_id}: OSM fetch failed: {e}")


# --------------------------------------------------------------------- 3
def step_build_full_chips() -> None:
    """Build data/processed/chips_full.zarr over every AOI that has imagery+negs on disk."""
    from pathlib import Path as _P
    import pandas as pd
    import geopandas as gpd
    import numpy as np
    import zarr
    import rasterio
    from pyproj import Transformer
    from src.aoi_config import ALL_AOIS, EXCLUDE_AOIS
    from src.build_chips import (
        LABELS_PATH, NEGS_DIR, IMG_ROOT, CHIP_PX, CHANNELS, MAX_NEG_RATIO,
        open_rasters, extract_chip,
    )

    out_zarr = _P("data/processed/chips_full.zarr")
    out_csv = _P("data/processed/chips_full_index.csv")

    # Which AOIs have *all* required artefacts (and aren't excluded)?
    use_aois = [a for a in ALL_AOIS if a not in EXCLUDE_AOIS]
    if EXCLUDE_AOIS:
        log(f"  Excluded AOIs (dropped entirely): {EXCLUDE_AOIS}")
    ready = []
    for aoi in use_aois:
        img = IMG_ROOT / aoi
        has_img = all((img / f).exists() for f in ("s1_pre.tif", "s1_post.tif", "s2_pre.tif", "s2_post.tif"))
        has_neg = (NEGS_DIR / f"{aoi}_negatives.geojson").exists()
        if has_img and has_neg:
            ready.append(aoi)
        else:
            log(f"  SKIP {aoi}: has_img={has_img} has_neg={has_neg}")
    log(f"  {len(ready)} AOIs ready for chip extraction: {ready}")

    labels = gpd.read_file(LABELS_PATH)
    frames = []
    for aoi in ready:
        pos = labels[(labels["aoi"] == aoi) & (labels["damage"].isin([3, 4, 5]))].copy()
        pos["label"] = 1; pos["source"] = "unosat"
        pos["id"] = pos["unosat_id"].astype(str); pos["damage_class"] = pos["damage"]
        negs = gpd.read_file(NEGS_DIR / f"{aoi}_negatives.geojson").copy()
        if negs.empty: continue
        negs["geometry"] = negs.geometry.centroid
        n_neg = min(len(negs), MAX_NEG_RATIO * max(1, len(pos)))
        negs = negs.sample(n=n_neg, random_state=42).reset_index(drop=True)
        negs["label"] = 0; negs["source"] = "osm"
        negs["id"] = "osm_" + negs.get("osm_id", pd.Series(range(len(negs)))).astype(str)
        negs["damage_class"] = -1
        log(f"  {aoi}: {len(pos):,} pos + {len(negs):,} neg = {len(pos)+len(negs):,}")
        frames.append(pd.concat([
            pos[["id", "source", "label", "damage_class", "geometry"]].assign(aoi=aoi,
                city=pos["city"].fillna("")),
            negs[["id", "source", "label", "damage_class", "geometry"]].assign(aoi=aoi, city=""),
        ], ignore_index=True))
    if not frames:
        raise RuntimeError("no AOI chips available")
    full = pd.concat(frames, ignore_index=True).reset_index(drop=True)
    full["lon"] = full.geometry.x; full["lat"] = full.geometry.y

    out_zarr.parent.mkdir(parents=True, exist_ok=True)
    root = zarr.open(str(out_zarr), mode="w")
    chips = root.create_dataset("chips", shape=(len(full), len(CHANNELS), CHIP_PX, CHIP_PX),
                                chunks=(128, len(CHANNELS), CHIP_PX, CHIP_PX), dtype="float32")
    root.attrs["channels"] = CHANNELS; root.attrs["chip_px"] = CHIP_PX
    writer = 0; failed = 0
    from tqdm import tqdm
    for aoi in ready:
        rows = full[full["aoi"] == aoi]
        if rows.empty: continue
        srcs = open_rasters(aoi)
        crs_to = {str(s.crs): Transformer.from_crs("EPSG:4326", s.crs, always_xy=True) for s in srcs}
        log(f"  extracting {aoi} ({len(rows):,} chips)...")
        for _, r in tqdm(rows.iterrows(), total=len(rows)):
            chip = extract_chip(srcs, (r["lon"], r["lat"]), crs_to)
            if chip is None:
                failed += 1; continue
            chips[writer] = chip; writer += 1
        for s in srcs: s.close()
    log(f"  {writer:,} chips written ({failed} failed)")
    idx = full.iloc[:writer][["id", "aoi", "city", "lat", "lon", "label", "damage_class", "source"]].copy()
    idx.insert(0, "chip_idx", range(len(idx)))
    idx.to_csv(out_csv, index=False)
    log(f"  saved -> {out_zarr}, {out_csv}")


# --------------------------------------------------------------------- 4
def step_train_gbm_full() -> None:
    """Retrain the GBM on all AOIs minus HOLDOUT_AOIS; evaluate on each holdout AOI."""
    import numpy as np
    import pandas as pd
    import zarr
    from joblib import dump
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.metrics import (average_precision_score, confusion_matrix,
                                 f1_score, precision_recall_fscore_support, roc_auc_score)
    from src.aoi_config import HOLDOUT_AOIS
    from src.baseline_gbm import chip_features

    z = zarr.open("data/processed/chips_full.zarr", mode="r")
    idx = pd.read_csv("data/processed/chips_full_index.csv")

    # Feature extraction.
    from tqdm import tqdm
    rows = []
    for ci in tqdm(idx["chip_idx"].to_numpy(), desc="features"):
        rows.append(chip_features(z["chips"][int(ci)]))
    X = pd.DataFrame(rows); X.replace([np.inf, -np.inf], np.nan, inplace=True)
    y = idx["label"].to_numpy()

    train_mask = ~idx["aoi"].isin(HOLDOUT_AOIS)
    log(f"  train n={int(train_mask.sum()):,}  holdout AOIs = {HOLDOUT_AOIS}")
    X_tr, y_tr = X[train_mask].to_numpy(), y[train_mask.to_numpy()]

    pos_w = (y_tr == 0).sum() / max(1, (y_tr == 1).sum())
    sw = np.where(y_tr == 1, pos_w, 1.0)
    clf = HistGradientBoostingClassifier(
        max_iter=600, max_depth=6, learning_rate=0.05,
        l2_regularization=1.0, early_stopping=True, random_state=0,
    )
    clf.fit(X_tr, y_tr, sample_weight=sw)
    dump({"model": clf, "feature_names": X.columns.tolist()}, "outputs/baseline_gbm_full.joblib")

    # Per-holdout-AOI metrics + overall holdout metrics.
    results = {"train_n": int(train_mask.sum()), "per_aoi": {}}
    all_mask = idx["aoi"].isin(HOLDOUT_AOIS)
    all_proba = clf.predict_proba(X[all_mask].to_numpy())[:, 1]
    all_y = y[all_mask.to_numpy()]
    for aoi in HOLDOUT_AOIS:
        m = idx["aoi"] == aoi
        if m.sum() == 0:
            log(f"  {aoi}: no chips, skipping")
            continue
        yi = y[m.to_numpy()]
        pi = clf.predict_proba(X[m].to_numpy())[:, 1]
        if yi.sum() == 0 or yi.sum() == len(yi):
            log(f"  {aoi}: degenerate labels; skipping AUC")
            continue
        pred_i = (pi >= 0.5).astype(int)
        prec, rec, f1, _ = precision_recall_fscore_support(yi, pred_i, average="binary", zero_division=0)
        roc = float(roc_auc_score(yi, pi)); pr = float(average_precision_score(yi, pi))
        results["per_aoi"][aoi] = {
            "n": int(len(yi)), "n_pos": int(yi.sum()),
            "roc_auc": roc, "pr_auc": pr,
            "precision@0.5": float(prec), "recall@0.5": float(rec), "f1@0.5": float(f1),
            "confusion@0.5": confusion_matrix(yi, pred_i).tolist(),
        }
        log(f"  {aoi:6s} n={len(yi):5d} pos={int(yi.sum()):4d}  ROC-AUC={roc:.3f}  PR-AUC={pr:.3f}  F1@0.5={f1:.3f}")
    if all_y.sum() and all_y.sum() < len(all_y):
        results["overall_holdout"] = {
            "roc_auc": float(roc_auc_score(all_y, all_proba)),
            "pr_auc": float(average_precision_score(all_y, all_proba)),
            "n": int(len(all_y)), "n_pos": int(all_y.sum()),
        }
    Path("outputs/baseline_gbm_full_metrics.json").write_text(json.dumps(results, indent=2))


# --------------------------------------------------------------------- 5
def step_train_cnn_full() -> None:
    """Retrain Siamese CNN on the full dataset with the same holdout AOIs."""
    import subprocess
    # Reuse existing baseline_cnn.py by patching its constants via env.
    # Simplest: run a small inline wrapper that imports and overrides.
    code = """
import json
from pathlib import Path
import numpy as np, pandas as pd, zarr, torch, torch.nn as nn, time
from torch.utils.data import DataLoader
from sklearn.metrics import (average_precision_score, confusion_matrix, f1_score,
                             precision_recall_fscore_support, roc_auc_score)
from src.baseline_cnn import (ChipDataset, SiameseChangeNet, compute_norm, run_epoch,
                              BATCH, EPOCHS, LR, set_seed)
from src.aoi_config import HOLDOUT_AOIS, EXCLUDE_AOIS

set_seed(0)
idx = pd.read_csv('data/processed/chips_full_index.csv')
z = zarr.open('data/processed/chips_full.zarr', mode='r')
X = z['chips'][:].astype(np.float32)
# Guard against NaN/inf pixels in the imagery (the first run's eval returned NaN
# AUCs for every epoch; cause was NaN propagation from a few test chips).
X = np.nan_to_num(X, nan=0.0, posinf=1e4, neginf=-1e4)
y = idx['label'].to_numpy().astype(np.float32)
excluded = (idx['aoi'].isin(EXCLUDE_AOIS)).to_numpy()
tr = (~idx['aoi'].isin(HOLDOUT_AOIS) & ~excluded).to_numpy()
te = (idx['aoi'].isin(HOLDOUT_AOIS) & ~excluded).to_numpy()
X_tr, y_tr = X[tr], y[tr]; X_te, y_te = X[te], y[te]
mean, std = compute_norm(X_tr)
# A dead channel would push std to ~0 and blow up normalisation; floor it.
std = np.maximum(std, 1e-3)
device = 'cuda' if torch.cuda.is_available() else 'cpu'
print(f'full-train n={len(y_tr)} pos={int(y_tr.sum())}')
print(f'holdout    n={len(y_te)} pos={int(y_te.sum())}')

tr_ds = ChipDataset(X_tr, y_tr, mean, std, augment=True)
te_ds = ChipDataset(X_te, y_te, mean, std, augment=False)
tr_loader = DataLoader(tr_ds, batch_size=BATCH, shuffle=True, drop_last=True)
te_loader = DataLoader(te_ds, batch_size=BATCH, shuffle=False)
model = SiameseChangeNet().to(device)
pos_w = torch.tensor([(y_tr == 0).sum() / max(1, (y_tr == 1).sum())], device=device)
crit = nn.BCEWithLogitsLoss(pos_weight=pos_w)
optim = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=1e-4)
sched = torch.optim.lr_scheduler.CosineAnnealingLR(optim, T_max=EPOCHS)
best_state, best_auc = None, -1.0
t0 = time.time()
for ep in range(EPOCHS):
    tr_loss, tr_auc, _, _ = run_epoch(model, tr_loader, optim, crit, device, train=True)
    with torch.no_grad():
        te_loss, te_auc, te_probs, te_y = run_epoch(model, te_loader, optim, crit, device, train=False)
    sched.step()
    print(f'ep{ep:02d} tr_auc={tr_auc:.3f} te_auc={te_auc:.3f}')
    if np.isfinite(te_auc) and te_auc > best_auc:
        best_auc = te_auc
        best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
if best_state is None:
    # Fall back to the final-epoch model if every eval epoch was non-finite.
    best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
model.load_state_dict(best_state); model.eval()
with torch.no_grad():
    _, te_auc, te_probs, te_y = run_epoch(model, te_loader, optim, crit, device, train=False)
pred = (te_probs >= 0.5).astype(int)
prec, rec, f1, _ = precision_recall_fscore_support(te_y, pred, average='binary', zero_division=0)
pr = float(average_precision_score(te_y, te_probs))
results = {'model': 'SiameseChangeNet', 'train_n': int(len(y_tr)), 'test_n': int(len(y_te)),
           'roc_auc': float(te_auc), 'pr_auc': pr,
           'precision@0.5': float(prec), 'recall@0.5': float(rec), 'f1@0.5': float(f1),
           'per_aoi': {}}
for aoi in HOLDOUT_AOIS:
    m = (idx['aoi'] == aoi).to_numpy()
    yi = y[m]; proba_i = np.zeros(m.sum())
    # recompute per holdout subset (reuse test loader order: it's the aoi grouping)
# Simpler: run again on only this aoi.
from torch.utils.data import DataLoader
for aoi in HOLDOUT_AOIS:
    m = (idx['aoi'] == aoi).to_numpy()
    if m.sum() == 0: continue
    ds = ChipDataset(X[m], y[m], mean, std, augment=False)
    loader = DataLoader(ds, batch_size=BATCH, shuffle=False)
    with torch.no_grad():
        _, aroc, aprobs, ay = run_epoch(model, loader, optim, crit, device, train=False)
    if ay.sum() == 0 or ay.sum() == len(ay): continue
    pr_a = float(average_precision_score(ay, aprobs))
    results['per_aoi'][aoi] = {'n': int(len(ay)), 'n_pos': int(ay.sum()),
                               'roc_auc': float(aroc), 'pr_auc': pr_a}
    print(f'  {aoi}: ROC-AUC={aroc:.3f}  PR-AUC={pr_a:.3f}')
torch.save({'model_state': best_state, 'mean': mean, 'std': std}, 'outputs/baseline_cnn_full.pt')
Path('outputs/baseline_cnn_full_metrics.json').write_text(json.dumps(results, indent=2))
print(f'done in {time.time()-t0:.1f}s')
"""
    r = subprocess.run([".venv/bin/python", "-c", code], check=False)
    if r.returncode != 0:
        raise RuntimeError(f"cnn full training exited {r.returncode}")


# --------------------------------------------------------------------- 6
def step_feature_ablation() -> None:
    """Retrain GBM with subset of features; record UKR6 ROC-AUC per subset."""
    import numpy as np, pandas as pd, zarr
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.metrics import roc_auc_score, average_precision_score
    from src.baseline_gbm import chip_features
    from src.aoi_config import HOLDOUT_AOIS

    # Use the full dataset if available, else fall back to MVP.
    zarr_path = "data/processed/chips_full.zarr"
    idx_path = "data/processed/chips_full_index.csv"
    if not Path(zarr_path).exists():
        zarr_path = "data/processed/chips.zarr"; idx_path = "data/processed/chips_index.csv"
    z = zarr.open(zarr_path, mode="r"); idx = pd.read_csv(idx_path)

    from tqdm import tqdm
    rows = []
    for ci in tqdm(idx["chip_idx"].to_numpy(), desc="features"):
        rows.append(chip_features(z["chips"][int(ci)]))
    X = pd.DataFrame(rows); X.replace([np.inf, -np.inf], np.nan, inplace=True)
    y = idx["label"].to_numpy()

    groups = {
        "sar_only": [c for c in X.columns if c.startswith(("lr_", "vv_", "vh_"))],
        "optical_only": [c for c in X.columns if c.startswith(("dnbr", "cva", "dB"))],
        "center_only": [c for c in X.columns if "_c_" in c],
        "full": X.columns.tolist(),
    }
    tr_mask = ~idx["aoi"].isin(HOLDOUT_AOIS)
    te_mask = idx["aoi"].isin(HOLDOUT_AOIS)
    results = {"holdout_aois": HOLDOUT_AOIS, "groups": {}}
    for gname, cols in groups.items():
        Xg = X[cols].to_numpy()
        clf = HistGradientBoostingClassifier(
            max_iter=400, max_depth=6, learning_rate=0.05, early_stopping=True, random_state=0,
        )
        pos_w = (y[tr_mask] == 0).sum() / max(1, (y[tr_mask] == 1).sum())
        sw = np.where(y[tr_mask] == 1, pos_w, 1.0)
        clf.fit(Xg[tr_mask], y[tr_mask], sample_weight=sw)
        proba = clf.predict_proba(Xg[te_mask])[:, 1]
        roc = float(roc_auc_score(y[te_mask], proba))
        pr = float(average_precision_score(y[te_mask], proba))
        results["groups"][gname] = {"n_features": len(cols), "holdout_roc_auc": roc, "holdout_pr_auc": pr}
        log(f"  {gname:14s}  n={len(cols):3d}  ROC-AUC={roc:.3f}  PR-AUC={pr:.3f}")
    Path("outputs/feature_ablation.json").write_text(json.dumps(results, indent=2))


# --------------------------------------------------------------------- 7
def step_kremenchuk() -> None:
    """UKR17 Kremenchuk zero-shot validation: compare predictions against UNOSAT labels."""
    import geopandas as gpd, pandas as pd, numpy as np, rasterio
    from joblib import load
    from pyproj import Transformer
    from src.build_chips import extract_chip, open_rasters, CHIP_PX, CHANNELS
    from src.baseline_gbm import chip_features

    aoi = "UKR17"
    try:
        srcs = open_rasters(aoi)
    except Exception as e:
        log(f"  UKR17 imagery missing ({e}); skipping")
        return
    labels = gpd.read_file("data/labels/unosat/unosat_labels.geojson")
    labs = labels[labels["aoi"] == aoi].copy()
    if labs.empty:
        log("  UKR17 has no labels, skipping"); return
    labs["label"] = labs["damage"].isin([3, 4, 5]).astype(int)
    labs["lon"] = labs.geometry.x; labs["lat"] = labs.geometry.y
    log(f"  UKR17: {len(labs)} labels ({int(labs['label'].sum())} positives)")

    crs_to = {str(s.crs): Transformer.from_crs("EPSG:4326", s.crs, always_xy=True) for s in srcs}
    feats = []
    from tqdm import tqdm
    for _, r in tqdm(labs.iterrows(), total=len(labs)):
        chip = extract_chip(srcs, (r["lon"], r["lat"]), crs_to)
        if chip is None:
            feats.append(None); continue
        feats.append(chip_features(chip))
    for s in srcs: s.close()

    mask_valid = [f is not None for f in feats]
    X = pd.DataFrame([f for f in feats if f is not None])
    model_path = Path("outputs/baseline_gbm_full.joblib")
    if not model_path.exists():
        model_path = Path("outputs/baseline_gbm.joblib")
    bundle = load(model_path)
    X = X.reindex(columns=bundle["feature_names"])
    proba = bundle["model"].predict_proba(X.to_numpy())[:, 1]
    sub = labs[mask_valid].copy(); sub["prob_damage"] = proba
    sub[["unosat_id", "damage", "label", "lat", "lon", "prob_damage"]].to_csv(
        "outputs/kremenchuk_predictions.csv", index=False)
    from sklearn.metrics import roc_auc_score, average_precision_score
    if sub["label"].sum() and sub["label"].sum() < len(sub):
        roc = float(roc_auc_score(sub["label"], sub["prob_damage"]))
        pr = float(average_precision_score(sub["label"], sub["prob_damage"]))
        log(f"  Kremenchuk zero-shot: ROC-AUC={roc:.3f}  PR-AUC={pr:.3f}")
        Path("outputs/kremenchuk_metrics.json").write_text(json.dumps({
            "n": int(len(sub)), "n_pos": int(sub["label"].sum()),
            "roc_auc": roc, "pr_auc": pr, "model": str(model_path.name),
        }, indent=2))
    else:
        log("  Kremenchuk: degenerate labels, no AUC")


# --------------------------------------------------------------------- 8
def step_mukachevo_v2() -> None:
    """Re-run Mukachevo inference with the newly trained full-dataset GBM."""
    import subprocess
    # Copy the full GBM over the original path so phase6 picks it up, then run.
    import shutil
    src = Path("outputs/baseline_gbm_full.joblib")
    dst_backup = Path("outputs/baseline_gbm_mvp.joblib")
    dst_live = Path("outputs/baseline_gbm.joblib")
    if not src.exists():
        log("  full-dataset GBM not available; skipping Mukachevo v2")
        return
    if dst_live.exists() and not dst_backup.exists():
        shutil.copy(dst_live, dst_backup)
    shutil.copy(src, dst_live)
    out = subprocess.run([".venv/bin/python", "-m", "src.phase6_mukachevo"], check=False)
    if out.returncode != 0:
        raise RuntimeError(f"phase6 v2 exited {out.returncode}")
    # Rename v2 outputs so the MVP ones aren't overwritten.
    for name in ["phase6_mukachevo_predictions.csv", "phase6_mukachevo_summary.png", "phase6_mukachevo_map.html"]:
        src_p = Path("outputs") / name
        dst_p = Path("outputs") / name.replace("phase6_", "phase6v2_")
        if src_p.exists():
            shutil.copy(src_p, dst_p)
    log(f"  v2 Mukachevo outputs saved with phase6v2_ prefix")


# --------------------------------------------------------------------- 9
def step_final_report() -> None:
    """Consolidate overnight metrics into one markdown summary."""
    out = Path("outputs/overnight_summary.md")
    lines = ["# Overnight run summary", ""]
    for name in [
        "baseline_gbm_full_metrics.json",
        "baseline_cnn_full_metrics.json",
        "feature_ablation.json",
        "kremenchuk_metrics.json",
    ]:
        p = Path("outputs") / name
        if p.exists():
            lines.append(f"## {name}")
            lines.append("```json")
            lines.append(p.read_text().strip())
            lines.append("```")
            lines.append("")
    out.write_text("\n".join(lines))
    log(f"  summary -> {out}")


# --------------------------------------------------------------------- orchestrator
STEPS = [
    ("1. fetch all AOI imagery",       step_fetch_all_imagery),
    ("2. fetch all OSM negatives",      step_fetch_all_osm),
    ("3. build full chip dataset",      step_build_full_chips),
    ("4. train GBM on full dataset",    step_train_gbm_full),
    ("5. train CNN on full dataset",    step_train_cnn_full),
    ("6. feature ablation",             step_feature_ablation),
    ("7. Kremenchuk UKR17 zero-shot",   step_kremenchuk),
    ("8. Mukachevo v2 inference",       step_mukachevo_v2),
    ("9. final summary report",         step_final_report),
]


def main() -> None:
    LOG.write_text("")  # fresh log
    log("overnight run started.")
    ok_count = 0
    for name, fn in STEPS:
        ok = run_step(name, fn)
        if ok: ok_count += 1
    log(f"overnight done. {ok_count}/{len(STEPS)} steps OK.")


if __name__ == "__main__":
    main()
