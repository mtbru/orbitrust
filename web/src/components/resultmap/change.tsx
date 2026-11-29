// The map's change view, behind one small interface so that another one can replace it by swapping
// this module alone; ResultMap and the page stay as they are. Two shapes: an opaque picture (`image`):
// the view card's first row is "Change", a picture view like Before and After, with its legend bottom
// left; or a `layer` over the street map, the first row "Street map". NONE: the plain street map.
//
// `useChange` gives the Sentinel-2 change picture (kind CHANGE_KIND, opaque: a true-colour picture with
// the change painted in) when the result ships it, with only a colour bar "little … much" as its legend.
// The interim layer stays here, unused: the 30 m radar cells counted over the passes since the change
// ("where the change stayed", GET /api/results/{id}/cells); `useCellChange` draws it when there are
// cells and at least MIN_COUNTED passes since.
import { useMemo, type ReactNode } from 'react'
import type { ImageRef, Result } from '../../api/client'
import { Explain, HeatBar, Scale } from './cards'
import { useCells, useLearned } from './data'
import { CellLayer } from './layers'
import { CHANGE, MIN_COUNTED, buildingCells, cellPassesSince, changedOnAll, countSteps, day, drawnCells } from './model'

export type ChangeProps = { result: Result; compact: boolean }

/** What the layer gives the map; all null while it draws nothing. */
export type Change = {
  /** A child of the MapContainer, drawn over the street map. */
  layer: ReactNode
  /** An opaque picture shown as a view of its own, the first row "Change" (null: none). */
  image: ImageRef | null
  /** The legend card's title (may be empty), its body and its muted line; `bar`: the narrow card of a bare colour bar. */
  legend: { title: string; body: ReactNode; muted: ReactNode; bar?: boolean } | null
  /** A line and a muted line about the building (no card shows them now). */
  label: { line: string; muted: string | null } | null
}

const NONE: Change = { layer: null, image: null, legend: null, label: null }

/** The backend's kind of the Sentinel-2 change picture (change-vector magnitude of the reflectance). */
const CHANGE_KIND = 'optical_change'
const pickChange = (images: ImageRef[] | undefined): ImageRef | null =>
  (images ?? []).find((image) => image.kind === CHANGE_KIND && image.bounds?.length === 4) ?? null

/** The Sentinel-2 change picture as the first view when the result ships it, else NONE. */
export function useChange({ result }: ChangeProps): Change {
  const image = pickChange(result.images)
  if (!image) return NONE
  return {
    layer: null,
    image,
    legend: { title: '', body: <HeatBar background={BAR} />, muted: null, bar: true },
    label: null,
  }
}

/** The colour bar: from no colour (little: the untinted satellite picture) to the picture's magenta #e033ff (much). */
const BAR = 'linear-gradient(90deg, rgb(224 64 251 / 0), rgb(224 51 255))'

/** The interim layer: the counted 30 m radar cells; NONE without cells or with too few passes since. */
export function useCellChange({ result, compact }: ChangeProps): Change {
  const cells = useCells(result).data ?? null
  const learned = useLearned(result.method?.scorer)
  const toUtc = result.brackets?.all_track?.to_utc ?? null
  const since = useMemo(() => (cells ? cellPassesSince(cells, toUtc) : []), [cells, toUtc])
  const drawn = useMemo(() => (cells && since.length >= MIN_COUNTED ? drawnCells(cells, since) : []), [cells, since])
  if (!cells || since.length < MIN_COUNTED) return NONE

  const n = since.length
  return {
    layer: <CellLayer cells={drawn} />,
    image: null,
    legend: {
      title: 'Where the change stayed',
      muted: 'Fewer than 3: not drawn. A count, not a probability: chance hits rarely repeat, a lasting change does.',
      body: (
        <>
          <Explain compact={compact}>
            On how many of the {n} passes since {day(since[0].time_utc)} each {cells.cell_m} m cell was far from its own normal ({cells.threshold} spreads
            or more).
          </Explain>
          <Scale steps={countSteps(n).map((s) => ({ colour: CHANGE[s.step], label: s.label }))} />
          {!compact && learned.learned && (
            <p className="rmap-muted">The verdict comes from the method “{learned.label}”; this layer shows the classical radar measure.</p>
          )}
        </>
      ),
    },
    label: {
      line: `${changedOnAll(cells, since)} of the building's ${buildingCells(cells)} cells changed on every pass since`,
      muted: `${n} passes, ${day(since[0].time_utc)} to ${day(since[n - 1].time_utc, { year: true })}`,
    },
  }
}
