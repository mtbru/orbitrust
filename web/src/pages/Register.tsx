// Page 1, the main demo screen: a batch of claims as a table and a map.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useMemo, useRef, useState, type ChangeEvent } from 'react'
import { CircleMarker, Popup } from 'react-leaflet'
import { Link, useNavigate, useSearchParams } from 'react-router'
import type { Batch, BatchRow, Claim } from '../api/client'
import { useService } from '../approach'
import { BaseMap } from '../components/BaseMap'
import { ErrorPanel } from '../components/ErrorPanel'
import { VerdictMark } from '../components/VerdictMark'
import { fmtArea, fmtDate, fmtDateTime, fmtShort } from '../format'
import { useMethod } from '../method'

const VERDICT_ORDER = ['supported', 'date_differs', 'not_detectable', 'inconclusive'] as const

export function Register() {
  const { api } = useService()
  const [params, setParams] = useSearchParams()
  const list = useQuery({ queryKey: ['batches'], queryFn: api.batches })
  const sorted = useMemo(
    () => [...(list.data?.batches ?? [])].sort((a, b) => b.created_utc.localeCompare(a.created_utc)),
    [list.data],
  )
  const batchId = params.get('batch') ?? sorted[0]?.batch_id ?? null

  return (
    <main className="page page--wide">
      <div className="page-head">
        <div>
          <h1 className="page-title">Register</h1>
          <p className="page-lede">
            Claims checked against every Sentinel-1 radar pass over their building.
          </p>
        </div>
        <Upload onAccepted={(id) => setParams({ batch: id })} />
      </div>

      {list.isError && <ErrorPanel error={list.error} what="the list of batches" onRetry={() => list.refetch()} />}

      {sorted.length > 0 && (
        <div className="batch-picker">
          <label htmlFor="batch-select">Batch</label>
          <select
            id="batch-select"
            value={batchId ?? ''}
            onChange={(event) => setParams({ batch: event.target.value })}
          >
            {sorted.map((item) => (
              <option key={item.batch_id} value={item.batch_id}>
                {item.label} ({item.rows_total} claims, {fmtShort(item.created_utc, true)} UTC)
              </option>
            ))}
          </select>
        </div>
      )}

      {list.isSuccess && sorted.length === 0 && !batchId && (
        <div className="notice">
          <p className="notice__title">No batch yet.</p>
          <p>Upload a CSV with the columns claim_id, label, lat, lon, claimed_date to check a set of claims.</p>
        </div>
      )}

      {batchId && <BatchView batchId={batchId} />}
    </main>
  )
}

