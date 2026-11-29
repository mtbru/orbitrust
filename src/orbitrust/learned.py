"""
The learned scorers' inputs and network, shared by training and
scoring so both see exactly the same windows.

Input: per 30 m cell and pass, the signed departure from the normal of
the pass's group, (value - median) / spread, for VV and VH, as the
classical scorer computes it (a normal-period pass against a normal
that leaves it out). A window is WINDOW by WINDOW cells around a
centre, NaN set to 0 and clipped to CLIP.

Scoring runs the network in double precision, so a window's score does
not depend on which other windows share its batch.
Needs torch (requirements-ml.txt); the scorers import this module only
when torch is installed.
"""

import os

import torch
import numpy as np
from torch import nn

from orbitrust import cells
from orbitrust.scorers import classical

WINDOW = 11
HALF = WINDOW // 2
CLIP = 10.0
WIDTH = 32
DROPOUT = 0.3
MAGNITUDES = 2


def departure_cells(stack):
    """Signed VV and VH departures, shape [passes, 2, rows, cols]."""
    vv = classical.group_departures(cells.to_cells(stack.vv), stack.groups, stack.normal)
    vh = classical.group_departures(cells.to_cells(stack.vh), stack.groups, stack.normal)
    return np.stack([vv, vh], axis=1).astype("float32")


def windows(maps, rows, cols):
    """
    Windows around the given cells, shape [passes, centres, 2, W, W].

    maps has shape [passes, 2, rows, cols]; centres off the map are
    padded with zeros.
    """
    pad = [[0, 0], [0, 0], [HALF, HALF], [HALF, HALF]]
    padded = np.pad(np.nan_to_num(maps, nan=0.0), pad)
    view = np.lib.stride_tricks.sliding_window_view(padded, [WINDOW, WINDOW], axis=[2, 3])
    out = view[:, :, np.asarray(rows), np.asarray(cols)]
    return np.clip(np.moveaxis(out, 1, 2), -CLIP, CLIP).astype("float32")


def centre_known(maps, rows, cols):
    """
    Whether the centre cell has a departure, shape [passes, centres].
    """
    return ~np.isnan(maps[:, 0, np.asarray(rows), np.asarray(cols)])


def magnitudes(x):
    """
    Size of the S1 change: the centre cell and the mean of the top 3 of
    the centre 3 by 3 cells, larger of VV and VH, over CLIP.
    """
    size = x[:, :2].abs().amax(dim=1)
    centre = size[:, HALF, HALF]
    block = size[:, HALF - 1 : HALF + 2, HALF - 1 : HALF + 2].reshape(len(x), 9)
    top = block.topk(3, dim=1).values.mean(dim=1)
    return torch.stack([centre, top], dim=1) / CLIP


class Net(nn.Module):
    """
    Three convolutions; the centre cell's features and the mean, and
    with magnitude the size of the S1 change (magnitudes).
    """

    def __init__(self, channels=2, magnitude=False):
        super().__init__()
        self.magnitude = magnitude
        extra = MAGNITUDES if magnitude else 0
        self.body = nn.Sequential(
            nn.Conv2d(channels, WIDTH, 3, padding=1),
            nn.BatchNorm2d(WIDTH),
            nn.ReLU(),
            nn.Conv2d(WIDTH, WIDTH, 3, padding=1),
            nn.BatchNorm2d(WIDTH),
            nn.ReLU(),
            nn.Conv2d(WIDTH, 2 * WIDTH, 3, padding=1),
            nn.BatchNorm2d(2 * WIDTH),
            nn.ReLU(),
        )
        self.head = nn.Sequential(
            nn.Dropout(DROPOUT),
            nn.Linear(4 * WIDTH + extra, WIDTH),
            nn.ReLU(),
            nn.Linear(WIDTH, 1),
        )

    def forward(self, x):
        features = self.body(x)
        parts = [features[:, :, HALF, HALF], features.mean(dim=[2, 3])]
        if self.magnitude:
            parts.append(magnitudes(x))
        return self.head(torch.cat(parts, dim=1)).squeeze(1)


def device():
    """ORBITRUST_TORCH_DEVICE if set, else the GPU when there is one."""
    chosen = os.environ.get("ORBITRUST_TORCH_DEVICE")
    return chosen or ("cuda" if torch.cuda.is_available() else "cpu")


def load(path, channels=2, magnitude=False):
    """The trained network from a state file, in evaluation mode."""
    net = Net(channels, magnitude)
    net.load_state_dict(torch.load(path, map_location=device()))
    return net.eval().double().to(device())


def net_dtype(net):
    return next(net.parameters()).dtype


def predict(net, batch, size=8192):
    """Change probabilities for windows of shape [n, 2, W, W]."""
    out = []
    with torch.no_grad():
        for start in range(0, len(batch), size):
            part = torch.from_numpy(batch[start : start + size]).to(device(), net_dtype(net))
            out.append(torch.sigmoid(net(part)).cpu().numpy())
    return np.concatenate(out) if out else np.zeros(0, "float32")
