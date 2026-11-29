// The building, the analysed square and the before/after pictures on the map.
import type { GeoJsonObject } from 'geojson'
import { useState } from 'react'
import { GeoJSON, ImageOverlay, Rectangle } from 'react-leaflet'
import type { ImageRef, Result } from '../api/client'
import { useService } from '../approach'
import { fmtDate, fmtShare } from '../format'
import { toLatLngBounds } from '../geo'
import { BaseMap } from './BaseMap'

type Source = 'optical' | 'radar' | 'change'

const SOURCES: { key: Source; label: string }[] = [
  { key: 'optical', label: 'Optical' },
  { key: 'radar', label: 'Radar' },
  { key: 'change', label: 'Change' },
]

function pick(images: ImageRef[], kind: ImageRef['kind']) {
  return images.find((image) => image.kind === kind && image.bounds) ?? null
}

export function PictureMap({ result }: { result: Result }) {
  const { url: apiUrl } = useService()
  const images = result.images ?? []
  const found = {
    optical: [pick(images, 'optical_before'), pick(images, 'optical_after')] as const,
    radar: [pick(images, 'radar_before'), pick(images, 'radar_after')] as const,
    change: [null, pick(images, 'optical_change') ?? pick(images, 'radar_change')] as const,
  }
  const has = (source: Source) => found[source][0] != null || found[source][1] != null
  const first = SOURCES.find((s) => has(s.key))?.key ?? null
  const [source, setSource] = useState<Source | null>(first)
  // 0 = before, 100 = after; the after picture fades in over the before picture.
  const [fade, setFade] = useState(100)
  const [showPictures, setShowPictures] = useState(true)

  const current = source ? found[source] : ([null, null] as const)
  const [before, after] = current
  const fades = source !== 'change' && before != null && after != null
  const chipBounds = result.chip?.bounds ? toLatLngBounds(result.chip.bounds) : null
  const centre = result.building.centroid ?? result.chip?.centre ?? { lat: 48.5, lon: 31.5 }
  const mapBounds = chipBounds ?? [
    [centre.lat - 0.01, centre.lon - 0.015],
    [centre.lat + 0.01, centre.lon + 0.015],
  ]
  const shown = [before, after].filter((image): image is ImageRef => image != null)
  const credits = [...new Set(shown.map((image) => image.attribution).filter(Boolean))]

  return (
    <div className="pictures">
      <div className="pictures__map">
        <BaseMap bounds={mapBounds as [[number, number], [number, number]]} className="map map--claim">
          {showPictures && before && fades && (
            <ImageOverlay url={apiUrl(before.url)} bounds={toLatLngBounds(before.bounds!)} opacity={1} />
          )}
          {showPictures && !fades && (after ?? before) && (
            <ImageOverlay url={apiUrl((after ?? before)!.url)} bounds={toLatLngBounds((after ?? before)!.bounds!)} opacity={1} />
          )}
          {showPictures && fades && after && (
            <ImageOverlay url={apiUrl(after.url)} bounds={toLatLngBounds(after.bounds!)} opacity={fade / 100} />
          )}
          {chipBounds && (
            <Rectangle bounds={chipBounds} pathOptions={{ color: '#1d4e6e', weight: 1.5, dashArray: '6 5', fill: false }} />
          )}
          <GeoJSON
            key={result.building.id}
            data={result.building.footprint as unknown as GeoJsonObject}
            style={{ color: '#17212b', weight: 5, opacity: 0.7, fill: false }}
          />
          <GeoJSON
            key={`${result.building.id}-inner`}
            data={result.building.footprint as unknown as GeoJsonObject}
            style={{ color: '#ffd23f', weight: 2.5, fillOpacity: 0 }}
          />
        </BaseMap>
      </div>

      <div className="pictures__side">
        <div className="segmented" role="group" aria-label="Pictures">
          {SOURCES.map((s) => (
            <button
              key={s.key}
              type="button"
              aria-pressed={source === s.key}
              disabled={!has(s.key)}
              title={has(s.key) ? undefined : 'No such picture for this claim'}
              onClick={() => setSource(s.key)}
            >
              {s.label}
            </button>
          ))}
        </div>

        {!has('optical') && (
          <p className="notice notice--info">
            No clear optical picture: every Sentinel-2 scene around the change was too cloudy. The radar pictures show
            what the method measured.
          </p>
        )}

        {fades && (
          <div className="fader">
            <div className="fader__ends">
              <button type="button" className="linkish" onClick={() => setFade(0)}>
                Before
              </button>
              <button type="button" className="linkish" onClick={() => setFade(100)}>
                After
              </button>
            </div>
            <input
              type="range"
              min={0}
              max={100}
              value={fade}
              onChange={(event) => setFade(Number(event.target.value))}
              aria-label="Fade between the picture before and after"
            />
          </div>
        )}

        <label className="check">
          <input type="checkbox" checked={showPictures} onChange={(event) => setShowPictures(event.target.checked)} />
          Show the pictures on the map
        </label>

        <dl className="captions">
          {shown.map((image) => (
            <div key={image.name} className={fades && image === after && fade < 50 ? 'is-faded' : undefined}>
              <dt>{image.title}</dt>
              <dd>
                {image.product ?? image.source}
              </dd>
            </div>
          ))}
        </dl>
        {credits.map((credit) => (
          <p key={credit} className="credit credit--picture">
            {credit}
          </p>
        ))}

        <p className="pictures__key">
          <span className="key-swatch key-swatch--building" /> building outline
          <span className="key-swatch key-swatch--chip" /> analysed square, {(result.chip?.size_px ?? 300) * (result.chip?.pixel_m ?? 10) / 1000} km
        </p>

        {(result.optical ?? []).length > 0 && (
          <details className="scenes">
            <summary>Sentinel-2 scenes considered ({result.optical!.length})</summary>
            <table>
              <thead>
                <tr>
                  <th scope="col">Date</th>
                  <th scope="col" className="num">
                    Cloud in square
                  </th>
                  <th scope="col">Used</th>
                </tr>
              </thead>
              <tbody>
                {result.optical!.map((scene) => (
                  <tr key={scene.product}>
                    <td>{fmtDate(scene.time_utc)}</td>
                    <td className="num">{fmtShare(scene.cloud_share_chip)}</td>
                    <td>{scene.used_for ?? '–'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        )}
      </div>
    </div>
  )
}
