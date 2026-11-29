import 'leaflet/dist/leaflet.css'
import type { LatLngBoundsExpression } from 'leaflet'
import type { ReactNode } from 'react'
import { MapContainer, TileLayer } from 'react-leaflet'

/** OpenStreetMap tiles only; no Google or Esri imagery. */
export function BaseMap({
  bounds,
  className,
  zoomControl = true,
  children,
}: {
  bounds: LatLngBoundsExpression
  className?: string
  /** false: the page places its own <ZoomControl />. */
  zoomControl?: boolean
  children?: ReactNode
}) {
  return (
    <MapContainer bounds={bounds} boundsOptions={{ padding: [24, 24] }} className={className ?? 'map'} zoomSnap={0.25} zoomControl={zoomControl} scrollWheelZoom>
      <TileLayer
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        maxZoom={19}
      />
      {children}
    </MapContainer>
  )
}
