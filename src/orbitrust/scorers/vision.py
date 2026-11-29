"""Learned computer-vision scorer; dispatches S1-only or S1+S2 per pass.

Two Siamese CNNs sit behind one Scorer. Which one runs for pass i:
  - stack.s2 is None, or the pass's S2 window is too cloudy/NaN
      -> 2-ch S1-only model (ml/weights/vision_cnn_s1.pt).
  - stack.s2 populated and clean enough
      -> 9-ch (7 S2 + 2 S1) model (ml/weights/vision_cnn.pt).

Dispatch is per-pass, never per-mask: scoring different masks of the
same pass with different models would make the building-vs-patches
rank within that pass meaningless.

Per (pass, mask): crop a 32x32 window around the mask centroid from
the group median (pre) and the pass itself (post), stack the channels,
normalise, run the chosen net, sigmoid as the score.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from orbitrust.scoring import PassStack, register

WEIGHTS_DIR = Path(__file__).resolve().parents[3] / "ml" / "weights"
WEIGHTS_S1 = WEIGHTS_DIR / "vision_cnn_s1.pt"
NORM_S1 = WEIGHTS_DIR / "vision_cnn_s1_norm.npz"
WEIGHTS_S2 = WEIGHTS_DIR / "vision_cnn.pt"

WINDOW = 32
EMB_DIM = 128
NAN_FRAC_MAX = 0.10      # above this a pass is too lossy for S2
CLOUD_FRAC_MAX = 0.40    # above this the cloud mask dominates the chip


def _build_net(in_ch: int):
    import torch
    import torch.nn as nn

    class Encoder(nn.Module):
        def __init__(self, ic: int):
            super().__init__()
            self.net = nn.Sequential(
                nn.Conv2d(ic, 32, 3, padding=1), nn.BatchNorm2d(32), nn.ReLU(True),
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

        def forward(self, x):
            return self.net(x)

    class ChangeNet(nn.Module):
        def __init__(self):
            super().__init__()
            self.enc = Encoder(in_ch)
            self.head = nn.Sequential(
                nn.Linear(3 * EMB_DIM, 128), nn.ReLU(True),
                nn.Dropout(0.3),
                nn.Linear(128, 1),
            )

        def forward(self, pre, post):
            ep, eq = self.enc(pre), self.enc(post)
            feat = torch.cat([ep, eq, (ep - eq).abs()], dim=1)
            return self.head(feat).squeeze(1)

    return ChangeNet()


def _mask_center(mask: np.ndarray) -> tuple[int, int]:
    ys, xs = np.where(mask)
    if ys.size == 0:
        h, w = mask.shape
        return h // 2, w // 2
    return int(ys.mean()), int(xs.mean())


def _crop(arr: np.ndarray, cy: int, cx: int) -> np.ndarray:
    h, w = arr.shape[-2:]
    half = WINDOW // 2
    y0, x0 = cy - half, cx - half
    y1, x1 = y0 + WINDOW, x0 + WINDOW
    pad_y0, pad_x0 = max(0, -y0), max(0, -x0)
    pad_y1, pad_x1 = max(0, y1 - h), max(0, x1 - w)
    y0, x0 = max(0, y0), max(0, x0)
    y1, x1 = min(h, y1), min(w, x1)
    out = arr[..., y0:y1, x0:x1]
    if pad_y0 or pad_x0 or pad_y1 or pad_x1:
        pad = [(0, 0)] * (out.ndim - 2) + [(pad_y0, pad_y1), (pad_x0, pad_x1)]
        out = np.pad(out, pad, constant_values=np.nan)
    return out


@register
class Vision:
    name = "vision"

    def __init__(self):
        import torch

        if not WEIGHTS_S1.exists():
            raise FileNotFoundError(
                f"S1-only weights missing at {WEIGHTS_S1}. "
                "Run ml/vision/train_s1.py to produce them."
            )

        self.device = (
            "mps" if torch.backends.mps.is_available()
            else "cuda" if torch.cuda.is_available()
            else "cpu"
        )

        self.model_s1 = _build_net(in_ch=2)
        self.model_s1.load_state_dict(torch.load(WEIGHTS_S1, map_location=self.device))
        self.model_s1.eval().to(self.device)

        if NORM_S1.exists():
            z = np.load(NORM_S1)
            self.mean_s1 = z["mean"].astype(np.float32).reshape(1, 2, 1, 1)
            self.std_s1 = z["std"].astype(np.float32).reshape(1, 2, 1, 1)
        else:
            self.mean_s1 = np.zeros((1, 2, 1, 1), dtype=np.float32)
            self.std_s1 = np.ones((1, 2, 1, 1), dtype=np.float32)

        self._model_s2: object | None = None
        self._pre_mean_s2 = self._pre_std_s2 = None
        self._post_mean_s2 = self._post_std_s2 = None

    def _ensure_s2_model(self) -> None:
        import torch

        if self._model_s2 is not None:
            return
        if not WEIGHTS_S2.exists():
            raise FileNotFoundError(
                f"18-ch weights missing at {WEIGHTS_S2}; cannot dispatch to S1+S2 path"
            )
        bundle = torch.load(WEIGHTS_S2, map_location=self.device, weights_only=False)
        net = _build_net(in_ch=9)
        net.load_state_dict(bundle["model_state"])
        net.eval().to(self.device)
        self._model_s2 = net
        mean = np.asarray(bundle["mean"]).astype(np.float32).reshape(18, 1, 1)
        std = np.asarray(bundle["std"]).astype(np.float32).reshape(18, 1, 1)
        self._pre_mean_s2 = mean[:9].reshape(1, 9, 1, 1)
        self._pre_std_s2 = std[:9].reshape(1, 9, 1, 1)
        self._post_mean_s2 = mean[9:].reshape(1, 9, 1, 1)
        self._post_std_s2 = std[9:].reshape(1, 9, 1, 1)

    def _s2_dispatch(self, stack: PassStack) -> np.ndarray:
        n = stack.vv.shape[0]
        if stack.s2 is None:
            return np.zeros(n, dtype=bool)
        out = np.ones(n, dtype=bool)
        for i in range(n):
            s2_i = stack.s2[i]
            nan_frac = float(np.isnan(s2_i).mean())
            if nan_frac > NAN_FRAC_MAX:
                out[i] = False
                continue
            if stack.s2_cloud is not None:
                cloud_frac = float(stack.s2_cloud[i].mean())
                if cloud_frac > CLOUD_FRAC_MAX:
                    out[i] = False
        return out

    def score(self, stack: PassStack, masks: np.ndarray) -> np.ndarray:
        import torch

        n_passes = stack.vv.shape[0]
        n_masks = masks.shape[0]
        scores = np.zeros((n_passes, n_masks), dtype=np.float32)

        groups = np.array(stack.groups)
        normal = np.array(stack.normal, dtype=bool)

        use_s2 = self._s2_dispatch(stack)
        if use_s2.any():
            self._ensure_s2_model()

        pre_vv: dict[str, np.ndarray] = {}
        pre_vh: dict[str, np.ndarray] = {}
        for g in set(stack.groups):
            sel = (groups == g) & normal
            if not sel.any():
                continue
            pre_vv[g] = np.nanmedian(stack.vv[sel], axis=0)
            pre_vh[g] = np.nanmedian(stack.vh[sel], axis=0)

        pre_s2: dict[str, np.ndarray] = {}
        if use_s2.any() and stack.s2 is not None:
            for g in set(stack.groups):
                sel = (groups == g) & normal
                if not sel.any():
                    continue
                s2_normal = stack.s2[sel]
                nan_frac = np.isnan(s2_normal).reshape(s2_normal.shape[0], -1).mean(axis=1)
                keep = nan_frac < NAN_FRAC_MAX
                if stack.s2_cloud is not None:
                    cf = stack.s2_cloud[sel].reshape(sel.sum(), -1).mean(axis=1)
                    keep &= cf < CLOUD_FRAC_MAX
                if keep.any():
                    pre_s2[g] = np.nanmedian(s2_normal[keep], axis=0)

        centers = [_mask_center(masks[m]) for m in range(n_masks)]

        for i in range(n_passes):
            g = stack.groups[i]
            if g not in pre_vv:
                continue
            take_s2 = use_s2[i] and g in pre_s2
            if take_s2:
                scores[i] = self._score_pass_s2(
                    stack, i, pre_s2[g], pre_vv[g], pre_vh[g], centers
                )
            else:
                scores[i] = self._score_pass_s1(
                    stack, i, pre_vv[g], pre_vh[g], centers
                )

        return scores.astype(float)

    def _score_pass_s1(
        self,
        stack: PassStack,
        i: int,
        pre_vv_g: np.ndarray,
        pre_vh_g: np.ndarray,
        centers: list[tuple[int, int]],
    ) -> np.ndarray:
        import torch

        n_masks = len(centers)
        pre = np.empty((n_masks, 2, WINDOW, WINDOW), dtype=np.float32)
        post = np.empty((n_masks, 2, WINDOW, WINDOW), dtype=np.float32)
        for m, (cy, cx) in enumerate(centers):
            pre[m, 0] = _crop(pre_vv_g, cy, cx)
            pre[m, 1] = _crop(pre_vh_g, cy, cx)
            post[m, 0] = _crop(stack.vv[i], cy, cx)
            post[m, 1] = _crop(stack.vh[i], cy, cx)
        pre = np.nan_to_num(pre, nan=0.0)
        post = np.nan_to_num(post, nan=0.0)
        pre = (pre - self.mean_s1) / self.std_s1
        post = (post - self.mean_s1) / self.std_s1
        with torch.no_grad():
            pre_t = torch.from_numpy(pre).to(self.device)
            post_t = torch.from_numpy(post).to(self.device)
            logits = self.model_s1(pre_t, post_t)
            return torch.sigmoid(logits).cpu().numpy().astype(np.float32)

    def _score_pass_s2(
        self,
        stack: PassStack,
        i: int,
        pre_s2_g: np.ndarray,
        pre_vv_g: np.ndarray,
        pre_vh_g: np.ndarray,
        centers: list[tuple[int, int]],
    ) -> np.ndarray:
        import torch

        n_masks = len(centers)
        pre = np.empty((n_masks, 9, WINDOW, WINDOW), dtype=np.float32)
        post = np.empty((n_masks, 9, WINDOW, WINDOW), dtype=np.float32)
        for m, (cy, cx) in enumerate(centers):
            for b in range(7):
                pre[m, b] = _crop(pre_s2_g[b], cy, cx)
                post[m, b] = _crop(stack.s2[i, b], cy, cx)
            pre[m, 7] = _crop(pre_vv_g, cy, cx)
            pre[m, 8] = _crop(pre_vh_g, cy, cx)
            post[m, 7] = _crop(stack.vv[i], cy, cx)
            post[m, 8] = _crop(stack.vh[i], cy, cx)
        pre = np.nan_to_num(pre, nan=0.0)
        post = np.nan_to_num(post, nan=0.0)
        pre = (pre - self._pre_mean_s2) / self._pre_std_s2
        post = (post - self._post_mean_s2) / self._post_std_s2
        with torch.no_grad():
            pre_t = torch.from_numpy(pre).to(self.device)
            post_t = torch.from_numpy(post).to(self.device)
            logits = self._model_s2(pre_t, post_t)
            return torch.sigmoid(logits).cpu().numpy().astype(np.float32)
