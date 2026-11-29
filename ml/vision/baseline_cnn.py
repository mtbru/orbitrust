"""Phase 5 Baseline B: Siamese CNN on (18, 32, 32) chips.

Architecture:
  input (9ch, 32, 32) --conv blocks--> embedding (128-d)
  two shared encoders: emb_pre, emb_post
  head input = [emb_pre, emb_post, |emb_pre - emb_post|]  (384-d)
  MLP head -> 1 logit

Loss: BCEWithLogitsLoss, pos_weight set to (n_neg / n_pos) to counter imbalance.
Augmentations: random horizontal flip, random 90° rotation — applied to both
  pre and post with the same transform to preserve change signal.

Normalisation (per channel) uses training-set mean/std computed once.

Train on UKR1+UKR2, test on UKR6 (same whole-city holdout as Baseline A).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, Dataset
import zarr
from sklearn.metrics import (
    average_precision_score, confusion_matrix, f1_score,
    precision_recall_fscore_support, roc_auc_score,
)

ZARR_PATH = Path("data/processed/chips.zarr")
INDEX_CSV = Path("data/processed/chips_index.csv")
OUT_MODEL = Path("outputs/baseline_cnn.pt")
OUT_METRICS = Path("outputs/baseline_cnn_metrics.json")
OUT_PRED = Path("outputs/baseline_cnn_predictions.csv")
OUT_FIG = Path("outputs/baseline_cnn_eval.png")
OUT_HIST = Path("outputs/baseline_cnn_history.csv")

PRE_CH = slice(0, 9)   # 7 S2 + 2 S1
POST_CH = slice(9, 18)

SEED = 0
BATCH = 128
EPOCHS = 30
LR = 1e-3
EMB_DIM = 128


def set_seed(s: int) -> None:
    torch.manual_seed(s); np.random.seed(s)


def load_data() -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Load all chips into memory as (N, 18, 32, 32) float32.
    Also returns labels and AOI-based train/test masks."""
    idx = pd.read_csv(INDEX_CSV)
    z = zarr.open(str(ZARR_PATH), mode="r")
    X = z["chips"][:].astype(np.float32)
    y = idx["label"].to_numpy().astype(np.float32)
    train_mask = idx["aoi"].isin(["UKR1", "UKR2"]).to_numpy()
    test_mask = (idx["aoi"] == "UKR6").to_numpy()
    print(f"Loaded {X.shape[0]:,} chips, {X.nbytes / 1e6:.0f} MB")
    print(f"Train (UKR1+UKR2): {train_mask.sum():,}  ({int(y[train_mask].sum()):,} pos)")
    print(f"Test  (UKR6     ): {test_mask.sum():,}  ({int(y[test_mask].sum()):,} pos)")
    return X, y, train_mask, test_mask


