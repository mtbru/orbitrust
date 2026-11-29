// The map's drawn layers: the claimed building's outline, the 30 m cells of the interim change layer
// and the Sentinel-2 pictures under them.
import { ImageOverlay, Pane, Polygon } from 'react-leaflet'
import type { ImageRef } from '../../api/client'
import { toLatLngBounds } from '../../geo'
import { CHANGE, type DrawnCell, type Rings } from './model'

/** The claim's building in every view and for every verdict: 2 px ink on a 5.5 px white line, never filled. */
export function Outline({ rings }: { rings: Rings }) {
  return (
    <Pane name="rmap-outline" style={{ zIndex: 430 }}>
      <Polygon positions={rings} pathOptions={{ color: '#fff', weight: 5.5, opacity: 0.95, fill: false, lineJoin: 'round' }} interactive={false} />
      <Polygon positions={rings} pathOptions={{ color: '#17212b', weight: 2, fill: false, lineJoin: 'round', className: 'rmap-outline' }} interactive={false} />
    </Pane>
  )
}

/** One polygon per drawn 30 m cell; building cells at 0.92, the others at 0.6; 1 px white edge. */
export function CellLayer({ cells }: { cells: DrawnCell[] }) {
  return (
    <Pane name="rmap-cells" style={{ zIndex: 410 }}>
      {cells.map((cell) => (
        <Polygon
          key={cell.key}
          positions={cell.quad}
          interactive={false}
          pathOptions={{ color: '#fff', weight: 1, opacity: 1, fillColor: CHANGE[cell.step], fillOpacity: cell.inBuilding ? 0.92 : 0.6, className: 'rmap-cell' }}
        />
      ))}
    </Pane>
  )
}

/**
 * A picture with bounds (a Sentinel-2 picture) in its own pane under cells and outline, unfiltered, with its
 * own credit in the attribution. `shown` false keeps it loaded but invisible, so a flip shows it at once.
 */
export function PictureLayer({ image, url, pane, shown = true, opacity = 1 }: { image: ImageRef; url: string; pane: string; shown?: boolean; opacity?: number }) {
  return (
    <Pane name={pane} style={{ zIndex: 405 }}>
      <ImageOverlay
        url={url}
        bounds={toLatLngBounds(image.bounds!)}
        opacity={shown ? opacity : 0}
        attribution={image.attribution || 'Contains modified Copernicus Sentinel data'}
      />
    </Pane>
  )
}
