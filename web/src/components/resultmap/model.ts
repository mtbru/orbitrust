// Pure calculations of the map after a check: which passes count, the counted cells and their classes,
// where each 30 m cell sits on the ground and where a small picture is cropped. No React, no Leaflet, so
// that `node --test` checks the numbers against the contract example.
import type { LatLngExpression } from 'leaflet'
import type { CellGrid, LatLon } from '../../api/client'

export type CellPass = CellGrid['passes'][number]

/** Change is purple, one hue in four steps, light to dark (spec "Principles"). */
export const CHANGE = ['#c2a5cf', '#9970ab', '#762a83', '#40004b'] as const

const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** Milliseconds of an ISO time; microseconds are cut so every browser parses it the same. */
export const ms = (iso: string) => Date.parse(iso.replace(/(\.\d{3})\d+/, '$1'))
/** "29 May", with year "29 May 2024", with time "29 May, 15:29 UTC" or "29 May 2024, 15:29 UTC". */
export function day(iso: string, opts: { year?: boolean; time?: boolean } = {}) {
  const d = new Date(ms(iso))
  let s = `${d.getUTCDate()} ${MON[d.getUTCMonth()]}`
  if (opts.year) s += ` ${d.getUTCFullYear()}`
  if (opts.time) s += `, ${String(d.getUTCHours()).padStart(2, '0')}:${String(d.getUTCMinutes()).padStart(2, '0')} UTC`
  return s
}

/**
 * Where a small picture (CSS background at `background-size: 430%`) is placed so that the building sits
 * in its middle: f = the centroid's place in the picture's bounds [west, south, east, north] (0 to 1 from
 * the west and from the north), position = (f × 4.3 − 0.5) / 3.3 per axis, in per cent between 0 and 100.
 */
export function thumbPosition(bounds: number[], at: LatLon): [number, number] {
  const [w, s, e, n] = bounds
  const place = (f: number) => Math.round(Math.max(0, Math.min(100, ((f * 4.3 - 0.5) / 3.3) * 100)) * 10) / 10
  return [place((at.lon - w) / (e - w)), place((n - at.lat) / (n - s))]
}

/** The cell passes in time order. */
export const cellPasses = (cells: CellGrid): CellPass[] => [...cells.passes].sort((a, b) => ms(a.time_utc) - ms(b.time_utc))

/** The cell passes at or after the bracket's end; empty without a bracket. */
export function cellPassesSince(cells: CellGrid, toUtc: string | null | undefined): CellPass[] {
  if (!toUtc) return []
  return cellPasses(cells).filter((p) => ms(p.time_utc) >= ms(toUtc) - 999)
}

/** For every cell: on how many of `passes` its value reached the threshold. */
export function countGrid(cells: CellGrid, passes: CellPass[]): number[][] {
  const { rows, cols } = cells.window
  const out: number[][] = []
  for (let i = 0; i < rows; i++) {
    const row: number[] = []
    for (let j = 0; j < cols; j++) {
      let n = 0
      for (const p of passes) {
        const v = p.values[i]?.[j]
        if (v != null && v >= cells.threshold) n++
      }
      row.push(n)
    }
    out.push(row)
  }
  return out
}

/** Counted classes by share of the passes: < 40 % none, < 70 % step 2, < 100 % step 3, all step 4. */
export function countClass(count: number, n: number): -1 | 1 | 2 | 3 {
  if (n <= 0 || count * 10 < 4 * n) return -1
  if (count * 10 < 7 * n) return 1
  if (count < n) return 2
  return 3
}

/** The counted legend's steps for n passes, e.g. n = 7: "3 – 4 passes", "5 – 6 passes", "all 7". */
export function countSteps(n: number): { step: 1 | 2 | 3; from: number; to: number; label: string }[] {
  const lo1 = Math.ceil((4 * n) / 10)
  const lo2 = Math.ceil((7 * n) / 10)
  const range = (a: number, b: number) => (a === b ? `${a} ${a === 1 ? 'pass' : 'passes'}` : `${a} – ${b} passes`)
  const steps: { step: 1 | 2 | 3; from: number; to: number; label: string }[] = []
  if (lo1 <= lo2 - 1) steps.push({ step: 1, from: lo1, to: lo2 - 1, label: range(lo1, lo2 - 1) })
  if (lo2 <= n - 1) steps.push({ step: 2, from: lo2, to: n - 1, label: range(lo2, n - 1) })
  steps.push({ step: 3, from: n, to: n, label: `all ${n}` })
  return steps
}

