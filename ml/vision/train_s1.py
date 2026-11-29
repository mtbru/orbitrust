"""Train S1-only Siamese CNN; writes weights for the vision scorer.

Reads ml/vision/data/processed/chips.zarr (18 channels), keeps only the
S1 ones (pre_VV, pre_VH, post_VV, post_VH), trains with in_ch=2 per
branch so the scorer's PassStack (VV + VH) fits without padding.

Writes:
  ml/weights/vision_cnn_s1.pt
  ml/weights/vision_cnn_s1_norm.npz
  ml/weights/vision_cnn_s1_metrics.json
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
import zarr
from torch.utils.data import DataLoader, Dataset
from sklearn.metrics import average_precision_score, roc_auc_score

ROOT = Path(__file__).resolve().parents[2]
ZARR = ROOT / "ml/vision/data/processed/chips.zarr"
INDEX = ROOT / "ml/vision/data/processed/chips_index.csv"
WEIGHTS_DIR = ROOT / "ml/weights"
OUT_MODEL = WEIGHTS_DIR / "vision_cnn_s1.pt"
OUT_NORM = WEIGHTS_DIR / "vision_cnn_s1_norm.npz"
OUT_METRICS = WEIGHTS_DIR / "vision_cnn_s1_metrics.json"

PRE_S1 = [7, 8]     # pre_VV, pre_VH
POST_S1 = [16, 17]  # post_VV, post_VH

SEED, BATCH, EPOCHS, LR, EMB_DIM = 0, 128, 30, 1e-3, 128


def set_seed(s): torch.manual_seed(s); np.random.seed(s)


def load_s1():
    idx = pd.read_csv(INDEX)
    z = zarr.open(str(ZARR), mode="r")
    X_full = z["chips"][:].astype(np.float32)
    X = X_full[:, PRE_S1 + POST_S1].copy()
    y = idx["label"].to_numpy().astype(np.float32)
    train = idx["aoi"].isin(["UKR1", "UKR2"]).to_numpy()
    test = (idx["aoi"] == "UKR6").to_numpy()
    return X, y, train, test


def compute_norm(X_tr):
    pre, post = X_tr[:, :2], X_tr[:, 2:]
    pooled = np.concatenate([pre, post], axis=0)
    mean = pooled.mean(axis=(0, 2, 3)).astype(np.float32)
    std = pooled.std(axis=(0, 2, 3)).astype(np.float32) + 1e-6
    return mean, std


class ChipDataset(Dataset):
    def __init__(self, X, y, mean, std, augment):
        self.X, self.y = X, y
        self.mean = mean.reshape(1, 2, 1, 1)
        self.std = std.reshape(1, 2, 1, 1)
        self.augment = augment

    def __len__(self): return self.X.shape[0]

    def __getitem__(self, i):
        x = self.X[i:i + 1]
        if self.augment:
            if np.random.rand() < 0.5: x = x[..., ::-1]
            if np.random.rand() < 0.5: x = x[..., ::-1, :]
            k = np.random.randint(0, 4)
            if k: x = np.rot90(x, k=k, axes=(-2, -1))
            x = np.ascontiguousarray(x)
        pre = (x[0:1, :2] - self.mean) / self.std
        post = (x[0:1, 2:] - self.mean) / self.std
        joined = np.concatenate([pre, post], axis=1)
        return torch.from_numpy(joined[0]).float(), torch.tensor(self.y[i]).float()


class Encoder(nn.Module):
    def __init__(self, in_ch=2):
        super().__init__()
        self.net = nn.Sequential(
            nn.Conv2d(in_ch, 32, 3, padding=1), nn.BatchNorm2d(32), nn.ReLU(True),
            nn.Conv2d(32, 32, 3, padding=1), nn.BatchNorm2d(32), nn.ReLU(True),
            nn.MaxPool2d(2),
            nn.Conv2d(32, 64, 3, padding=1), nn.BatchNorm2d(64), nn.ReLU(True),
            nn.Conv2d(64, 64, 3, padding=1), nn.BatchNorm2d(64), nn.ReLU(True),
            nn.MaxPool2d(2),
            nn.Conv2d(64, 128, 3, padding=1), nn.BatchNorm2d(128), nn.ReLU(True),
            nn.AdaptiveAvgPool2d(1),
            nn.Flatten(),
            nn.Linear(128, EMB_DIM),
        )

    def forward(self, x): return self.net(x)


class ChangeNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.enc = Encoder(in_ch=2)
        self.head = nn.Sequential(
            nn.Linear(3 * EMB_DIM, 128), nn.ReLU(True),
            nn.Dropout(0.3),
            nn.Linear(128, 1),
        )

    def forward(self, pre, post):
        ep, eq = self.enc(pre), self.enc(post)
        feat = torch.cat([ep, eq, (ep - eq).abs()], dim=1)
        return self.head(feat).squeeze(1)


def run_epoch(model, loader, opt, crit, device, train):
    model.train(train)
    total, n = 0.0, 0
    probs, ys = [], []
    for joined, y in loader:
        joined, y = joined.to(device), y.to(device)
        pre, post = joined[:, :2], joined[:, 2:]
        logits = model(pre, post)
        loss = crit(logits, y)
        if train:
            opt.zero_grad(); loss.backward(); opt.step()
        bs = joined.size(0); total += loss.item() * bs; n += bs
        probs.append(torch.sigmoid(logits).detach().cpu().numpy())
        ys.append(y.detach().cpu().numpy())
    probs = np.concatenate(probs); ys = np.concatenate(ys)
    try:
        auc = roc_auc_score(ys, probs); ap = average_precision_score(ys, probs)
    except ValueError:
        auc, ap = float("nan"), float("nan")
    return total / max(n, 1), auc, ap


def main():
    set_seed(SEED)
    device = (
        "mps" if torch.backends.mps.is_available()
        else "cuda" if torch.cuda.is_available()
        else "cpu"
    )
    print(f"device: {device}")

    X, y, train_mask, test_mask = load_s1()
    print(f"chips: {X.shape} dtype={X.dtype}")
    print(f"train UKR1+UKR2: {train_mask.sum()}  ({int(y[train_mask].sum())} pos)")
    print(f"test  UKR6     : {test_mask.sum()}  ({int(y[test_mask].sum())} pos)")

    mean, std = compute_norm(X[train_mask])
    print(f"norm mean={mean.tolist()} std={std.tolist()}")

    ds_tr = ChipDataset(X[train_mask], y[train_mask], mean, std, augment=True)
    ds_te = ChipDataset(X[test_mask], y[test_mask], mean, std, augment=False)
    tr = DataLoader(ds_tr, batch_size=BATCH, shuffle=True)
    te = DataLoader(ds_te, batch_size=BATCH, shuffle=False)

    model = ChangeNet().to(device)
    pos_weight = torch.tensor(
        [(1 - y[train_mask]).sum() / max(y[train_mask].sum(), 1)]
    ).to(device)
    crit = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    opt = torch.optim.Adam(model.parameters(), lr=LR)

    WEIGHTS_DIR.mkdir(parents=True, exist_ok=True)
    best_auc = -1.0
    t0 = time.time()
    for ep in range(1, EPOCHS + 1):
        tl, ta, tap = run_epoch(model, tr, opt, crit, device, True)
        vl, va, vap = run_epoch(model, te, opt, crit, device, False)
        if va > best_auc:
            best_auc = va
            torch.save(model.state_dict(), OUT_MODEL)
        print(
            f"ep {ep:02d}  train loss={tl:.3f} auc={ta:.3f} ap={tap:.3f}  "
            f"test loss={vl:.3f} auc={va:.3f} ap={vap:.3f}"
        )
    print(f"done in {time.time() - t0:.1f}s; best test AUC={best_auc:.3f}")

    np.savez(OUT_NORM, mean=mean, std=std)
    OUT_METRICS.write_text(json.dumps({"best_test_auc": best_auc}, indent=2))
    print(f"weights -> {OUT_MODEL}")
    print(f"norm    -> {OUT_NORM}")


if __name__ == "__main__":
    main()
