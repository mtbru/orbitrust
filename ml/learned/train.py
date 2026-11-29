"""
Train cnn_c12 or cnn_c14 on the windows of build_windows.py.

Both see the same windows and settings; only the positives differ.
cnn_c12 takes "after" windows of UNOSAT classes 1 and 2, cnn_c14 those
of classes 1 to 4. Negatives for both: "after" windows at OSM buildings
without a UNOSAT point (class 0) and at class 6 points, and every
"before" window. "after" windows of other classes are left out.
In the loss, positives carry half the weight and each kind of negative
a quarter (weights_of).

The epoch is chosen on the validation area by one target for both
models, classes 1 and 2 against the negatives; the test areas are
never read.

Usage:
    python ml/learned/train.py --model c12
"""

import sys
import json
import time
import argparse
import subprocess
from pathlib import Path

import torch
import numpy as np
from torch import nn
from sklearn.metrics import roc_auc_score

from orbitrust import learned
from orbitrust.config import settings

ROOT = Path(__file__).resolve().parents[2]
SPLIT = ROOT / "ml" / "split.json"
WEIGHTS = ROOT / "ml" / "weights"
POSITIVES = {"c12": [1, 2], "c14": [1, 2, 3, 4]}
NEGATIVE_CLASSES = [0, 6]
EPOCHS = 15
BATCH = 512
RATE = 5e-4
DECAY = 1e-3
SEED = 2022
HOT_C = 85
COOL_C = 78
WAIT_S = 15


def load(areas):
    parts = []
    for aoi in areas:
        path = settings().cache / "learned" / f"{aoi}.npz"
        if path.exists():
            found = np.load(path)
            parts.append({key: found[key] for key in found.files})
    return {key: np.concatenate([part[key] for part in parts]) for key in parts[0]}


def labelled(data, positives):
    """Windows and labels for one positive set; others left out."""
    after = data["kind"] == "after"
    positive = after & np.isin(data["damage"], positives)
    negative = (after & np.isin(data["damage"], NEGATIVE_CLASSES)) | (data["kind"] == "before")
    chosen = positive | negative
    return data["x"][chosen].astype("float32"), positive[chosen].astype("float32")


def weights_of(data, positives):
    """
    Sample weights: positives carry half the total, "after" negatives
    and "before" negatives a quarter each, so neither kind of negative
    dominates.
    """
    after = data["kind"] == "after"
    positive = after & np.isin(data["damage"], positives)
    negative_after = after & np.isin(data["damage"], NEGATIVE_CLASSES)
    negative_before = data["kind"] == "before"
    chosen = positive | negative_after | negative_before
    out = np.zeros(len(positive), dtype="float32")
    for group, share in [[positive, 0.5], [negative_after, 0.25], [negative_before, 0.25]]:
        out[group] = share * len(out[chosen]) / max(group.sum(), 1)
    return out[chosen]


def gpu_temperature():
    try:
        found = subprocess.run(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return found.stdout.strip().split(".")[0]
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def cool_down():
    """Wait while the GPU is above HOT_C, until it is below COOL_C."""
    reading = gpu_temperature()
    if not reading.isdigit() or int(reading) < HOT_C:
        return
    while reading.isdigit() and int(reading) >= COOL_C:
        print(f"  GPU {reading} C, pausing", file=sys.stderr)
        time.sleep(WAIT_S)
        reading = gpu_temperature()


def flipped(batch):
    """
    Each window mirrored left-right and up-down with probability 1/2.

    No quarter turns: the radar looks east or west, never north.
    """
    for axis in [-1, -2]:
        chosen = torch.rand(len(batch), device=batch.device) < 0.5
        batch = torch.where(chosen[:, None, None, None], batch.flip(axis), batch)
    return batch


def epoch(net, x, y, w, optimiser, loss):
    net.train()
    order = torch.randperm(len(x), device=x.device)
    total = 0.0
    for start in range(0, len(x), BATCH):
        index = order[start : start + BATCH]
        batch = flipped(x[index])
        optimiser.zero_grad()
        value = (loss(net(batch), y[index]) * w[index]).mean()
        value.backward()
        optimiser.step()
        total += value.item() * len(index)
    return total / len(x)


def evaluate(net, x, y):
    net.eval()
    scores = learned.predict(net, x)
    return float(roc_auc_score(y, scores))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--model", choices=sorted(POSITIVES), required=True)
    parser.add_argument("--threads", type=int, default=4, help="CPU threads for torch")
    args = parser.parse_args(argv)

    torch.set_num_threads(args.threads)
    torch.manual_seed(SEED)
    np.random.seed(SEED)
    split = json.loads(SPLIT.read_text(encoding="utf-8"))
    train_data = load(split["train"])
    train_x, train_y = labelled(train_data, POSITIVES[args.model])
    train_w = weights_of(train_data, POSITIVES[args.model])
    valid_x, valid_y = labelled(load(split["validation"]), POSITIVES["c12"])
    print(
        f"{args.model}: train {len(train_y)} windows ({int(train_y.sum())} positive),"
        f" validation {len(valid_y)} ({int(valid_y.sum())} positive), GPU {gpu_temperature()} C",
        file=sys.stderr,
    )

    device = learned.device()
    x = torch.from_numpy(train_x).to(device)
    y = torch.from_numpy(train_y).to(device)
    net = learned.Net().to(device)
    w = torch.from_numpy(train_w).to(device)
    loss = nn.BCEWithLogitsLoss(reduction="none")
    optimiser = torch.optim.Adam(net.parameters(), lr=RATE, weight_decay=DECAY)

    WEIGHTS.mkdir(parents=True, exist_ok=True)
    path = WEIGHTS / f"cnn_{args.model}.pt"
    history = []
    best = -1.0
    started = time.time()
    for number in range(1, EPOCHS + 1):
        cool_down()
        value = epoch(net, x, y, w, optimiser, loss)
        score = evaluate(net, valid_x, valid_y)
        history.append(
            {"epoch": number, "loss": round(value, 4), "validation_auc": round(score, 4)}
        )
        if score > best:
            best = score
            torch.save(net.state_dict(), path)
        print(f"  epoch {number:2d} loss {value:.4f} validation AUC {score:.4f}", file=sys.stderr)
    seconds = round(time.time() - started, 1)

    commit = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT
    ).stdout.strip()
    note = [
        f"cnn_{args.model}: orbitrust.learned.Net on {learned.WINDOW} by {learned.WINDOW} windows",
        "of signed VV and VH departures (30 m cells), built by ml/learned/build_windows.py.",
        f"Positives: 'after' windows of UNOSAT classes {POSITIVES[args.model]}.",
        "Negatives: 'after' windows at OSM buildings without a point and class 6 points,",
        "and 'before' windows at every point of classes 1 to 4.",
        f"Split: ml/split.json; train {split['train']}, epoch chosen on {split['validation']}",
        "by the AUC of classes 1 and 2; test areas never read.",
        f"Train {len(train_y)} windows ({int(train_y.sum())} positive); best validation AUC",
        f"{best:.4f}; {EPOCHS} epochs in {seconds} s on {device}; commit {commit}.",
    ]
    (WEIGHTS / f"cnn_{args.model}.pt.txt").write_text("\n".join(note) + "\n", encoding="utf-8")
    metrics = {"best_validation_auc": round(best, 4), "seconds": seconds, "history": history}
    (WEIGHTS / f"cnn_{args.model}_metrics.json").write_text(
        json.dumps(metrics, indent=1), encoding="utf-8"
    )
    print(
        f"best validation AUC {best:.4f} in {seconds} s, GPU {gpu_temperature()} C",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
