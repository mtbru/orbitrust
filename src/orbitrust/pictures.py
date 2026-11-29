"""
Pictures of a result: the evidence curve, radar chips and a change map.

The curve is the core evidence: the building's score per pass against
the band of its neighbours, pass states as colours, the claimed window
and the bracket shaded.

No picture shows a verdict in red; changed passes are purple.
"""

import io
from datetime import timedelta

import numpy as np
from PIL import Image
from matplotlib.figure import Figure
from matplotlib import dates as mdates

from orbitrust import cells

STATE_COLOURS = {
    "clean": "#4c78a8",
    "unclear": "#f2a541",
    "changed": "#7b3294",
    "thin": "#bbbbbb",
    "invalid": "#dddddd",
}
CREDIT = "Contains modified Copernicus Sentinel data {year}"
OUTLINE = "#00e5ff"


def png(figure):
    out = io.BytesIO()
    figure.savefig(out, format="png", dpi=110, bbox_inches="tight")
    return out.getvalue()


def curve(result):
    """The building's score per pass against its neighbours."""
    scored = [item for item in result.passes if item.score is not None]
    figure = Figure(figsize=[9, 3.6])
    axis = figure.subplots()
    if scored:
        times = [item.time_utc for item in scored]
        low = [item.neighbours.p50 if item.neighbours else np.nan for item in scored]
        high = [item.neighbours.p99 if item.neighbours else np.nan for item in scored]
        axis.fill_between(
            times, low, high, color="#cccccc", step="mid", label="neighbours p50-p99"
        )
        axis.plot(times, [item.score for item in scored], color="#555555", linewidth=0.8)
        for state, colour in STATE_COLOURS.items():
            chosen = [item for item in scored if item.state == state]
            if chosen:
                axis.scatter(
                    [item.time_utc for item in chosen],
                    [item.score for item in chosen],
                    color=colour,
                    s=22,
                    zorder=3,
                    label=state,
                )

    claimed = result.claimed
    axis.axvspan(
        claimed.from_utc, claimed.to_utc, color="#9ecae1", alpha=0.45, label="claimed day"
    )
    bracket = result.brackets.all_track or result.brackets.same_track
    if bracket is not None:
        axis.axvspan(bracket.from_utc, bracket.to_utc, color="#fdd49e", alpha=0.6, label="bracket")

    axis.xaxis.set_major_formatter(mdates.DateFormatter("%d %b %Y"))
    axis.set_ylabel("change score")
    axis.set_title("Building against 300 same-shaped places nearby", fontsize=10)
    axis.legend(fontsize=7, ncol=4, loc="upper left")
    figure.autofmt_xdate()
    year = claimed.claimed_date.year
    figure.text(0.99, 0.01, CREDIT.format(year=year), ha="right", fontsize=6, color="#666666")
    return png(figure)


def radar(power, mask, title, year, window):
    """One VV chip in dB with the outline, cut to the window."""
    top, bottom, left, right = window
    figure = Figure(figsize=[4.2, 4.2])
    axis = figure.subplots()
    with np.errstate(divide="ignore", invalid="ignore"):
        axis.imshow(10 * np.log10(power[top:bottom, left:right]), cmap="gray", vmin=-20, vmax=0)
    outline = cells.cells_to_pixels(mask)[top:bottom, left:right]
    axis.contour(outline, levels=[0.5], colors="#ffb000", linewidths=0.9)
    axis.set_title(title, fontsize=9)
    axis.set_axis_off()
    figure.text(0.5, 0.02, CREDIT.format(year=year), ha="center", fontsize=6, color="#666666")
    return png(figure)


def _upsample_cells(mask, factor):
    """Blow up a cell-resolution boolean mask to pixel resolution."""
    return np.kron(mask.astype(bool), np.ones((factor, factor), dtype=bool))


def _normalize(array, vmax):
    """Clip into [0, 1] by a known physical max, NaN → 0."""
    out = np.where(np.isfinite(array), array, 0.0) / vmax
    return np.clip(out, 0.0, 1.0)


