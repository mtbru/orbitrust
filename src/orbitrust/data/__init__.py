"""
Data part: Sentinel-1 pass lists, per-pass rasters, building outlines,
labels and site boxes, prepared into a cache for the scorers.

Modules: `catalog` (pass lists), `grid` (fixed UTM grids), `fetch`
(Process API rasters, resumable cache), `footprints` (OSM outlines and
building-to-pixel tables), `labels` (UNOSAT calibration labels),
`sites` (site boxes and windows), `prepare` (unattended run),
`stack` (cached rasters as a scoring.PassStack), `qa` (checks).
"""