function Upload({ onAccepted }: { onAccepted: (batchId: string) => void }) {
  const { api } = useService()
  const input = useRef<HTMLInputElement>(null)
  const client = useQueryClient()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>(null)

  async function send(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    setBusy(true)
    setError(null)
    try {
      const text = await file.text()
      const label = file.name.replace(/\.(csv|json)$/i, '')
      let accepted
      if (/\.json$/i.test(file.name) || text.trimStart().startsWith('[') || text.trimStart().startsWith('{')) {
        let parsed: unknown
        try {
          parsed = JSON.parse(text)
        } catch {
          throw new Error(`${file.name} is not valid JSON.`)
        }
        const body = parsed as { claims?: Claim[]; label?: string } | Claim[]
        const claims = Array.isArray(body) ? body : body.claims
        if (!Array.isArray(claims)) throw new Error('The JSON needs a list of claims, or {"claims": [...]}.')
        accepted = await api.postBatchJson(claims, (!Array.isArray(body) && body.label) || label)
      } else {
        accepted = await api.postBatchCsv(text, label)
      }
      await client.invalidateQueries({ queryKey: ['batches'] })
      await client.invalidateQueries({ queryKey: ['batch', accepted.batch_id] })
      onAccepted(accepted.batch_id)
    } catch (caught) {
      setError(caught)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="upload">
      <input ref={input} type="file" accept=".csv,.json,text/csv,application/json" hidden onChange={send} />
      <button type="button" className="button button--primary" disabled={busy} onClick={() => input.current?.click()}>
        {busy ? 'Uploading…' : 'Upload claims'}
      </button>
      <p className="upload__hint">CSV (claim_id, label, lat, lon, claimed_date) or JSON</p>
      {error != null && <ErrorPanel error={error} what="the upload" />}
    </div>
  )
}

function BatchView({ batchId }: { batchId: string }) {
  const { api, links } = useService()
  const batch = useQuery({
    queryKey: ['batch', batchId],
    queryFn: () => api.batch(batchId),
    refetchInterval: (query) => {
      const state = query.state.data?.state
      return state === 'done' || state === 'failed' ? false : 1500
    },
  })
  const [onlyReview, setOnlyReview] = useState(false)
  const [byPriority, setByPriority] = useState(true)
  const [hover, setHover] = useState<string | null>(null)

  if (batch.isPending) return <p className="quiet">Loading the batch…</p>
  if (batch.isError) return <ErrorPanel error={batch.error} what={`batch ${batchId}`} onRetry={() => batch.refetch()} />

  const data = batch.data
  const review = data.rows.filter((row) => row.needs_review).length
  const shown = onlyReview ? data.rows.filter((row) => row.needs_review) : data.rows
  // priority only orders the review; the verdict comes from the main scorer alone
  const ranked = data.rows.some((row) => row.priority != null)
  const rows = ranked && byPriority ? [...shown].sort((a, b) => (b.priority ?? -1) - (a.priority ?? -1)) : shown

  return (
    <>
      <BatchHeader batch={data} />
      <div className="register">
        <section className="register__table" aria-label="Claims">
          <div className="toolbar">
            <div className="segmented" role="group" aria-label="Filter">
              <button type="button" aria-pressed={!onlyReview} onClick={() => setOnlyReview(false)}>
                All <span className="count">{data.rows.length}</span>
              </button>
              <button type="button" aria-pressed={onlyReview} onClick={() => setOnlyReview(true)}>
                Needs review <span className="count">{review}</span>
              </button>
            </div>
            {ranked && (
              <div
                className="segmented"
                role="group"
                aria-label="Order"
                title={`Review priority from ${data.priority_scorer ?? 'the review scorer'}; it never changes a verdict`}
              >
                <button type="button" aria-pressed={byPriority} onClick={() => setByPriority(true)}>
                  Review priority
                </button>
                <button type="button" aria-pressed={!byPriority} onClick={() => setByPriority(false)}>
                  As submitted
                </button>
              </div>
            )}
            <div className="toolbar__end">
              <a className="button" href={links.exportCsv(data.batch_id)} download>
                Export CSV
              </a>
              <a className="button" href={links.exportGeojson(data.batch_id)} download>
                Export GeoJSON
              </a>
            </div>
          </div>
          <ClaimTable rows={rows} hover={hover} onHover={setHover} />
          <PictureCredit rows={rows} />
        </section>
        <section className="register__map" aria-label="Map of the claims">
          <RegisterMap batch={data} rows={rows} hover={hover} onHover={setHover} />
        </section>
      </div>
    </>
  )
}

function BatchHeader({ batch }: { batch: Batch }) {
  const { look } = useMethod()
  const total = batch.rows_total || 1
  const running = batch.state === 'queued' || batch.state === 'running'
  return (
    <div className="batch-head">
      <div className="batch-head__title">
        <h2>{batch.label}</h2>
        <p className="quiet">
          {batch.rows_total} claims, uploaded {fmtDateTime(batch.created_utc)}
        </p>
      </div>
      {running && (
        <div className="progress" role="progressbar" aria-valuemin={0} aria-valuemax={batch.rows_total} aria-valuenow={batch.rows_done}>
          <div className="progress__bar" style={{ width: `${(100 * batch.rows_done) / total}%` }} />
          <span>
            {batch.state === 'queued' ? 'Waiting to start' : 'Checking'}: {batch.rows_done} of {batch.rows_total} claims
          </span>
        </div>
      )}
      {batch.state === 'failed' && (
        <div className="notice notice--problem" role="alert">
          <p className="notice__title">This batch stopped before all claims were checked.</p>
          <p>
            {batch.rows_done} of {batch.rows_total} claims have a result. Rows without a result show “No result”.
          </p>
        </div>
      )}
      <div className="tally" aria-label="Verdicts in this batch">
        {VERDICT_ORDER.map((verdict) => {
          const n = batch.counts?.[verdict] ?? 0
          const found = look(verdict)!
          return (
            <div key={verdict} className="tally__item" style={{ flexGrow: Math.max(n, 0.35) }}>
              <div className="tally__bar" style={{ background: n ? found.ink : 'var(--rule)' }} />
              <span className="tally__n">{n}</span> <span className="tally__name">{found.name}</span>
            </div>
          )
        })}
      </div>
    </div>
  )
}

/** Rows of one building stay together, in the order their first claim appears. */
function grouped(rows: BatchRow[]): BatchRow[][] {
  const groups = new Map<string, BatchRow[]>()
  for (const row of rows) {
    const key = row.group_size > 1 ? `b:${row.building_id}` : `c:${row.claim_id}`
    const list = groups.get(key) ?? []
    list.push(row)
    groups.set(key, list)
  }
  return [...groups.values()]
}

function ClaimTable({
  rows,
  hover,
  onHover,
}: {
  rows: BatchRow[]
  hover: string | null
  onHover: (id: string | null) => void
}) {
  const { url: apiUrl } = useService()
  const navigate = useNavigate()
  if (rows.length === 0) return <p className="quiet empty-rows">No claim needs review in this batch.</p>
  return (
    <div className="table-wrap">
      <table className="claims">
        <thead>
          <tr>
            <th scope="col" className="col-pic">
              <span className="sr-only">Picture</span>
            </th>
            <th scope="col">Claim</th>
            <th scope="col" className="num">
              Area
            </th>
            <th scope="col">Claimed</th>
            <th scope="col">Verdict</th>
            <th scope="col" className="num">
              Priority
            </th>
            <th scope="col">Change appears between</th>
            <th scope="col">Reasons</th>
          </tr>
        </thead>
        {grouped(rows).map((group) => (
          <tbody key={group[0].claim_id} className={group.length > 1 ? 'claims__group' : undefined}>
            {group.length > 1 && (
              <tr className="claims__group-head">
                <td colSpan={8}>
                  {group[0].group_size} claims for one building ({group[0].building_id}), one result
                </td>
              </tr>
            )}
            {group.map((row) => (
              <tr
                key={row.claim_id}
                className={hover === row.claim_id ? 'is-hover' : undefined}
                onMouseEnter={() => onHover(row.claim_id)}
                onMouseLeave={() => onHover(null)}
                onClick={() => navigate(`/claims/${encodeURIComponent(row.claim_id)}`)}
              >
                <td className="col-pic">
                  {row.thumbnail_url ? (
                    <img src={apiUrl(row.thumbnail_url)} alt="" width={56} height={56} loading="lazy" />
                  ) : (
                    <span className="thumb-none" title="No picture for this claim" />
                  )}
                </td>
                <td>
                  <Link to={`/claims/${encodeURIComponent(row.claim_id)}`} className="claims__label" onClick={(e) => e.stopPropagation()}>
                    {row.label}
                  </Link>
                  <span className="claims__id">{row.claim_id}</span>
                </td>
                <td className="num">{fmtArea(row.area_m2)}</td>
                <td className="nowrap">{fmtDate(row.claimed_date)}</td>
                <td>
                  <VerdictMark verdict={row.verdict} reasons={row.reasons} />
                </td>
                <td className="num">
                  {row.priority != null ? row.priority.toFixed(2) : <span className="quiet">–</span>}
                </td>
                <td className="nowrap">
                  {row.bracket_from_utc ? (
                    <>
                      {fmtShort(row.bracket_from_utc, true)}
                      <br />
                      and {fmtShort(row.bracket_to_utc, true)} UTC
                    </>
                  ) : (
                    <span className="quiet">–</span>
                  )}
                </td>
                <td>{row.reasons.length ? row.reasons.join(', ') : <span className="quiet">–</span>}</td>
              </tr>
            ))}
          </tbody>
        ))}
      </table>
    </div>
  )
}

function PictureCredit({ rows }: { rows: BatchRow[] }) {
  const { method } = useMethod()
  const years = [...new Set(rows.filter((row) => row.thumbnail_url).map((row) => row.claimed_date.slice(0, 4)))]
  if (years.length === 0) return null
  const credit = method.credits[0] ?? 'Contains modified Copernicus Sentinel data {year}'
  return <p className="credit">Pictures: {credit.replace('{year}', years.join(', '))}</p>
}

function RegisterMap({
  batch,
  rows,
  hover,
  onHover,
}: {
  batch: Batch
  rows: BatchRow[]
  hover: string | null
  onHover: (id: string | null) => void
}) {
  const { look } = useMethod()
  const bounds = useMemo(() => {
    const [w, s, e, n] = batch.bbox ?? [22, 44, 40, 52.5]
    const padLon = Math.max(0, 0.02 - (e - w) / 2)
    const padLat = Math.max(0, 0.02 - (n - s) / 2)
    return [
      [s - padLat, w - padLon],
      [n + padLat, e + padLon],
    ] as [[number, number], [number, number]]
  }, [batch.bbox])

  // Draw the hovered marker last so it sits on top.
  const ordered = [...rows].sort((a, b) => Number(a.claim_id === hover) - Number(b.claim_id === hover))
  return (
    <BaseMap key={batch.batch_id} bounds={bounds} className="map map--register">
      {ordered.map((row) => {
        const found = look(row.verdict)
        const colour = found?.ink ?? '#66707c'
        const active = hover === row.claim_id
        return (
          <CircleMarker
            key={row.claim_id}
            center={[row.lat, row.lon]}
            radius={active ? 11 : 8}
            pathOptions={{ color: '#fff', weight: 2, fillColor: colour, fillOpacity: 0.95 }}
            eventHandlers={{ mouseover: () => onHover(row.claim_id), mouseout: () => onHover(null) }}
          >
            <Popup>
              <strong>{row.label}</strong>
              <br />
              {found?.name ?? 'No result'}, claimed {fmtDate(row.claimed_date)}
              <br />
              <Link to={`/claims/${encodeURIComponent(row.claim_id)}`}>Open the claim</Link>
            </Popup>
          </CircleMarker>
        )
      })}
    </BaseMap>
  )
}