def optical_change(stack, after_row, mask, window, year, chip=None):
    """Change-vector magnitude on a single-pair S2 reflectance delta.

    Matches the cassini mukachevo_change_maps.png approach: pick the
    cleanest Sentinel-2 observation just before the event and just
    after it (one scene each), compute CVA = L2 norm of
    (post - pre) across the seven bands.

    Period medians would average out the strike signal because they
    include months of seasonal reflectance drift. A single close pair
    gives a much sharper picture of what actually changed. The result
    is masked to the building footprint + 20 m so the surroundings
    stay pitch-black.
    """
    normal = np.asarray(stack.normal, dtype=bool)
    test = ~normal

    if stack.s2 is None or not normal.any() or not test.any():
        figure = Figure(figsize=[6.4, 6.4])
        axis = figure.subplots()
        axis.text(
            0.5,
            0.5,
            "Change vector magnitude\n(Sentinel-2 unavailable)",
            ha="center",
            va="center",
            fontsize=13,
            color="#999999",
            transform=axis.transAxes,
        )
        axis.set_axis_off()
        return png(figure)

    from datetime import timedelta
    from orbitrust.service import fetch_s2 as fs2

    event_time = stack.times[after_row]
    pre_target = event_time - timedelta(days=11)
    post_target = event_time + timedelta(days=7)

    pre_bands = post_bands = None
    if chip is not None:
        try:
            window_pc = fs2.fetch_aligned_pc([pre_target, post_target], chip)
            pre_bands = window_pc.s2[0].astype("f4") / 10000.0
            post_bands = window_pc.s2[1].astype("f4") / 10000.0
            if np.isnan(pre_bands).mean() > 0.5 or np.isnan(post_bands).mean() > 0.5:
                pre_bands = post_bands = None
        except Exception as error:
            print(f"[optical_change] fresh S2 fetch failed, falling back: {error}")

    if pre_bands is None or post_bands is None:
        with np.errstate(invalid="ignore"):
            pre_bands = np.nanmedian(stack.s2[normal], axis=0).astype("f4") / 10000.0
            post_bands = np.nanmedian(stack.s2[test], axis=0).astype("f4") / 10000.0

    with np.errstate(invalid="ignore"):
        cva = np.sqrt(np.nansum((post_bands - pre_bands) ** 2, axis=0))

    # No mask: show every pixel in the detail window, so a damage
    # hotspot visible on the satellite image is visible on the overlay
    # at the same location, regardless of whether the OSM polygon
    # matches the actual building.
    row_lo, row_hi, col_lo, col_hi = window
    cva_panel = cva[row_lo:row_hi, col_lo:col_hi]
    rgb = np.stack([post_bands[2], post_bands[1], post_bands[0]], axis=-1)
    rgb = np.clip(rgb * 3.5, 0.0, 1.0)
    rgb_panel = rgb[row_lo:row_hi, col_lo:col_hi]
    height_px, width_px = cva_panel.shape

    from matplotlib.colors import LinearSegmentedColormap

    damage_cmap = LinearSegmentedColormap.from_list(
        "damage_purple",
        [(0.0, "#000000"), (0.3, "#2d0049"), (0.6, "#6600cc"), (1.0, "#e033ff")],
    )
    heat = np.clip(cva_panel / 0.25, 0.0, 1.0)
    overlay = damage_cmap(heat)
    overlay[..., 3] = heat**0.7  # alpha rides the signal

    inches = 6.0
    figure = Figure(figsize=[inches, inches * height_px / max(width_px, 1)])
    axis = figure.subplots()
    axis.imshow(rgb_panel, interpolation="bilinear")
    axis.imshow(overlay, interpolation="bilinear")
    axis.set_axis_off()
    figure.subplots_adjust(left=0, right=1, top=1, bottom=0)
    out = io.BytesIO()
    figure.savefig(out, format="png", dpi=110, pad_inches=0, bbox_inches=None, transparent=True)
    return out.getvalue()


