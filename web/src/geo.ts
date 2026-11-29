/** [west, south, east, north] -> Leaflet's [[south, west], [north, east]] */
export function toLatLngBounds(b: number[]): [[number, number], [number, number]] {
  return [
    [b[1], b[0]],
    [b[3], b[2]],
  ]
}
