// Building outlines anywhere, from OpenFreeMap's vector tiles (OpenMapTiles schema, layer "building" at z13 and z14;
// z14 for picking, z13 only for drawing a wider view).
// Tiles are fetched and decoded in the browser and cached per tile. The tile's features are merged multipolygons
// without an OpenStreetMap id, so a pick takes the one polygon under the point; a polygon cut at a tile border
// is joined with its pieces in the neighbouring tiles before it is used (never half a building).
import { VectorTile } from '@mapbox/vector-tile'
import { PbfReader } from 'pbf'
import polygonClipping, { type MultiPolygon, type Polygon } from 'polygon-clipping'
import type { Footprint } from './api/client'

export const TILE_ZOOM = 14
export const ATTRIBUTION =
  '<a href="https://openfreemap.org" target="_blank" rel="noreferrer">OpenFreeMap</a> © <a href="https://www.openmaptiles.org/" target="_blank" rel="noreferrer">OpenMapTiles</a> Data from <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a>'
const TILEJSON = 'https://tiles.openfreemap.org/planet'
/** Tiles kept decoded; a dense city view needs about six to nine. */
const KEEP = 48

type Ring = [number, number][]
/** One building: its rings as [lon, lat] (outer first), where it is cut by the tile's clip edge, and its box. */
export type Outline = { rings: Ring[]; cut: boolean; box: [number, number, number, number] }
export type Tile = { key: string; x: number; y: number; z: number; outlines: Outline[]; geojson: GeoJSON.FeatureCollection }

let template: Promise<string> | null = null
function tileUrl(): Promise<string> {
  template ??= fetch(TILEJSON)
    .then((r) => r.json())
    .then((j: { tiles: string[] }) => j.tiles[0])
    .catch((e) => {
      template = null
      throw e
    })
  return template
}

export function tileOf(lat: number, lon: number, z = TILE_ZOOM): [number, number] {
  const n = 2 ** z
  const r = (lat * Math.PI) / 180
  return [Math.floor(((lon + 180) / 360) * n), Math.floor(((1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2) * n)]
}

const cache = new Map<string, Promise<Tile>>()

/** The decoded tile; one request per tile while it stays in the cache. A failed tile is asked again next time. */
export function loadTile(x: number, y: number, z = TILE_ZOOM): Promise<Tile> {
  const key = `${z}/${x}/${y}`
  const hit = cache.get(key)
  if (hit) {
    cache.delete(key) // most recently used last
    cache.set(key, hit)
    return hit
  }
  const p = tileUrl()
    .then((url) => fetch(url.replace('{z}', String(z)).replace('{x}', String(x)).replace('{y}', String(y))))
    .then((r) => {
      if (!r.ok) throw new Error(`building tile ${key}: ${r.status}`)
      return r.arrayBuffer()
    })
    .then((buf) => decode(key, x, y, z, buf))
  p.catch(() => cache.delete(key))
  cache.set(key, p)
  while (cache.size > KEEP) cache.delete(cache.keys().next().value!)
  return p
}

function decode(key: string, x: number, y: number, z: number, buf: ArrayBuffer): Tile {
  const layer = new VectorTile(new PbfReader(new Uint8Array(buf))).layers.building
  const outlines: Outline[] = []
  const features: GeoJSON.Feature[] = []
  if (layer) {
    const extent = layer.extent
    for (let i = 0; i < layer.length; i++) {
      const f = layer.feature(i)
      const g = f.toGeoJSON(x, y, z)
      features.push(g)
      const polys = g.geometry.type === 'Polygon' ? [g.geometry.coordinates] : g.geometry.type === 'MultiPolygon' ? g.geometry.coordinates : []
      // the tile's own coordinates tell where the clip edge cut a ring: a vertex outside [0, extent]
      const raw = f.loadGeometry()
      const clipped = raw.some((ring) => ring.some((p) => p.x < 0 || p.y < 0 || p.x > extent || p.y > extent))
      for (const poly of polys) {
        const rings = poly as Ring[]
        let w = Infinity, s = Infinity, e = -Infinity, n = -Infinity
        for (const [lon, lat] of rings[0]) {
          w = Math.min(w, lon); e = Math.max(e, lon); s = Math.min(s, lat); n = Math.max(n, lat)
        }
        outlines.push({ rings, cut: clipped && touchesEdge(rings[0], x, y, z), box: [w, s, e, n] })
      }
    }
  }
  return { key, x, y, z, outlines, geojson: { type: 'FeatureCollection', features } }
}

/** Does the ring reach beyond its tile's own square (into the clip buffer)? */
function touchesEdge(ring: Ring, x: number, y: number, z: number): boolean {
  const [w, n] = corner(x, y, z)
  const [e, s] = corner(x + 1, y + 1, z)
  return ring.some(([lon, lat]) => lon < w || lon > e || lat > n || lat < s)
}

/** The north-west corner of tile (x, y) at zoom z as [lon, lat]. */
function corner(x: number, y: number, z = TILE_ZOOM): [number, number] {
  const n = 2 ** z
  const lon = (x / n) * 360 - 180
  const lat = (Math.atan(Math.sinh(Math.PI * (1 - (2 * y) / n))) * 180) / Math.PI
  return [lon, lat]
}

function inRing(ring: Ring, lon: number, lat: number): boolean {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j]
    if (yi > lat !== yj > lat && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi) inside = !inside
  }
  return inside
}