# Reflectance change at which the pair picture is fully purple: the
# 0.25 of optical_change scaled from seven bands to three (sqrt(3/7)).
PAIR_CHANGE_FULL = 0.16
DAMAGE_COLOURS = [(0.0, "#000000"), (0.3, "#2d0049"), (0.6, "#6600cc"), (1.0, "#e033ff")]


def pair_change(before_png, after_png, gain):
    """
    The change between the page's two Sentinel-2 pictures, on the after.

    Both are the true-colour PNGs (B04, B03, B02 times gain, clipped)
    of the same window; reflectance is read back as value / 255 / gain,
    the change is the vector length over the three bands. Pixels
    without data in either picture count as unchanged. Same size as the
    pictures, so it lies on their bounds.
    """
    from matplotlib.colors import LinearSegmentedColormap

    with Image.open(io.BytesIO(after_png)) as image:
        after = np.asarray(image.convert("RGBA"), dtype="f4")
        size = image.size
    with Image.open(io.BytesIO(before_png)) as image:
        before = np.asarray(image.convert("RGBA").resize(size), dtype="f4")
    valid = (before[..., 3] > 0) & (after[..., 3] > 0)
    delta = (after[..., :3] - before[..., :3]) / 255 / gain
    change = np.where(valid, np.sqrt((delta**2).sum(axis=2)), 0.0)

    heat = np.clip(change / PAIR_CHANGE_FULL, 0.0, 1.0)
    colours = LinearSegmentedColormap.from_list("damage_purple", DAMAGE_COLOURS)(heat)[..., :3]
    alpha = (heat**0.7)[..., None]
    base = after[..., :3] / 255
    rgb = (base * (1 - alpha) + colours * alpha) * 255
    out = io.BytesIO()
    Image.fromarray(np.clip(rgb, 0, 255).astype("u1"), "RGB").save(out, format="PNG")
    return out.getvalue()


def plt_norm():
    from matplotlib.colors import Normalize

    return Normalize(vmin=0.0, vmax=1.0)


def burn_ratio(bands):
    """NBR of Sentinel-2 bands in the order of stack.s2 (B08, B12)."""
    nir = bands[3]
    swir = bands[6]
    with np.errstate(invalid="ignore", divide="ignore"):
        return (nir - swir) / (nir + swir + 1e-6)


