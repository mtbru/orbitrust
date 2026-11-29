// Typed calls to the OrbiTrust service. The types come from its OpenAPI
// description (`npm run gen:api`), so a changed contract fails the type check.
import type { components } from './schema'

type S = components['schemas']
export type MethodInfo = S['MethodInfo']
export type VerdictText = S['VerdictText']
export type Verdict = S['Result']['verdict']
export type Result = S['Result']
export type Pass = S['Pass']
export type ImageRef = S['ImageRef']
export type Batch = S['Batch']
export type BatchRow = S['BatchRow']
export type BatchList = S['BatchList']
export type BatchAccepted = S['BatchAccepted']
export type Claim = S['Claim']
export type Job = S['Job']
export type Context = S['Context']
export type RecordInfo = S['Record']
export type VerifyReport = S['VerifyReport']
export type PublicKey = S['PublicKey']
export type Footprint = S['Footprint']
export type BuildingList = S['BuildingList']
export type GeocodeResult = S['GeocodeResult']
export type BacktestReport = S['BacktestReport']
export type Status = S['Status']
export type ScorerList = S['ScorerList']
export type ScorerInfo = S['ScorerInfo']
export type Estimate = S['Estimate']
export type ExampleList = S['ExampleList']

export class ApiError extends Error {
  /** HTTP status, or 0 when the service did not answer at all. */
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

function detailOf(body: unknown): string | null {
  if (body && typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          const loc = Array.isArray(item?.loc) ? item.loc.slice(1).join('.') : ''
          return loc ? `${loc}: ${item.msg}` : String(item?.msg ?? '')
        })
        .join('; ')
    }
  }
  return null
}

/** The reply, or an ApiError with the service's own detail when it is not ok. */
async function fetchOk(url: string, init?: RequestInit): Promise<Response> {
  let reply: Response
  try {
    reply = await fetch(url, init)
  } catch {
    throw new ApiError(0, 'The OrbiTrust service does not answer.')
  }
  if (!reply.ok) {
    let body: unknown = null
    try {
      body = await reply.json()
    } catch {
      /* not JSON */
    }
    // The dev proxy answers 500/502/504 without a JSON body when the service is down.
    if ([500, 502, 503, 504].includes(reply.status) && body === null) {
      throw new ApiError(0, 'The OrbiTrust service does not answer.')
    }
    throw new ApiError(reply.status, detailOf(body) ?? `${reply.status} ${reply.statusText}`)
  }
  return reply
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  return (await (await fetchOk(url, init)).json()) as T
}

const json = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

const q = encodeURIComponent

/**
 * The calls of one OrbiTrust service. `base` is the path prefix its answers sit
 * under (`/via/<approach>` through the dev proxy, '' for plain /api). `scorer`
 * names the detection method every claim and batch sent through it asks for
 * (null: the service's default).
 */
