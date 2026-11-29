// The claim page: a claimant finds their building, gives the date, and runs the check.
// One sheet in three numbered steps beside a map that fills the rest of the window.
import { keepPreviousData, useMutation, useQuery, type UseMutationResult } from '@tanstack/react-query'
import type { GeoJsonObject } from 'geojson'
import { canvas, geoJSON, type GeoJSON as GeoJSONLayer, type GeoJSONOptions, type LeafletMouseEvent, type Map as LeafletMap } from 'leaflet'
import { useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from 'react'
import { CircleMarker, GeoJSON, useMap, useMapEvents, ZoomControl } from 'react-leaflet'
import { useNavigate } from 'react-router'
import { ApiError, type Estimate, type Footprint, type GeocodeResult, type Job, type Service } from '../api/client'
import { useService } from '../approach'
import { ATTRIBUTION, buildingAt, loadTile, tilesIn } from '../buildingTiles'
import { BaseMap } from '../components/BaseMap'
import { ErrorPanel } from '../components/ErrorPanel'
import { PlaceField, type Example, type Hit } from '../components/PlaceField'
import { t } from '../i18n'

const TODAY = new Date().toISOString().slice(0, 10)

const UKRAINE: [[number, number], [number, number]] = [
  [44.3, 22.1],
  [52.4, 40.2],
]

/** Building outlines are drawn from this zoom on, all the time. */
const OUTLINES_ZOOM = 15

/** A point on the map; `osmId` comes with a search hit that names its outline. */
type Pin = { lat: number; lon: number; osmId?: string | null }

/** Nominatim allows one request per second; never ask faster than that. */
let lastGeocode = 0
async function geocodeThrottled(api: Service['api'], text: string): Promise<GeocodeResult> {
  const wait = lastGeocode + 1100 - Date.now()
  if (wait > 0) await new Promise((resolve) => setTimeout(resolve, wait))
  lastGeocode = Date.now()
  return api.geocode(text)
}

/** The building's own name from its OpenStreetMap tags, if it has one. */
const tagName = (building: Footprint) => building.tags?.['name:en'] || building.tags?.name || null

export function NewClaim() {
  const { api, base } = useService()
  // The prepared examples drop down from the place field; never waited on, and a service without them shows none.
  const examples = useQuery({ queryKey: ['examples', base], queryFn: () => api.examples(), staleTime: Infinity, retry: false })
  const [pin, setPin] = useState<Pin | null>(null)
  const [chosen, setChosen] = useState<Footprint | null>(null)
  // The label of the search hit the current building was reached by, if any.
  const [hitLabel, setHitLabel] = useState<string | null>(null)
  const [date, setDate] = useState('')
  const [time, setTime] = useState('')
  const mapRef = useRef<LeafletMap | null>(null)
  const search = useMutation({ mutationFn: (text: string) => geocodeThrottled(api, text) })

  const footprint = useQuery({
    queryKey: ['footprint', pin?.lat, pin?.lon, pin?.osmId ?? null],
    // The service's outline first (its prepared areas, or a search hit's OpenStreetMap id); where it has none, the
    // building of OpenFreeMap's tiles under the point, as an outline drawn for this claim.
    queryFn: async () => {
      try {
        return await api.footprint(pin!.lat, pin!.lon, pin!.osmId)
      } catch (error) {
        // also when a search hit's OpenStreetMap id is unknown to the service: the building under the hit's point
        if (!(error instanceof ApiError && error.status === 404)) throw error
        const drawn = await buildingAt(pin!.lat, pin!.lon).catch(() => null)
        if (drawn) return drawn
        throw error
      }
    },
    enabled: pin != null && chosen == null,
    retry: false,
  })
  const building = chosen ?? (pin ? footprint.data : null) ?? null
  const name = (building && (hitLabel ?? tagName(building))) || null
  // The outline came by its id (a search hit's OpenStreetMap id, or a prepared example's building): the service checks it itself.
  // (not for an outline taken from the map tiles: that one is posted as drawn)
  const osmId = (chosen == null && building?.building_id !== 'drawn' && pin?.osmId) || null
  const check = useCheck({ building, pin, osmId, date, time, label: name ?? building?.building_id ?? 'Claim' })

  function placePin(lat: number, lon: number, label: string | null = null, osmId: string | null = null) {
    if (check.locked) return
    search.reset()
    setChosen(null)
    setHitLabel(label)
    setPin({ lat, lon, osmId })
    check.clear()
  }

  function pickHit(hit: Hit) {
    placePin(hit.lat, hit.lon, hit.label, hit.osm_id ?? null)
    mapRef.current?.setView([hit.lat, hit.lon], 17)
  }

  function pickExample(example: Example) {
    // The example's own building ("case/…" or an OpenStreetMap way) goes with the pin, as a search hit's osm_id does.
    placePin(example.lat, example.lon, example.label, example.building_id)
    setDate(example.claimed_date)
    mapRef.current?.setView([example.lat, example.lon], 17)
  }

  function change() {
    setChosen(null)
    setHitLabel(null)
    setPin(null)
    check.clear()
  }

  return (
    <main className="page--fit claim-page">
      <section className="sheet">
        <div className="sheet__head">
          <h1 className="sheet__title">{t('title')}</h1>
          <p className="sheet__lede">{t('lede')}</p>
        </div>

        <div className="rows">
          {/* Step 1 is one slot of a fixed height: the place field or the chosen building's card, with its notice
              under it, so that step 2 never moves. */}
          {building ? (
            <div className="row row--text row--slot">
              <RowLabel no={1}>{t('step_building')}</RowLabel>
              <div className="row__value">
                {/* the id and the outline's area are not shown; checks read them here */}
                <div className="chosen" data-building-id={building.building_id} data-area-m2={building.area_m2}>
                  <p className="building__name" title={name ?? undefined}>
                    {name ?? t('picked_on_map')}
                  </p>
                  {!check.busy && (
                    <button type="button" className="link" onClick={change}>
                      {t('change')}
                    </button>
                  )}
                </div>
              </div>
            </div>
          ) : (
            <div className="row row--slot">
              <RowLabel no={1} htmlFor="place">
                {t('step_building')}
              </RowLabel>
              <div className="row__value">
                <PlaceField
                  searching={search.isPending}
                  onSearch={(text) => search.mutate(text)}
                  onPick={pickHit}
                  examples={examples.data?.examples ?? []}
                  onExample={pickExample}
                />
                {pin == null ? <SearchAnswer search={search} onPick={pickHit} /> : footprint.isFetching && <p className="hint">{t('loading_building')}</p>}
              </div>
              {pin != null && footprint.isError && !footprint.isFetching && footprint.error instanceof ApiError && footprint.error.status === 404 && (
                <div className="notice row__wide">
                  <p>{t('no_building')}</p>
                </div>
              )}
            </div>
          )}

          <div className="row">
            <RowLabel no={2}>{t('step_date')}</RowLabel>
            <div className="row__value">
              <div className="pair">
                <label>
                  <input
                    type="date"
                    aria-label={t('date_label')}
                    value={date}
                    max={TODAY}
                    disabled={check.busy}
                    onChange={(e) => {
                      setDate(e.target.value)
                      check.clear()
                    }}
                  />
                </label>
                <label title={t('time_title')}>
                  <input type="time" aria-label={t('time_label')} value={time} disabled={check.busy} onChange={(e) => setTime(e.target.value)} />
                </label>
              </div>
            </div>
          </div>

        </div>

        <RunFoot
          check={check}
          building={building}
          date={date}
          after={building && !building.excluded && building.area_m2 < 2000 && <p className="notice">{t('small_building')}</p>}
        >
          {building?.excluded && (
            <div className="notice notice--problem" role="alert">
              <p className="notice__title">{t('excluded_title')}</p>
              <p>{building.excluded_reason}</p>
            </div>
          )}
          {!building && pin != null && footprint.isError && !footprint.isFetching && !(footprint.error instanceof ApiError && footprint.error.status === 404) && (
            <ErrorPanel error={footprint.error} what="the building at this point" />
          )}
        </RunFoot>
      </section>

      <div className="claim-page__map">
        <BaseMap bounds={UKRAINE} className="map map--claimant" zoomControl={false}>
          <ZoomControl position="bottomright" />
          <MapHandle mapRef={mapRef} />
          <ClickToPin onClick={(lat, lon) => placePin(lat, lon)} />
          <BuildingOutlines
            selectedId={building?.building_id ?? null}
            onChoose={(item) => {
              if (check.locked) return
              search.reset()
              setChosen(item)
              setHitLabel(null)
              setPin(item.centroid ? { lat: item.centroid.lat, lon: item.centroid.lon } : pin)
              check.clear()
            }}
          />
          {building?.footprint && (
            <GeoJSON
              key={`${building.building_id}-${building.excluded}`}
              data={building.footprint as unknown as GeoJsonObject}
              style={{ color: building.excluded ? '#66707c' : '#1d4e6e', weight: 3, fillOpacity: 0.15 }}
            />
          )}
          {pin && (
            <CircleMarker center={[pin.lat, pin.lon]} radius={6} pathOptions={{ color: '#fff', weight: 2, fillColor: '#17212b', fillOpacity: 1 }} />
          )}
        </BaseMap>
      </div>
    </main>
  )
}

/** The row's label, with the step number hanging in the sheet's left inset. */
function RowLabel({ no, htmlFor, children }: { no?: number; htmlFor?: string; children: ReactNode }) {
  const number = no != null && (
    <span className="no" aria-hidden="true">
      {no}
    </span>
  )
  return htmlFor ? (
    <label className="row__label" htmlFor={htmlFor}>
      {number}
      {children}
    </label>
  ) : (
    <div className="row__label">
      {number}
      {children}
    </div>
  )
}

function MapHandle({ mapRef }: { mapRef: RefObject<LeafletMap | null> }) {
  const map = useMap()
  useEffect(() => {
    mapRef.current = map
    // OpenStreetMap's credit is the page's only one; without Leaflet's prefix it stays short.
    map.attributionControl?.setPrefix(false)
  }, [map, mapRef])
  return null
}

function ClickToPin({ onClick }: { onClick: (lat: number, lon: number) => void }) {
  useMapEvents({ click: (event: LeafletMouseEvent) => onClick(event.latlng.lat, event.latlng.lng) })
  return null
}

type SearchMutation = UseMutationResult<GeocodeResult, Error, string>

/** Under the search field: a hint, the hits, or why there are none. */
function SearchAnswer({ search, onPick }: { search: SearchMutation; onPick: (hit: Hit) => void }) {
  if (search.isPending) return <p className="hint">{t('searching')}</p>
  if (search.isError) return <ErrorPanel error={search.error} what="the address search" />
  if (search.isSuccess && search.data.hits.length === 0) return <p className="hint">{t('no_hits')}</p>
  if (search.isSuccess)
    return (
      <ul className="hits">
        {search.data.hits.map((hit) => (
          <li key={`${hit.lat},${hit.lon}`}>
            <button type="button" className="hits__item" onClick={() => onPick(hit)}>
              <span className="hits__place">{hit.label}</span>
            </button>
          </li>
        ))}
      </ul>
    )
  return <p className="hint">{t('map_hint')}</p>
}

/** The map's view in the shape the outline sources ask for. */
function viewOf(map: LeafletMap) {
  const b = map.getBounds()
  return { zoom: map.getZoom(), box: [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()] as [number, number, number, number] }
}

/** OpenFreeMap's tiles hold buildings from their zoom 13 on: the outlines are drawn from this map zoom. */
const DRAW_ZOOM = 13

/** Thinner and lighter strokes further out, so that a wide view does not turn into a grey mass. */
const tileStyle = (zoom: number) =>
  zoom < 14
    ? { color: '#57626e', weight: 0.5, opacity: 0.5, fillOpacity: 0 }
    : zoom < 15
      ? { color: '#57626e', weight: 0.7, opacity: 0.6, fillOpacity: 0.03 }
      : { color: '#57626e', weight: 1, opacity: 0.75, fillOpacity: 0.05 }

/**
 * From zoom 13 on, every building in view is outlined, all the time and anywhere: OpenFreeMap's tiles (z13 at map
 * zooms 13 and 14, z14 from 15) drawn on one canvas in their own pane (not clickable themselves: a click on the map looks the
 * building up, see the footprint query); below zoom 13 the pane fades out. From zoom 15 the service's own outlines are
 * drawn over them where it has them (they carry the building's id; a click chooses one directly).
 */
function BuildingOutlines({ selectedId, onChoose }: { selectedId: string | null; onChoose: (item: Footprint) => void }) {
  const { api, base } = useService()
  const map = useMap()
  const [view, setView] = useState(() => viewOf(map))
  useMapEvents({ moveend: () => setView(viewOf(map)) })
  const on = view.zoom >= OUTLINES_ZOOM
  const drawn = view.zoom >= DRAW_ZOOM
  // z13 tiles up to map zoom 14 (a quarter as many as z14 ones for the same view), z14 from 15
  const tileZoom = view.zoom < 15 ? 13 : 14

  const own = useQuery({
    queryKey: ['buildings', base, view.box],
    queryFn: () => api.buildings(view.box),
    enabled: on,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
    retry: false,
  })

  // The tiles in view drawn, one layer per tile; tiles that left the view are taken off. On the container, for
  // checks: data-outlines "drawn/wanted", data-outlines-view counts the views, data-outlines-ms is the time from
  // the view's moveend until all its tiles were drawn.
  const renderer = useMemo(() => {
    if (!map.getPane('outlines')) {
      const pane = map.createPane('outlines')
      pane.style.zIndex = '390' // under the overlay pane: the chosen and the service's outlines stay on top
      pane.style.transition = 'opacity 0.4s'
    }
    return canvas({ padding: 0.3, pane: 'outlines' })
  }, [map])
  const layers = useRef(new Map<string, GeoJSONLayer>())
  useEffect(() => {
    // below zoom 13 the tiles hold no buildings: the last outlines fade out instead of vanishing
    map.getPane('outlines')!.style.opacity = drawn ? '1' : '0'
    if (!drawn) return
    const wanted = tilesIn(view.box, tileZoom)
    const keys = new Set(wanted.map(([x, y]) => `${tileZoom}/${x}/${y}`))
    for (const [key, layer] of layers.current)
      if (!keys.has(key)) {
        layer.remove()
        layers.current.delete(key)
      } else layer.setStyle(tileStyle(view.zoom))
    const data = map.getContainer().dataset
    const started = performance.now()
    data.outlinesView = String(Number(data.outlinesView ?? 0) + 1)
    delete data.outlinesMs
    const mark = () => {
      const done = [...keys].filter((k) => layers.current.has(k)).length
      data.outlines = `${done}/${keys.size}`
      if (done === keys.size) data.outlinesMs = String(Math.round(performance.now() - started))
    }
    mark()
    let live = true
    for (const [x, y] of wanted) {
      const key = `${tileZoom}/${x}/${y}`
      if (layers.current.has(key)) continue
      loadTile(x, y, tileZoom)
        .then((tile) => {
          if (!live || layers.current.has(key)) return
          // (the options reach every polygon the layer makes, the canvas renderer among them)
          const options = { renderer, interactive: false, style: tileStyle(view.zoom) }
          const layer = geoJSON(tile.geojson, options as GeoJSONOptions)
          layer.addTo(map)
          layers.current.set(key, layer)
          mark()
        })
        .catch(() => {})
    }
    return () => {
      live = false
    }
  }, [drawn, tileZoom, view, map, renderer])
  useEffect(() => {
    const all = layers.current
    return () => {
      for (const layer of all.values()) layer.remove()
      all.clear()
    }
  }, [])
  useEffect(() => {
    const control = map.attributionControl
    if (!drawn || !control) return
    control.addAttribution(ATTRIBUTION)
    return () => {
      control.removeAttribution(ATTRIBUTION)
    }
  }, [drawn, map])

  if (!on || !own.data) return null
  return (
    <>
      {own.data.buildings
        .filter((item) => item.building_id !== selectedId)
        .map((item) => (
          <GeoJSON
            key={item.building_id}
            data={item.footprint as unknown as GeoJsonObject}
            style={{ color: '#3d4853', weight: 1.5, fillOpacity: 0.08, dashArray: item.excluded ? '4 4' : undefined }}
            eventHandlers={{
              click: (event) => {
                event.originalEvent.stopPropagation()
                onChoose(item)
              },
            }}
          />
        ))}
    </>
  )
}

// ---------- step 3: run ----------

type Check = ReturnType<typeof useCheck>

/** Sending the claim and following its job until the record exists. */
function useCheck({
  building,
  pin,
  osmId,
  date,
  time,
  label,
}: {
  building: Footprint | null
  pin: Pin | null
  osmId: string | null
  date: string
  time: string
  label: string
}) {
  const { api } = useService()
  const navigate = useNavigate()
  const [jobId, setJobId] = useState<string | null>(null)
  // The service's estimate for a place it has not cached: the check waits for a yes.
  const [ask, setAsk] = useState<Estimate | null>(null)
  // The claim is on its way to the service (the estimate before it is not: a question may come back instead).
  const [posting, setPosting] = useState(false)
  const centre = building?.centroid ?? pin
  const estimate = async () => (centre ? api.estimate(centre.lat, centre.lon, date, osmId) : null)
  const submit = useMutation({
    mutationFn: async (confirm: boolean): Promise<{ job: Job } | { ask: Estimate }> => {
      if (!confirm) {
        // A service without estimates (an older one, the mock of another branch) just runs the check.
        const found = await estimate().catch(() => null)
        if (found && (found.needs_confirm || !found.allowed)) return { ask: found }
      }
      setPosting(true)
      try {
        const job = await api.postClaim({
          claim_id: `c-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`,
          label,
          // The service takes an outline, or a pin (with the outline's OpenStreetMap id when a hit named it).
          footprint: osmId ? null : ((building?.footprint as Record<string, unknown> | undefined) ?? null),
          pin: (osmId || !building?.footprint) && pin ? { lat: pin.lat, lon: pin.lon } : null,
          osm_id: osmId,
          claimed_date: date,
          claimed_time: time || null,
          lang: 'en',
          confirm: confirm || null,
        })
        return { job }
      } catch (error) {
        // Not cached after all (409): ask, with the service's own estimate.
        if (error instanceof ApiError && error.status === 409 && !confirm) {
          const found = await estimate().catch(() => null)
          if (found) return { ask: found }
        }
        throw error
      }
    },
    onSuccess: (answer) => {
      if ('ask' in answer) setAsk(answer.ask)
      else {
        setAsk(null)
        setJobId(answer.job.job_id)
      }
    },
    onSettled: () => setPosting(false),
  })
  const job = useQuery({
    queryKey: ['job', jobId],
    queryFn: () => api.job(jobId!),
    enabled: jobId != null,
    // A job that cannot be read (the service lost it, or went away) is not asked for again.
    retry: false,
    refetchInterval: (query) => {
      if (query.state.error) return false
      const state = query.state.data?.state
      return state === 'done' || state === 'failed' ? false : 1500
    },
  })

  useEffect(() => {
    if (job.data?.state === 'done' && job.data.claim_id) navigate(`/claims/${encodeURIComponent(job.data.claim_id)}`)
  }, [job.data, navigate])

  const current = jobId != null ? job.data : undefined
  // Checking, from the post until the result page opens: also before the job's first answer and on "done" (one frame
  // before the navigation), so the button never comes back in between.
  const ended = current?.state === 'failed' || (current?.state === 'done' && !current.claim_id)
  const busy = posting || (jobId != null && !job.isError && !ended)
  return {
    submit,
    job,
    current,
    busy,
    /** No new building while anything is on its way, the estimate included. */
    locked: busy || submit.isPending,
    ask,
    start: () => {
      if (submit.isPending) return
      setJobId(null)
      submit.mutate(false)
    },
    confirm: () => {
      if (submit.isPending) return
      setJobId(null)
      submit.mutate(true)
    },
    clear: () => {
      setJobId(null)
      setAsk(null)
      submit.reset()
    },
  }
}

/**
 * Step 3; `children` are the notices about the chosen building above the button (step 1 keeps its height), `after` a
 * notice under it, in place of the note line when there is no note.
 */
function RunFoot(props: { check: Check; building: Footprint | null; date: string; children?: ReactNode; after?: ReactNode }) {
  const { check, building, date, children, after } = props
  const { submit, job, current, busy, ask } = check
  const failed = current?.state === 'failed'
  const problem = failed || submit.isError || (job.isError && !busy)
  const asking = ask != null && !busy && !problem

  let note: string | null = null
  if (busy || problem) note = null
  else if (!building && !date) note = t('need_both')
  else if (!building) note = null
  else if (building.excluded) note = t('need_other')
  else if (!date) note = t('need_date')
  const blocked = !building || building.excluded || !date || (asking && !ask.allowed)

  return (
    <div className="sheet__foot">
      {children}
      {failed && (
        <div className="notice notice--problem" role="alert">
          <p className="notice__title">{t('failed_title')}</p>
          <p>{current.error || current.message}</p>
        </div>
      )}
      {submit.isError &&
        (submit.error instanceof ApiError && submit.error.status === 409 ? (
          <div className="notice notice--problem" role="alert">
            <p className="notice__title">{t('not_cached_title')}</p>
            <p>{submit.error.message}</p>
          </div>
        ) : (
          <ErrorPanel error={submit.error} what="the claim" />
        ))}
      {job.isError &&
        !failed &&
        (job.error instanceof ApiError && job.error.status === 404 ? (
          <div className="notice notice--problem" role="alert">
            <p className="notice__title">{t('failed_title')}</p>
            <p>{t('job_lost')}</p>
          </div>
        ) : (
          <ErrorPanel error={job.error} what="the progress of the check" onRetry={() => job.refetch()} />
        ))}
      {asking && <Confirm estimate={ask} />}
      <div className="foot__lead">
        <span className="no" aria-hidden="true">
          3
        </span>
        {busy ? (
          <Status job={current} />
        ) : (
          <button
            type="button"
            className="button button--primary button--large"
            disabled={blocked}
            onClick={asking ? check.confirm : check.start}
          >
            {asking && ask.allowed ? t('fetch_and_run') : failed || job.isError ? t('try_again') : t('run')}
          </button>
        )}
      </div>
      {busy && <Bar job={current} />}
      {asking ? (
        <p className="hint foot__note">
          <span title={ask.usage_note}>{t('units_left', { left: units(ask.units_left_month), budget: units(ask.units_budget_month) })}</span>
          <button type="button" className="link" onClick={check.clear}>
            {t('cancel')}
          </button>
        </p>
      ) : (
        <>
          {/* the line keeps its height when it is empty and nothing follows it */}
          {(note || !after) && (
            <p className="hint" aria-hidden={note ? undefined : true}>
              {note ?? '\u00a0'}
            </p>
          )}
          {after}
        </>
      )}
    </div>
  )
}

function Status({ job }: { job: Job | undefined }) {
  return (
    <div className="status">
      <strong>{t('running')}</strong>
      <span>{job?.passes_total ? t('passes_done', { done: job.passes_done, total: job.passes_total }) : job?.message || t('starting')}</span>
    </div>
  )
}

function Bar({ job }: { job: Job | undefined }) {
  const total = job?.passes_total || 0
  const done = job?.passes_done || 0
  return (
    <div className="bar" role="progressbar" aria-label={t('running')} aria-valuemin={0} aria-valuemax={total} aria-valuenow={done}>
      <i style={{ width: total ? `${(100 * done) / total}%` : '4%' }} />
    </div>
  )
}

const units = (n: number) => n.toLocaleString('en-GB', { maximumFractionDigits: 1 })

/** The question before a check that downloads data: what it fetches, costs and takes. */
function Confirm({ estimate }: { estimate: Estimate }) {
  if (!estimate.allowed) {
    return (
      <div className="notice notice--problem" role="alert">
        <p className="notice__title">{t('refused', { reason: (estimate.refusal ?? '').replace(/\.$/, '') })}</p>
      </div>
    )
  }
  const seconds = Math.round(estimate.seconds_estimated)
  const time = seconds >= 90 ? t('minutes', { n: Math.round(seconds / 60) }) : t('seconds', { n: seconds })
  return (
    <div className="notice" role="alert">
      <p className="notice__title">{estimate.example ? t('example_not_cached') : t('not_example')}</p>
      <p>{t('to_fetch', { n: estimate.passes_to_fetch, units: units(estimate.units_estimated), time })}</p>
    </div>
  )
}