const inPolygon = (rings: Ring[], lon: number, lat: number) => inRing(rings[0], lon, lat) && !rings.slice(1).some((h) => inRing(h, lon, lat))
const overlaps = (a: Outline['box'], b: Outline['box']) => a[0] <= b[2] && b[0] <= a[2] && a[1] <= b[3] && b[1] <= a[3]

/** Area in m² of a polygon's rings (outer minus holes), on a local flat projection: well under 0.1 % off at a building's size. */
export function areaM2(rings: Ring[]): number {
  const R = 6378137
  const lat0 = (rings[0].reduce((t, p) => t + p[1], 0) / rings[0].length) * (Math.PI / 180)
  const k = Math.cos(lat0)
  const ringArea = (ring: Ring) => {
    let a = 0
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) a += ring[j][0] * k * ring[i][1] - ring[i][0] * k * ring[j][1]
    return (Math.abs(a) / 2) * (Math.PI / 180) ** 2 * R * R
  }
  return rings.reduce((t, r, i) => t + (i === 0 ? ringArea(r) : -ringArea(r)), 0)
}

/**
 * The building under the point as a Footprint (`building_id` "drawn"), or null where no outline covers it. A polygon
 * cut by its tile's edge is joined with the overlapping pieces of the eight neighbouring tiles; if it is still cut
 * after that (a building wider than a tile), null — never half a building.
 */
export async function buildingAt(lat: number, lon: number): Promise<Footprint | null> {
  const [x, y] = tileOf(lat, lon)
  const tile = await loadTile(x, y)
  const found = tile.outlines.find((o) => o.box[0] <= lon && lon <= o.box[2] && o.box[1] <= lat && lat <= o.box[3] && inPolygon(o.rings, lon, lat))
  if (!found) return null
  let rings = found.rings
  if (found.cut) {
    const around = await Promise.all([-1, 0, 1].flatMap((dx) => [-1, 0, 1].filter((dy) => dx || dy).map((dy) => loadTile(x + dx, y + dy))))
    const pieces: Polygon[] = []
    for (const t of around)
      for (const o of t.outlines) {
        if (!overlaps(o.box, found.box)) continue
        // the same building's other piece shares an area with this one in the clip buffer; a neighbour that only
        // touches the wall does not
        const common = polygonClipping.intersection(found.rings as Polygon, o.rings as Polygon)
        if (common.some((p) => areaM2(p as Ring[]) > 0.5)) pieces.push(o.rings as Polygon)
      }
    const joined: MultiPolygon = polygonClipping.union(found.rings as Polygon, ...pieces)
    const whole = joined.find((p) => inPolygon(p as Ring[], lon, lat)) as Ring[] | undefined
    if (!whole) return null
    const [w, n] = corner(x - 1, y - 1)
    const [e, s] = corner(x + 2, y + 2)
    if (whole[0].some(([lo, la]) => lo <= w || lo >= e || la >= n || la <= s)) return null
    rings = whole
  }
  const area = areaM2(rings)
  const outer = rings[0]
  const centroid = { lat: outer.reduce((t, p) => t + p[1], 0) / outer.length, lon: outer.reduce((t, p) => t + p[0], 0) / outer.length }
  return {
    building_id: 'drawn',
    area_m2: Math.round(area * 10) / 10,
    centroid,
    tags: {},
    footprint: { type: 'Polygon', coordinates: rings },
    excluded: false,
  }
}

/** The tiles at zoom z (z14 by default) covering a box [west, south, east, north]. */
export function tilesIn(box: [number, number, number, number], z = TILE_ZOOM): [number, number][] {
  const [x0, y0] = tileOf(box[3], box[0], z)
  const [x1, y1] = tileOf(box[1], box[2], z)
  const out: [number, number][] = []
  for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) out.push([x, y])
  return out
}