export function createService(base: string, scorer: string | null = null) {
  /** A URL the service handed out (pictures, QR, files), routed to this service. */
  const url = (path: string) => (/^https?:/.test(path) ? path : `${base}${path}`)
  const request = <T>(path: string, init?: RequestInit) => fetchJson<T>(url(path), init)
  const withScorer = (claim: Claim): Claim => (scorer ? { ...claim, scorer } : claim)

  const api = {
    status: () => request<Status>('/api/status'),
    method: () => request<MethodInfo>('/api/method'),
    scorers: () => request<ScorerList>('/api/scorers'),
    batches: () => request<BatchList>('/api/batches'),
    batch: (id: string) => request<Batch>(`/api/batches/${q(id)}`),
    postBatchJson: (claims: Claim[], label: string) =>
      request<BatchAccepted>('/api/batches', json({ claims: claims.map(withScorer), label })),
    postBatchCsv: (csv: string, label: string) =>
      request<BatchAccepted>(`/api/batches?label=${q(label)}${scorer ? `&scorer=${q(scorer)}` : ''}`, {
        method: 'POST',
        headers: { 'Content-Type': 'text/csv' },
        body: csv,
      }),
    result: (claimId: string) => request<Result>(`/api/results/${q(claimId)}`),
    context: (claimId: string) => request<Context>(`/api/results/${q(claimId)}/context`),
    record: (recordId: string) => request<RecordInfo>(`/api/records/${q(recordId)}`),
    verify: (recordId: string, rerun = false) =>
      request<VerifyReport>('/api/verify', json({ record_id: recordId, rerun })),
    key: () => request<PublicKey>('/api/key'),
    postClaim: (claim: Claim) => request<Job>('/api/claims', json(withScorer(claim))),
    job: (jobId: string) => request<Job>(`/api/jobs/${q(jobId)}`),
    geocode: (text: string) => request<GeocodeResult>(`/api/geocode?q=${q(text)}`),
    /** The outline at a point; `osmId` ("way/53315512", from a search hit) names it when the area is not cached. */
    footprint: (lat: number, lon: number, osmId?: string | null) =>
      request<Footprint>(`/api/footprints?lat=${lat}&lon=${lon}${osmId ? `&osm_id=${q(osmId)}` : ''}`),
    buildings: (bbox: [number, number, number, number]) =>
      request<BuildingList>(`/api/buildings?bbox=${bbox.map((v) => v.toFixed(5)).join(',')}`),
    /** What a check of this place costs, and whether it needs a confirmation (not cached). */
    estimate: (lat: number, lon: number, date: string, osmId?: string | null) =>
      request<Estimate>(`/api/estimate?lat=${lat}&lon=${lon}&date=${q(date)}${osmId ? `&osm_id=${q(osmId)}` : ''}`),
    examples: () => request<ExampleList>('/api/examples'),
    /** Places while typing (at least 3 characters); the full search stays geocode. */
    suggest: (text: string, init?: RequestInit) => request<GeocodeResult>(`/api/suggest?q=${q(text)}&lang=en`, init),
    backtest: () => request<BacktestReport>('/api/backtest'),
  }

  const links = {
    certificate: (claimId: string) => url(`/api/results/${q(claimId)}/certificate?lang=en`),
    /** The PDF itself: inline to open in a tab, or as a named download. */
    certificatePdf: (claimId: string, download = false) =>
      url(`/api/results/${q(claimId)}/certificate.pdf?lang=en${download ? '&download=1' : ''}`),
    /** A picture of the certificate's first page (about 1240 px wide). */
    certificatePng: (claimId: string) => url(`/api/results/${q(claimId)}/certificate.png?lang=en`),
    qr: (claimId: string) => url(`/api/results/${q(claimId)}/qr.png`),
    exportCsv: (batchId: string) => url(`/api/batches/${q(batchId)}/export.csv`),
    exportGeojson: (batchId: string) => url(`/api/batches/${q(batchId)}/export.geojson`),
    recordFile: (recordId: string, name: string) => url(`/api/records/${q(recordId)}/files/${q(name)}`),
  }

  return { base, scorer, api, links, url }
}

export type Service = ReturnType<typeof createService>

// --- The map after a check (web/src/components/resultmap) ---------------------------------
// Shapes of the designer's contract (design spec "map-damage", backend section); not yet in
// the OpenAPI description. Both answers are drawing aids, not part of the signed record.

export type LatLon = { lat: number; lon: number }

/** GET /api/results/{claim_id}/cells: the engine's departure per 30 m cell, per test-period pass. */
export type CellGrid = {
  claim_id: string
  measure: string
  unit: string
  /** A cell counts as changed from this value on (the engine's CHANGED_CELL_Z). */
  threshold: number
  cell_m: number
  window: { rows: number; cols: number; epsg: number; corners: { NW: LatLon; NE: LatLon; SE: LatLon; SW: LatLon } }
  /** 1 = the cell counts for the building (outline + buffer); row 0 = north. */
  mask: number[][]
  passes: { time_utc: string; rel_orbit: number | null; state: string | null; values: (number | null)[][] }[]
}

/** The map's extra calls; 404 means "none for this result" and comes back as null. */
export function mapCalls(service: Service) {
  const orNull = async <T,>(path: string): Promise<T | null> => {
    try {
      return await fetchJson<T>(service.url(path))
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null
      throw error
    }
  }
  return {
    cells: (claimId: string) => orNull<CellGrid>(`/api/results/${q(claimId)}/cells`),
  }
}
