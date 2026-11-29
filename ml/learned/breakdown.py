"""
AUC of each trained variant split by the kind of negative, with and
without its Sentinel-2 channels, and of two plain statistics.

"after" negatives are undamaged buildings on "after" passes; "before"
negatives are the damaged points on normal passes. Blanking sets every
S2 channel to 0, as for a pass without a clear Sentinel-2 image.

Usage:
    python ml/learned/breakdown.py [--roles validation,test]
"""

import sys
import json
import argparse

import torch
import numpy as np
from sklearn.metrics import roc_auc_score

import variants
from orbitrust import learned

PLAIN = ["departure 3x3 mean", "S2 dNBR at the centre"]


def parts(data):
    """Positives, "after" negatives and "before" negatives."""
    after = data["kind"] == "after"
    positive = after & np.isin(data["damage"], variants.POSITIVES)
    negative_after = after & np.isin(data["damage"], [0, 6])
    negative_before = data["kind"] == "before"
    return positive, negative_after, negative_before


def aucs(scores, positive, negative_after, negative_before):
    out = {}
    for name, negative in [
        ["all", negative_after | negative_before],
        ["vs after", negative_after],
        ["vs before", negative_before],
    ]:
        chosen = positive | negative
        out[name] = round(float(roc_auc_score(positive[chosen], scores[chosen])), 4)
    return out


def plain(data):
    h = learned.HALF
    x = data["x"].astype("float32")
    block = np.abs(x[:, :2, h - 1 : h + 2, h - 1 : h + 2]).max(axis=1).mean(axis=(1, 2))
    burn = -x[:, 2 + 4, h, h]
    return {PLAIN[0]: block, PLAIN[1]: burn}


def model_scores(name, data, blank):
    setup = variants.VARIANTS[name]
    channels = variants.S1_CHANNELS + (variants.S2_CHANNELS if setup["s2"] else 0)
    net = learned.Net(channels, setup["size"])
    net.load_state_dict(torch.load(variants.train.WEIGHTS / f"cnn_{name}.pt"))
    net.eval()
    x = data["x"].astype("float32")
    if blank:
        x = x.copy()
        x[:, variants.S1_CHANNELS :] = 0.0
    return learned.predict(net, x[:, :channels])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    parser.add_argument("--roles", default="validation,test")
    parser.add_argument("--folder", default="learned-v2")
    args = parser.parse_args(argv)

    split = json.loads(variants.train.SPLIT.read_text(encoding="utf-8"))
    out = {}
    for role in args.roles.split(","):
        data = variants.load(args.folder, split[role], True)
        positive, negative_after, negative_before = parts(data)
        rows = {}
        for label, scores in plain(data).items():
            rows[label] = aucs(scores, positive, negative_after, negative_before)
        for name, setup in variants.VARIANTS.items():
            rows[name] = aucs(
                model_scores(name, data, False), positive, negative_after, negative_before
            )
            if setup["s2"]:
                rows[f"{name}, S2 blanked"] = aucs(
                    model_scores(name, data, True), positive, negative_after, negative_before
                )
        out[role] = rows
        for label, found in rows.items():
            print(role, f"{label:24s}", found, file=sys.stderr)
    (variants.OUT.parent / "breakdown.json").write_text(json.dumps(out, indent=1), "utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
