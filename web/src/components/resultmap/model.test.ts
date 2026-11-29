/// <reference types="node" />
// The map's numbers against the real example (the struck Kharkiv store, contract files).
// Run: node --test src/components/resultmap/model.test.ts  (Node 24 strips the types itself)
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import type { CellGrid, Result } from '../../api/client'
import {
  buildingCells,
  cellPassesSince,
  cellQuad,
  changedOnAll,
  countClass,
  countGrid,
  countSteps,
  day,
  drawnCells,
  changeSubLine,
  subLine,
  thumbPosition,
} from './model.ts'

const load = <T,>(name: string) => JSON.parse(readFileSync(new URL(`./fixtures/${name}`, import.meta.url), 'utf8')) as T
const cells = load<CellGrid>('cells.example.json')
const result = load<Result>('result.example.json')
const to = result.brackets.all_track!.to_utc

test('6 of 25 building cells changed on all seven passes since', () => {
  const since = cellPassesSince(cells, to)
  assert.equal(since.length, 7)
  assert.equal(buildingCells(cells), 25)
  assert.equal(day(since[0].time_utc, { time: true }), '29 May, 15:29 UTC')
  assert.equal(changedOnAll(cells, since), 6)
})

test('the small picture is cropped on the building', () => {
  // the Kharkiv store sits near the middle of its Sentinel-2 picture: about 50 % on both axes
  const bounds = [36.32590555818295, 50.02252539024662, 36.34323835679051, 50.03369115268324]
  const [x, y] = thumbPosition(bounds, result.building.centroid!)
  assert.ok(Math.abs(x - 50.4) < 0.5, `x ${x}`)
  assert.ok(Math.abs(y - 51) < 1.5, `y ${y}`)
  // the picture's middle is 50 %, its corners are clamped to 0 and 100 %
  assert.deepEqual(thumbPosition([0, 0, 1, 1], { lat: 0.5, lon: 0.5 }), [50, 50])
  assert.deepEqual(thumbPosition([0, 0, 1, 1], { lat: 1, lon: 0 }), [0, 0])
  assert.deepEqual(thumbPosition([0, 0, 1, 1], { lat: -1, lon: 2 }), [100, 100])
})

test('counted legend steps equal the counts', () => {
  assert.deepEqual(
    countSteps(7).map((s) => s.label),
    ['3 – 4 passes', '5 – 6 passes', 'all 7'],
  )
  for (const s of countSteps(7)) for (let c = s.from; c <= s.to; c++) assert.equal(countClass(c, 7), s.step)
  assert.equal(countClass(2, 7), -1)
  // every drawn counted cell sits in the step its count says
  const since = cellPassesSince(cells, to)
  const count = countGrid(cells, since)
  for (const cell of drawnCells(cells, since)) {
    const [i, j] = cell.key.split('-').map(Number)
    const s = countSteps(7).find((x) => count[i][j] >= x.from && count[i][j] <= x.to)!
    assert.equal(cell.step, s.step)
  }
  assert.equal(drawnCells(cells, since).filter((c) => c.inBuilding && c.step === 3).length, 6)
})

test('the building cells lie on the building outline', () => {
  const ring = (result.building.footprint as { coordinates: number[][][] }).coordinates[0] // [lon, lat]
  const lat0 = result.building.centroid!.lat
  const kx = 111320 * Math.cos((lat0 * Math.PI) / 180)
  const ky = 110574
  const m = ([lat, lon]: [number, number]) => [lon * kx, lat * ky]
  const poly = ring.map(([lon, lat]) => m([lat, lon]))
  const inside = ([x, y]: number[]) => {
    let c = false
    for (let a = 0, b = poly.length - 1; a < poly.length; b = a++) {
      const [x1, y1] = poly[a]
      const [x2, y2] = poly[b]
      if (y1 > y !== y2 > y && x < ((x2 - x1) * (y - y1)) / (y2 - y1) + x1) c = !c
    }
    return c
  }
  const dist = ([x, y]: number[]) => {
    let best = Infinity
    for (let a = 0, b = poly.length - 1; a < poly.length; b = a++) {
      const [x1, y1] = poly[b]
      const [x2, y2] = poly[a]
      if (x1 === x2 && y1 === y2) continue
      const t = Math.max(0, Math.min(1, ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / ((x2 - x1) ** 2 + (y2 - y1) ** 2)))
      best = Math.min(best, Math.hypot(x - x1 - t * (x2 - x1), y - y1 - t * (y2 - y1)))
    }
    return best
  }
  let inOutline = 0
  cells.mask.forEach((row, i) =>
    row.forEach((v, j) => {
      if (!v) return
      const q = cellQuad(cells, i, j).map(m)
      const c = [(q[0][0] + q[2][0]) / 2, (q[0][1] + q[2][1]) / 2]
      // a cell of the building: its centre inside the outline or within the 20 m buffer plus half a cell diagonal
      assert.ok(inside(c) || dist(c) <= 20 + 21.3, `cell ${i},${j} is ${dist(c).toFixed(1)} m off the outline`)
      if (inside(c)) inOutline++
    }),
  )
  assert.ok(inOutline >= 12, `only ${inOutline} of 25 cell centres inside the outline`)
  // a cell is 30 m wide on the ground
  const q = cellQuad(cells, 20, 20).map(m)
  assert.ok(Math.abs(Math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]) - 30) < 0.5)
})

test("the card row's sub-line drops the day's leading zero", () => {
  assert.equal(subLine('Sentinel-2, 03 Jul 2022'), 'Sentinel-2 · 3 Jul 2022')
  assert.equal(subLine('Sentinel-2, 30 Apr 2024'), 'Sentinel-2 · 30 Apr 2024')
  assert.equal(subLine('Sentinel-2, 7 Jun 2024'), 'Sentinel-2 · 7 Jun 2024')
})

test("the Change row's sub-line: the picture's two dates, else the spec's words", () => {
  assert.equal(changeSubLine('Change between 30 Apr 2024 and 19 Jun 2024'), '30 Apr – 19 Jun 2024')
  assert.equal(changeSubLine('Change between 03 Dec 2023 and 9 Jan 2024'), '3 Dec 2023 – 9 Jan 2024')
  assert.equal(changeSubLine('Change-vector magnitude (S2 reflectance)'), 'between the two pictures')
  assert.equal(changeSubLine(undefined), 'between the two pictures')
})
