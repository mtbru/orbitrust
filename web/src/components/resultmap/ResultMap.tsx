// The map after a check: the claimed building's outline on one view, inside the page's map slot.
//
// Interface to the page (stable; the page builds against it):
//   <ResultMap result={result} />
//   - result: the claim's Result as served by GET /api/results/{claim_id}.
// The component fills its parent (width and height 100 %); the parent gives it a size
// (840 x 398 up to 1420 x 688 in the claim page). The view card top right picks what the map shows:
// the street map (with the layer of `./change` over it once that draws one; swap that module to add
// it), the Sentinel-2 picture before or after. Every view keeps the same place and zoom and the same
// plain outline.
import 'leaflet/dist/leaflet.css'
import './resultmap.css'
import { LatLngBounds, point, type Map as LeafletMap } from 'leaflet'
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from 'react'
import { AttributionControl, MapContainer, TileLayer, ZoomControl, useMap } from 'react-leaflet'
import type { ImageRef, LatLon, Result } from '../../api/client'
import { useService } from '../../approach'
import { Legend, ViewCard, type View, type ViewRow } from './cards'
import { useChange } from './change'
import { Outline, PictureLayer } from './layers'
import { changeSubLine, subLine, thumbPosition, toRings, type Rings } from './model'
import streetsThumb from './streets-thumb.svg'

export type ResultMapProps = {
  result: Result
}

/** Below this map height the view card and the legend are the short ones. */
const COMPACT_H = 450
const MAX_ZOOM = 16.75

function pick(images: ImageRef[] | undefined, kind: ImageRef['kind']) {
  return (images ?? []).find((image) => image.kind === kind && image.bounds && image.bounds.length === 4) ?? null
}

function boundsOf(rings: Rings): LatLngBounds {
  const b = new LatLngBounds([])
  for (const poly of rings) for (const ring of poly) for (const p of ring) b.extend(p)
  return b
}

/** The outline about a sixth of the map's width (at most half its height), at most zoom 16.75, centred. */
function fitOutline(map: LeafletMap, bounds: LatLngBounds) {
  const size = map.getSize()
  if (size.x === 0 || size.y === 0) return
  const zoom = Math.min(map.getBoundsZoom(bounds, false, point(size.x * (5 / 6), size.y / 2)), MAX_ZOOM)
  map.setView(bounds.getCenter(), zoom, { animate: false })
}

/** Keeps the view fitted, on mount and on a new slot size; choosing a view never moves it. */
function ViewKeeper({ bounds }: { bounds: LatLngBounds }) {
  const map = useMap()
  useEffect(() => {
    fitOutline(map, bounds)
    const el = map.getContainer()
    let last = `${el.clientWidth}x${el.clientHeight}`
    const observer = new ResizeObserver(() => {
      const now = `${el.clientWidth}x${el.clientHeight}`
      if (now === last) return
      last = now
      map.invalidateSize({ animate: false })
      fitOutline(map, bounds)
    })
    observer.observe(el)
    return () => observer.disconnect()
  }, [map, bounds])
  return null
}

/** A Sentinel-2 picture's small picture: cropped on the building; a missing one is a flat grey. */
function pictureThumb(image: ImageRef | null, url: string, at: LatLon): CSSProperties {
  if (!image) return { background: '#d4dae0' }
  const [x, y] = thumbPosition(image.bounds!, at)
  return { backgroundImage: `url("${url}")`, backgroundSize: '430%', backgroundPosition: `${x}% ${y}%` }
}

export function ResultMap({ result }: ResultMapProps) {
  const { url: apiUrl } = useService()
  const rings = useMemo(() => toRings(result.building.footprint), [result.building.footprint])
  const centre = result.building.centroid ?? result.chip?.centre ?? { lat: 48.5, lon: 31.5 }
  const bounds = useMemo(
    () => (rings ? boundsOf(rings) : new LatLngBounds([centre.lat - 0.0005, centre.lon - 0.0008], [centre.lat + 0.0005, centre.lon + 0.0008])),
    [rings, centre.lat, centre.lon],
  )

  // the slot's height: a low slot gets the short card
  const boxRef = useRef<HTMLDivElement>(null)
  const [height, setHeight] = useState(0)
  useLayoutEffect(() => {
    const el = boxRef.current
    if (!el) return
    const measure = () => setHeight(el.clientHeight)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  const compact = height > 0 && height < COMPACT_H

  // the first view: the change picture when the result has it, else the street map (with a change layer, if any)
  const change = useChange({ result, compact })
  const heat = change.image

  // the chosen view; the page opens on the first row
  const [shows, setShows] = useState<View>(heat ? 'change' : 'map')
  const before = pick(result.images, 'optical_before')
  const after = pick(result.images, 'optical_after')
  const picture = shows === 'before' ? before : shows === 'after' ? after : shows === 'change' ? heat : null

  const at: LatLon = result.building.centroid ?? { lat: bounds.getCenter().lat, lon: bounds.getCenter().lng }
  const pictureRow = (view: 'before' | 'after', name: string, image: ImageRef | null): ViewRow => ({
    view,
    name,
    sub: image ? subLine(image.title) : 'no clear Sentinel-2 picture',
    thumb: pictureThumb(image, image ? apiUrl(image.url) : '', at),
    disabled: image == null,
  })
  const street: ViewRow = { view: 'map', name: 'Street map', sub: 'OpenStreetMap', thumb: { background: `#e9ecee url("${streetsThumb}") center / cover` }, disabled: false }
  // with the change picture: Change first, the street map last (the opaque picture would hide it otherwise)
  const rows: ViewRow[] = heat
    ? [
        { view: 'change', name: 'Change', sub: changeSubLine(heat.title), thumb: pictureThumb(heat, apiUrl(heat.url), at), disabled: false },
        pictureRow('before', 'Before', before),
        pictureRow('after', 'After', after),
        street,
      ]
    : [street, pictureRow('before', 'Before', before), pictureRow('after', 'After', after)]

  return (
    <div ref={boxRef} className={`rmap${compact ? ' rmap--compact' : ''}${picture ? ' rmap--picture' : ''}`} data-shows={shows}>
      <MapContainer className="rmap__map" bounds={bounds} zoomSnap={0.25} zoomDelta={0.5} zoomControl={false} attributionControl={false} scrollWheelZoom>
        <AttributionControl position="bottomright" prefix={false} />
        {!picture && (
          <TileLayer
            url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
            attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
            maxZoom={19}
          />
        )}
        <ZoomControl position="bottomright" />
        {/* the pictures stay loaded while one is shown, so that choosing another shows it at once */}
        {picture && heat && <PictureLayer image={heat} url={apiUrl(heat.url)} pane="rmap-change" shown={shows === 'change'} />}
        {picture && before && <PictureLayer image={before} url={apiUrl(before.url)} pane="rmap-before" shown={shows === 'before'} />}
        {picture && after && <PictureLayer image={after} url={apiUrl(after.url)} pane="rmap-after" shown={shows === 'after'} />}
        {!picture && change.layer}
        {rings && <Outline rings={rings} />}
        <ViewKeeper bounds={bounds} />
      </MapContainer>

      <ViewCard rows={rows} value={shows} onChange={setShows} />

      {change.legend && (heat ? shows === 'change' : !picture) && (
        <Legend compact={compact} title={change.legend.title} muted={change.legend.muted} bar={change.legend.bar}>
          {change.legend.body}
        </Legend>
      )}
    </div>
  )
}