/** Building cells that reached the threshold on every one of `passes`. */
export function changedOnAll(cells: CellGrid, passes: CellPass[]): number {
  if (passes.length === 0) return 0
  const count = countGrid(cells, passes)
  let n = 0
  cells.mask.forEach((row, i) => row.forEach((m, j) => (m && count[i][j] === passes.length ? n++ : 0)))
  return n
}

export const buildingCells = (cells: CellGrid) => cells.mask.reduce((t, row) => t + row.reduce((a, b) => a + (b ? 1 : 0), 0), 0)

/**
 * A point of the window by bilinear interpolation between its four corners; u runs east (0 at
 * the west edge, 1 at the east edge), v runs south. The window is square in UTM and slightly
 * turned against north, so a west-south-east-north box would misplace the cells.
 */
export function inWindow(corners: CellGrid['window']['corners'], u: number, v: number): [number, number] {
  const lerp = (a: LatLon, b: LatLon, t: number): LatLon => ({ lat: a.lat + (b.lat - a.lat) * t, lon: a.lon + (b.lon - a.lon) * t })
  const north = lerp(corners.NW, corners.NE, u)
  const south = lerp(corners.SW, corners.SE, u)
  const p = lerp(north, south, v)
  return [p.lat, p.lon]
}

/** The four corners of cell (row i, column j) as [lat, lon], clockwise from north-west. */
export function cellQuad(cells: CellGrid, i: number, j: number): [number, number][] {
  const { rows, cols, corners } = cells.window
  return [
    inWindow(corners, j / cols, i / rows),
    inWindow(corners, (j + 1) / cols, i / rows),
    inWindow(corners, (j + 1) / cols, (i + 1) / rows),
    inWindow(corners, j / cols, (i + 1) / rows),
  ]
}

export type DrawnCell = { key: string; quad: [number, number][]; step: number; inBuilding: boolean }

/** The cells to draw, counted over `passes`: those in a class of countClass. */
export function drawnCells(cells: CellGrid, passes: CellPass[]): DrawnCell[] {
  const out: DrawnCell[] = []
  const count = countGrid(cells, passes)
  for (let i = 0; i < cells.window.rows; i++)
    for (let j = 0; j < cells.window.cols; j++) {
      const step = countClass(count[i][j], passes.length)
      if (step < 0) continue
      out.push({ key: `${i}-${j}`, quad: cellQuad(cells, i, j), step, inBuilding: cells.mask[i]?.[j] === 1 })
    }
  return out
}

/** At least this many passes since for the counted cells; fewer: no cells are drawn. */
export const MIN_COUNTED = 3

export type Rings = LatLngExpression[][][]

/** GeoJSON Polygon or MultiPolygon ([lon, lat]) as Leaflet polygons ([lat, lon]); null otherwise. */
export function toRings(geo: { [key: string]: unknown } | null | undefined): Rings | null {
  if (!geo) return null
  const flip = (ring: number[][]) => ring.map(([lon, lat]) => [lat, lon] as [number, number])
  if (geo.type === 'Polygon') return [(geo.coordinates as number[][][]).map(flip)]
  if (geo.type === 'MultiPolygon') return (geo.coordinates as number[][][][]).map((poly) => poly.map(flip))
  if (geo.type === 'Feature') return toRings(geo.geometry as { [key: string]: unknown })
  return null
}

/** A picture's title "Sentinel-2, 03 Jul 2022" as the card row's sub-line "Sentinel-2 · 3 Jul 2022" (no leading zero, as the sheet). */
export const subLine = (title: string) => title.replace(/,\s*/, ' · ').replace(/(^|\s)0(\d)(?=\s)/, '$1$2')

/**
 * The Change row's sub-line from the picture's title "Change between 30 Apr 2024 and 19 Jun 2024": "30 Apr – 19 Jun
 * 2024" (the first year only when it differs), or "between the two pictures" when the title names no two dates.
 */
export function changeSubLine(title: string | null | undefined): string {
  const m = /(\d{1,2}) (\w{3}) (\d{4}) and (\d{1,2}) (\w{3}) (\d{4})/.exec(title ?? '')
  if (!m) return 'between the two pictures'
  const [, d1, m1, y1, d2, m2, y2] = m
  return `${Number(d1)} ${m1}${y1 === y2 ? '' : ` ${y1}`} – ${Number(d2)} ${m2} ${y2}`
}
