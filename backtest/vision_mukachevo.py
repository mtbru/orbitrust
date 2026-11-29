"""End-to-end vision scorer benchmark on the Mukachevo Flex case.

Loads the locally cached S1 stacks and S2 scenes imported from the
cassini project, builds a PassStack on the S1 10 m grid, rasterises
the Flex building footprint and a few random reference patches, then
scores twice:
  1. S1-only (stack.s2 = None)             -> 2-ch scorer
  2. S1+S2   (stack.s2 populated, cloud OK) -> 18-ch scorer via dispatch

Prints a side-by-side table of pre/post means, patch-rank, and the
per-pass dispatch flag. Single-case sanity run, not a full backtest.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import rasterio
import rioxarray  # noqa: F401  (xarray .rio accessor)
import xarray as xr
from rasterio import features

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from orbitrust.scoring import PassStack, scorer  # noqa: E402


S1_PRE = ROOT / "ml/vision/data/raw/mukachevo/s1/pre_stack.nc"
S1_POST = ROOT / "ml/vision/data/raw/mukachevo/s1/post_stack.nc"
S2_PRE_DIR = ROOT / "ml/vision/data/raw/mukachevo/s2/2025-08-10"
S2_POST_DIR = ROOT / "ml/vision/data/raw/mukachevo/s2/2025-08-28"
FLEX_GEOJSON = ROOT / "ml/vision/labels/flex_mukachevo.geojson"
S1_CRS = "EPSG:32634"
S2_BANDS = ("B02", "B03", "B04", "B08", "B8A", "B11", "B12")
EVENT_DATE = datetime(2025, 8, 21)
S2_PRE_DATE = datetime(2025, 8, 10)
S2_POST_DATE = datetime(2025, 8, 28)
GROUP = "S1A-43"
N_PATCHES = 20
SEED = 0


def load_s1_stack(path: Path) -> tuple[np.ndarray, np.ndarray, list[datetime], xr.DataArray]:
    ds = xr.open_dataset(path).rio.write_crs(S1_CRS)
    vv = ds["VV"].values.astype(np.float32)
    vh = ds["VH"].values.astype(np.float32)
    times = [
        datetime.fromtimestamp(int(t) / 1e9, tz=None).replace(tzinfo=None)
        for t in ds["t"].values.astype("int64")
    ]
    ref = ds["VV"].isel(t=0).rio.write_crs(S1_CRS)
    return vv, vh, times, ref


def load_s2_bundle(scene_dir: Path, ref: xr.DataArray) -> tuple[np.ndarray, np.ndarray]:
    bands = []
    for name in S2_BANDS:
        da = rioxarray.open_rasterio(scene_dir / f"{name}.tif").squeeze("band", drop=True)
        da = da.rio.reproject_match(ref, resampling=rasterio.enums.Resampling.bilinear)
        bands.append(da.values.astype(np.float32))
    s2 = np.stack(bands, axis=0)
    scl = rioxarray.open_rasterio(scene_dir / "SCL.tif").squeeze("band", drop=True)
    scl = scl.rio.reproject_match(ref, resampling=rasterio.enums.Resampling.nearest)
    cloud = np.isin(scl.values, [3, 8, 9, 10])
    return s2, cloud


def rasterize_flex(ref: xr.DataArray) -> np.ndarray:
    import geopandas as gpd

    flex = gpd.read_file(FLEX_GEOJSON).to_crs(S1_CRS)
    transform = ref.rio.transform()
    h, w = ref.shape
    mask = features.rasterize(
        [(geom, 1) for geom in flex.geometry],
        out_shape=(h, w),
        transform=transform,
        fill=0,
        dtype="uint8",
    ).astype(bool)
    return mask


def random_patches(building: np.ndarray, n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    h, w = building.shape
    ys, xs = np.where(building)
    by, bx = ys.max() - ys.min() + 1, xs.max() - xs.min() + 1
    patches = np.zeros((n, h, w), dtype=bool)
    tries, made = 0, 0
    while made < n and tries < 1000:
        tries += 1
        y0 = int(rng.integers(0, max(1, h - by)))
        x0 = int(rng.integers(0, max(1, w - bx)))
        cand = np.zeros((h, w), dtype=bool)
        cand[y0:y0 + by, x0:x0 + bx] = True
        if (cand & building).any():
            continue
        patches[made] = cand
        made += 1
    return patches[:made]


def main() -> None:
    print("loading S1 pre/post stacks ...")
    pre_vv, pre_vh, pre_times, ref = load_s1_stack(S1_PRE)
    post_vv, post_vh, post_times, _ = load_s1_stack(S1_POST)
    vv = np.concatenate([pre_vv, post_vv], axis=0)
    vh = np.concatenate([pre_vh, post_vh], axis=0)
    times = pre_times + post_times
    normal = [t < EVENT_DATE for t in times]
    groups = [GROUP] * len(times)
    n_passes = len(times)
    print(f"  {n_passes} passes ({sum(normal)} normal, {sum(not n for n in normal)} post)")
    print(f"  chip shape (rows, cols): {vv.shape[1:]}")

    print("loading S2 pre/post scenes, resampling to S1 grid ...")
    s2_pre_bands, cloud_pre = load_s2_bundle(S2_PRE_DIR, ref)
    s2_post_bands, cloud_post = load_s2_bundle(S2_POST_DIR, ref)
    print(f"  pre  cloud frac: {cloud_pre.mean():.3f}")
    print(f"  post cloud frac: {cloud_post.mean():.3f}")

    s2 = np.zeros((n_passes, 7, *vv.shape[1:]), dtype=np.float32)
    cloud = np.zeros((n_passes, *vv.shape[1:]), dtype=bool)
    for i, t in enumerate(times):
        if t < EVENT_DATE:
            s2[i] = s2_pre_bands
            cloud[i] = cloud_pre
        else:
            s2[i] = s2_post_bands
            cloud[i] = cloud_post

    print("rasterising Flex building + reference patches ...")
    building = rasterize_flex(ref)
    print(f"  Flex mask: {int(building.sum())} pixels")
    patches = random_patches(building, N_PATCHES, SEED)
    print(f"  patches:   {len(patches)} same-shape at random offsets")
    masks = np.concatenate([building[None], patches], axis=0)

    print("\n== scoring ==")
    sc = scorer("vision")

    stack_s1 = PassStack(times=times, groups=groups, normal=normal, vv=vv, vh=vh)
    out_s1 = sc.score(stack_s1, masks)

    stack_full = PassStack(
        times=times, groups=groups, normal=normal,
        vv=vv, vh=vh, s2=s2, s2_cloud=cloud,
    )
    dispatch = sc._s2_dispatch(stack_full)
    out_s2 = sc.score(stack_full, masks)
    print(f"S2 dispatch (18-ch where True): {dispatch.tolist()}")

    print("\n== results ==")
    header = f"{'pass':>4} {'date':>12} {'period':>7} {'disp':>5}   {'bldg_s1':>8} {'bldg_18':>8}  {'patch_s1':>9} {'patch_18':>9}   {'rank_s1':>8} {'rank_18':>8}"
    print(header)
    print("-" * len(header))
    for i, t in enumerate(times):
        period = "pre" if normal[i] else "post"
        rank_s1 = 1 + int((out_s1[i, 1:] > out_s1[i, 0]).sum())
        rank_s2 = 1 + int((out_s2[i, 1:] > out_s2[i, 0]).sum())
        disp = "18ch" if dispatch[i] else "s1"
        print(
            f"{i:>4} {t.date()!s:>12} {period:>7} {disp:>5}   "
            f"{out_s1[i, 0]:>8.3f} {out_s2[i, 0]:>8.3f}  "
            f"{out_s1[i, 1:].mean():>9.3f} {out_s2[i, 1:].mean():>9.3f}   "
            f"{rank_s1:>8d} {rank_s2:>8d}"
        )

    pre_i = [i for i, n in enumerate(normal) if n]
    post_i = [i for i, n in enumerate(normal) if not n]
    print("\n== summary ==")
    print(f"mean pre  building score: S1={out_s1[pre_i, 0].mean():.3f}  S1+S2={out_s2[pre_i, 0].mean():.3f}")
    print(f"mean post building score: S1={out_s1[post_i, 0].mean():.3f}  S1+S2={out_s2[post_i, 0].mean():.3f}")
    print(f"mean pre  patches score : S1={out_s1[pre_i, 1:].mean():.3f}  S1+S2={out_s2[pre_i, 1:].mean():.3f}")
    print(f"mean post patches score : S1={out_s1[post_i, 1:].mean():.3f}  S1+S2={out_s2[post_i, 1:].mean():.3f}")
    print(f"S2 dispatch: {dispatch.sum()}/{len(dispatch)} passes used 18-ch; {len(dispatch) - dispatch.sum()} fell back to S1-only")

    out_dir = ROOT / "backtest" / "out"
    out_dir.mkdir(parents=True, exist_ok=True)
    md = out_dir / "vision_mukachevo.md"
    lines = [
        "# Vision scorer — Mukachevo Flex (sanity run)",
        "",
        f"event: {EVENT_DATE.date()}  |  chip: {vv.shape[1]}×{vv.shape[2]} @ 10 m  |  passes: {n_passes}",
        f"S2 dispatch: {dispatch.sum()}/{len(dispatch)} passes 18-ch, {len(dispatch) - dispatch.sum()} fell back to S1",
        "",
        "| pass | date | period | disp | bldg_s1 | bldg_18 | patch_s1 | patch_18 | rank_s1 | rank_18 |",
        "|---:|---:|:---:|:---:|---:|---:|---:|---:|---:|---:|",
    ]
    for i, t in enumerate(times):
        period = "pre" if normal[i] else "post"
        rank_s1 = 1 + int((out_s1[i, 1:] > out_s1[i, 0]).sum())
        rank_s2 = 1 + int((out_s2[i, 1:] > out_s2[i, 0]).sum())
        disp = "18ch" if dispatch[i] else "s1"
        lines.append(
            f"| {i} | {t.date()} | {period} | {disp} | "
            f"{out_s1[i, 0]:.3f} | {out_s2[i, 0]:.3f} | "
            f"{out_s1[i, 1:].mean():.3f} | {out_s2[i, 1:].mean():.3f} | "
            f"{rank_s1} | {rank_s2} |"
        )
    lines.extend([
        "",
        "## summary",
        f"- mean pre  building: S1={out_s1[pre_i, 0].mean():.3f}  S1+S2={out_s2[pre_i, 0].mean():.3f}",
        f"- mean post building: S1={out_s1[post_i, 0].mean():.3f}  S1+S2={out_s2[post_i, 0].mean():.3f}",
        f"- mean pre  patches : S1={out_s1[pre_i, 1:].mean():.3f}  S1+S2={out_s2[pre_i, 1:].mean():.3f}",
        f"- mean post patches : S1={out_s1[post_i, 1:].mean():.3f}  S1+S2={out_s2[post_i, 1:].mean():.3f}",
    ])
    md.write_text("\n".join(lines))
    print(f"\nwrote {md}")


if __name__ == "__main__":
    main()