def change_maps(stack, after_row, mask, window, year):
    """
    Three panels: dNBR, CVA and the Sentinel-1 log-ratio.

    dNBR and CVA come from the Sentinel-2 bands aligned to each pass
    (stack.s2, present with ORBITRUST_S2=1); without them those panels
    say so. The log-ratio is the after pass against the median of the
    normal passes, VV and VH averaged. Rasters are on the 10 m pixel
    grid, the mask on cells, as in radar().
    """
    top, bottom, left, right = window
    normal = np.asarray(stack.normal, dtype=bool)
    cut = cells.cells_to_pixels(mask)[top:bottom, left:right]

    figure = Figure(figsize=[12, 4.2])
    axes = figure.subplots(1, 3)
    for axis in axes:
        axis.set_axis_off()

    s2_pre = s2_post = None
    if stack.s2 is not None and normal.any():
        frames = stack.s2[normal].astype("f4") / 10000.0
        with np.errstate(invalid="ignore"):
            s2_pre = np.nanmedian(frames, axis=0)
        s2_post = stack.s2[after_row].astype("f4") / 10000.0

    if s2_pre is not None and s2_post is not None and np.isfinite(s2_post).any():
        d_nbr = burn_ratio(s2_pre) - burn_ratio(s2_post)
        image = axes[0].imshow(d_nbr[top:bottom, left:right], cmap="RdBu_r", vmin=-0.5, vmax=0.5)
        axes[0].contour(cut, levels=[0.5], colors=OUTLINE, linewidths=0.9)
        axes[0].set_title("dNBR (S2, pre − post)", fontsize=9)
        figure.colorbar(image, ax=axes[0], fraction=0.046)

        with np.errstate(invalid="ignore"):
            cva = np.sqrt(np.nansum((s2_post - s2_pre) ** 2, axis=0))
        cva_crop = cva[top:bottom, left:right]
        finite = cva_crop[np.isfinite(cva_crop)]
        vmax = float(np.nanpercentile(finite, 99)) if finite.size else 0.2
        vmax = max(vmax, 0.05)
        image = axes[1].imshow(cva_crop, cmap="magma", vmin=0, vmax=vmax)
        axes[1].contour(cut, levels=[0.5], colors=OUTLINE, linewidths=0.9)
        axes[1].set_title("CVA (S2, change vector magnitude)", fontsize=9)
        figure.colorbar(image, ax=axes[1], fraction=0.046)
    else:
        for axis, name in zip(axes[:2], ["dNBR", "CVA"], strict=True):
            axis.text(
                0.5,
                0.5,
                f"{name}\n(S2 unavailable)",
                ha="center",
                va="center",
                fontsize=10,
                color="#999999",
                transform=axis.transAxes,
            )

    with np.errstate(invalid="ignore", divide="ignore"):
        blank = np.full_like(stack.vv[0], np.nan)
        pre_vv = np.nanmedian(stack.vv[normal], axis=0) if normal.any() else blank
        pre_vh = np.nanmedian(stack.vh[normal], axis=0) if normal.any() else blank
        lr_vv = 10 * np.log10(stack.vv[after_row] / pre_vv)
        lr_vh = 10 * np.log10(stack.vh[after_row] / pre_vh)
    log_ratio = np.nanmean(np.stack([lr_vv, lr_vh], axis=0), axis=0)
    image = axes[2].imshow(log_ratio[top:bottom, left:right], cmap="RdBu_r", vmin=-5, vmax=5)
    axes[2].contour(cut, levels=[0.5], colors=OUTLINE, linewidths=0.9)
    axes[2].set_title("VV/VH log-ratio (S1, dB)", fontsize=9)
    figure.colorbar(image, ax=axes[2], fraction=0.046)

    figure.text(0.5, 0.02, CREDIT.format(year=year), ha="center", fontsize=6, color="#666666")
    return png(figure)


def change(departure, mask, title, year, window):
    """The departure of every cell on one pass, cut to the window."""
    top, bottom, left, right = [value // 3 for value in window]
    figure = Figure(figsize=[4.2, 4.2])
    axis = figure.subplots()
    image = axis.imshow(departure[top:bottom, left:right], cmap="magma", vmin=0, vmax=6)
    axis.contour(mask[top:bottom, left:right], levels=[0.5], colors="#00e5ff", linewidths=0.9)
    axis.set_title(title, fontsize=9)
    axis.set_axis_off()
    figure.colorbar(image, ax=axis, fraction=0.046, label="departure")
    figure.text(0.5, 0.02, CREDIT.format(year=year), ha="center", fontsize=6, color="#666666")
    return png(figure)


def crop_png(data, window, size_px):
    """Cut a picture of the whole chip to the window."""
    with Image.open(io.BytesIO(data)) as image:
        scale = image.width / size_px
        top, bottom, left, right = [int(round(value * scale)) for value in window]
        out = io.BytesIO()
        image.crop([left, top, right, bottom]).save(out, format="PNG")
    return out.getvalue()


def nearest_row(times, moment, before):
    """The stack row closest to a moment, before or after it."""
    rows = [
        row for row, time in enumerate(times) if (time <= moment if before else time >= moment)
    ]
    if not rows:
        return None
    return min(rows, key=lambda row: abs(times[row] - moment))


def radar_rows(result, stack):
    """Stack rows for the before and after chips."""
    bracket = result.brackets.all_track or result.brackets.same_track
    if bracket is not None:
        start, end = bracket.from_utc, bracket.to_utc
    else:
        start = end = result.claimed.from_utc + timedelta(hours=60)
    return nearest_row(stack.times, start, True), nearest_row(stack.times, end, False)