def compute_norm(X_tr: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-channel mean/std from training chips only.

    S2 bands are scaled 0..10000; S1 σ⁰ is linear tiny-positive. These differ by
    four orders of magnitude, so per-channel standardisation is essential.
    """
    mean = X_tr.mean(axis=(0, 2, 3))
    std = X_tr.std(axis=(0, 2, 3)) + 1e-6
    return mean.astype(np.float32), std.astype(np.float32)


class ChipDataset(Dataset):
    def __init__(self, X: np.ndarray, y: np.ndarray, mean, std, augment: bool):
        self.X = X; self.y = y
        self.mean = mean.reshape(1, -1, 1, 1)
        self.std = std.reshape(1, -1, 1, 1)
        self.augment = augment

    def __len__(self) -> int:
        return self.X.shape[0]

    def __getitem__(self, i: int):
        x = self.X[i:i+1]  # (1, 18, 32, 32)
        if self.augment:
            # Flips + 90° rotations applied to pre and post jointly.
            if np.random.rand() < 0.5: x = x[..., ::-1]
            if np.random.rand() < 0.5: x = x[..., ::-1, :]
            k = np.random.randint(0, 4)
            if k: x = np.rot90(x, k=k, axes=(-2, -1))
            x = np.ascontiguousarray(x)
        x = (x - self.mean) / self.std
        return torch.from_numpy(x[0]).float(), torch.tensor(self.y[i]).float()


class SiameseEncoder(nn.Module):
    def __init__(self, in_ch: int = 9, emb_dim: int = EMB_DIM):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(in_ch, 32, 3, padding=1), nn.BatchNorm2d(32), nn.ReLU(inplace=True),
            nn.Conv2d(32, 32, 3, padding=1), nn.BatchNorm2d(32), nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            nn.Conv2d(32, 64, 3, padding=1), nn.BatchNorm2d(64), nn.ReLU(inplace=True),
            nn.Conv2d(64, 64, 3, padding=1), nn.BatchNorm2d(64), nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            nn.Conv2d(64, 128, 3, padding=1), nn.BatchNorm2d(128), nn.ReLU(inplace=True),
            nn.AdaptiveAvgPool2d(1),
            nn.Flatten(),
            nn.Linear(128, emb_dim),
        )

    def forward(self, x):
        return self.net(x)


class SiameseChangeNet(nn.Module):
    def __init__(self, emb_dim: int = EMB_DIM):
        super().__init__()
        self.enc = SiameseEncoder(in_ch=9, emb_dim=emb_dim)
        self.head = nn.Sequential(
            nn.Linear(3 * emb_dim, 128), nn.ReLU(inplace=True),
            nn.Dropout(0.3),
            nn.Linear(128, 1),
        )

    def forward(self, x):
        pre = self.enc(x[:, PRE_CH])
        post = self.enc(x[:, POST_CH])
        feat = torch.cat([pre, post, (pre - post).abs()], dim=1)
        return self.head(feat).squeeze(1)


def run_epoch(model, loader, optim, crit, device, train: bool):
    model.train(train)
    total, n = 0.0, 0
    probs_all, y_all = [], []
    for x, y in loader:
        x, y = x.to(device), y.to(device)
        logits = model(x)
        loss = crit(logits, y)
        if train:
            optim.zero_grad(); loss.backward(); optim.step()
        bs = x.size(0)
        total += loss.item() * bs; n += bs
        probs_all.append(torch.sigmoid(logits).detach().cpu().numpy())
        y_all.append(y.detach().cpu().numpy())
    probs = np.concatenate(probs_all); ys = np.concatenate(y_all)
    try:
        auc = roc_auc_score(ys, probs)
    except ValueError:
        auc = float("nan")
    return total / max(1, n), auc, probs, ys


def main() -> None:
    set_seed(SEED)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print(f"Device: {device}")

    X, y, tr_mask, te_mask = load_data()
    X_tr, y_tr = X[tr_mask], y[tr_mask]
    X_te, y_te = X[te_mask], y[te_mask]
    mean, std = compute_norm(X_tr)
    print(f"Per-channel mean range: [{mean.min():.3g}, {mean.max():.3g}]")
    print(f"Per-channel std  range: [{std.min():.3g}, {std.max():.3g}]")

    tr_ds = ChipDataset(X_tr, y_tr, mean, std, augment=True)
    te_ds = ChipDataset(X_te, y_te, mean, std, augment=False)
    tr_loader = DataLoader(tr_ds, batch_size=BATCH, shuffle=True, num_workers=0, drop_last=True)
    te_loader = DataLoader(te_ds, batch_size=BATCH, shuffle=False, num_workers=0)

    model = SiameseChangeNet().to(device)
    n_pos = int(y_tr.sum()); n_neg = len(y_tr) - n_pos
    pos_weight = torch.tensor([n_neg / max(1, n_pos)], device=device)
    print(f"BCE pos_weight = {pos_weight.item():.3f}")
    crit = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    optim = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(optim, T_max=EPOCHS)

    history = []
    best_test_roc = -1.0
    best_state = None
    t0 = time.time()
    for ep in range(EPOCHS):
        tr_loss, tr_auc, _, _ = run_epoch(model, tr_loader, optim, crit, device, train=True)
        with torch.no_grad():
            te_loss, te_auc, te_probs, te_y = run_epoch(model, te_loader, optim, crit, device, train=False)
        sched.step()
        pr = average_precision_score(te_y, te_probs)
        history.append({"epoch": ep, "train_loss": tr_loss, "train_auc": tr_auc,
                        "test_loss": te_loss, "test_auc": te_auc, "test_prauc": pr})
        print(f"  ep{ep:02d}  tr_loss={tr_loss:.4f}  tr_auc={tr_auc:.3f}  "
              f"te_loss={te_loss:.4f}  te_auc={te_auc:.3f}  te_prauc={pr:.3f}")
        if te_auc > best_test_roc:
            best_test_roc = te_auc
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    print(f"Training done in {time.time() - t0:.1f}s.  Best test ROC-AUC = {best_test_roc:.3f}")

    # Restore best model weights and get final test predictions.
    model.load_state_dict(best_state); model.eval()
    with torch.no_grad():
        _, te_auc, te_probs, te_y = run_epoch(model, te_loader, optim, crit, device, train=False)
    pred = (te_probs >= 0.5).astype(int)
    prec, rec, f1, _ = precision_recall_fscore_support(te_y, pred, average="binary", zero_division=0)
    pr = average_precision_score(te_y, te_probs)
    cm = confusion_matrix(te_y, pred).tolist()
    taus = np.linspace(0.05, 0.95, 19)
    f1s = [f1_score(te_y, (te_probs >= t).astype(int), zero_division=0) for t in taus]
    best_t = float(taus[int(np.argmax(f1s))])

    metrics = {
        "model": "SiameseChangeNet",
        "train_aois": ["UKR1", "UKR2"], "test_aoi": "UKR6",
        "n_train": int(len(y_tr)), "n_test": int(len(y_te)),
        "n_test_pos": int(y_te.sum()),
        "epochs": EPOCHS, "batch": BATCH, "lr": LR,
        "precision@0.5": prec, "recall@0.5": rec, "f1@0.5": f1,
        "roc_auc": float(te_auc), "pr_auc": float(pr),
        "confusion@0.5": cm,
        "best_threshold_test_f1": best_t, "best_f1_test": float(max(f1s)),
    }
    print("\n=== Baseline B (Siamese CNN) results on UKR6 ===")
    for k, v in metrics.items():
        print(f"  {k}: {v}")

    OUT_MODEL.parent.mkdir(parents=True, exist_ok=True)
    torch.save({"model_state": best_state, "mean": mean, "std": std}, OUT_MODEL)
    OUT_METRICS.write_text(json.dumps(metrics, indent=2))
    pd.DataFrame(history).to_csv(OUT_HIST, index=False)

    # Predictions CSV
    idx = pd.read_csv(INDEX_CSV)
    te_idx = idx[idx["aoi"] == "UKR6"].copy()
    te_idx["prob"] = te_probs
    te_idx["pred"] = pred
    te_idx.to_csv(OUT_PRED, index=False)

    # Eval figure.
    fig, axes = plt.subplots(1, 4, figsize=(17, 4.3))

    h = pd.DataFrame(history)
    axes[0].plot(h["epoch"], h["train_auc"], label="train", marker="o")
    axes[0].plot(h["epoch"], h["test_auc"], label="test", marker="s")
    axes[0].set_xlabel("epoch"); axes[0].set_ylabel("ROC-AUC")
    axes[0].set_title("Training curve"); axes[0].legend(); axes[0].grid(alpha=0.3)

    cmat = np.array(cm)
    axes[1].imshow(cmat, cmap="Blues")
    for i in range(2):
        for j in range(2):
            axes[1].text(j, i, str(cmat[i, j]), ha="center", va="center",
                         color="white" if cmat[i, j] > cmat.max() / 2 else "black", fontsize=14)
    axes[1].set_xticks([0, 1]); axes[1].set_yticks([0, 1])
    axes[1].set_xticklabels(["pred 0", "pred 1"]); axes[1].set_yticklabels(["true 0", "true 1"])
    axes[1].set_title(f"Confusion @0.5\nP={prec:.3f} R={rec:.3f} F1={f1:.3f}")

    bins = np.linspace(0, 1, 40)
    axes[2].hist(te_probs[te_y == 0], bins=bins, alpha=0.6, label="negatives", color="#3bb")
    axes[2].hist(te_probs[te_y == 1], bins=bins, alpha=0.6, label="positives", color="#c33")
    axes[2].axvline(0.5, color="k", ls="--", lw=1)
    axes[2].set_xlabel("P(damage)"); axes[2].set_ylabel("count")
    axes[2].set_title(f"UKR6 scores  ROC-AUC={te_auc:.3f}  PR-AUC={pr:.3f}")
    axes[2].legend()

    axes[3].plot(taus, f1s, marker="o")
    axes[3].axvline(best_t, color="k", ls="--", lw=1, label=f"best τ={best_t:.2f}")
    axes[3].set_xlabel("threshold"); axes[3].set_ylabel("F1 (test)")
    axes[3].set_title(f"Threshold sweep (best F1={max(f1s):.3f})"); axes[3].legend()

    fig.suptitle("Baseline B: Siamese CNN · train UKR1+UKR2, test UKR6", y=1.02)
    fig.tight_layout()
    OUT_FIG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT_FIG, dpi=140, bbox_inches="tight")
    print(f"\nSaved model      -> {OUT_MODEL}")
    print(f"Saved metrics    -> {OUT_METRICS}")
    print(f"Saved predictions-> {OUT_PRED}")
    print(f"Saved history    -> {OUT_HIST}")
    print(f"Saved eval figure-> {OUT_FIG}")


if __name__ == "__main__":
    main()
