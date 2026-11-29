// The record of one claim as a sheet beside the map, the chart docked under the map: one screen, only the
// sheet's rows scroll inside. The page owns the pass picked in the chart; the map does not follow it.
import { useQuery } from '@tanstack/react-query'
import { useEffect, useState, type CSSProperties, type ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import type { Result } from '../api/client'
import { useService } from '../approach'
import { CertificateFoot } from '../components/CertificatePdf'
import { ErrorPanel } from '../components/ErrorPanel'
import { EvidenceChart } from '../components/EvidenceChart'
import { ResultMap } from '../components/resultmap/ResultMap'
import { DAMAGE_TEXT, damageRow } from '../damage'
import { fmtDate, fmtPass } from '../format'
import { verdictHead } from '../head'
import { SIGNS, useMethod } from '../method'

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`

/** The passes the check could use, counted as the certificate counts them (per orbit, from `tracks`), so the page
 *  and the certificate say the same. */
function usedPasses(result: Result): number {
  const tracks = result.tracks ?? []
  return tracks.length > 0 ? tracks.reduce((n, t) => n + t.passes, 0) : result.passes.filter((p) => p.valid !== false).length
}

export function ClaimView() {
  const { api } = useService()
  const { claimId = '' } = useParams()
  const result = useQuery({ queryKey: ['result', claimId], queryFn: () => api.result(claimId) })

  if (result.isSuccess) return <RecordSheet result={result.data} />
  return (
    <main className="page--fit claim-page record-page" data-phase={result.isPending ? 'loading' : 'error'}>
      <section className="sheet">
        <div className="record-head">
          <div className="record-head__in">
            <BackLink />
            {result.isPending && (
              <p className="quiet" role="status">
                Loading the record…
              </p>
            )}
          </div>
        </div>
        <div className="rows">
          {result.isError && (
            <div className="record-error">
              <ErrorPanel error={result.error} what={`the result for claim ${claimId}`} onRetry={() => result.refetch()} />
            </div>
          )}
        </div>
        <div className="record-foot" />
      </section>
      <div className="record-side">
        <div className="record-map" />
        <section className="record-dock" />
      </div>
    </main>
  )
}

function BackLink() {
  return (
    <Link to="/" className="record-back">
      ← Check another building
    </Link>
  )
}

function RecordSheet({ result }: { result: Result }) {
  const { method } = useMethod()
  const [selectedPass, setSelectedPass] = useState<string | null>(null)
  const sign = SIGNS[result.verdict]
  const head = verdictHead(method, result.verdict, result.reasons)

  // Escape clears the picked pass (the certificate's dialog takes Escape for itself while it is open).
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.key !== 'Escape' || document.querySelector('dialog[open]')) return
      setSelectedPass(null)
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [])

  const notices = [...(result.warnings ?? []), ...(result.notes ?? [])]
  // The damage number heads the sheet; older results without it show no row.
  const damage = damageRow(result.damage)

  return (
    <main className="page--fit claim-page record-page" data-phase="ready" style={{ '--tone': sign.tone } as CSSProperties}>
      <section className="sheet" aria-label="Record">
        <div className="record-head">
          <div className="record-head__in">
            <BackLink />
            <h1 className="record-finding">
              <i className={`record-sign record-sign--${sign.sign}`} aria-hidden />
              {head.headline}
            </h1>
            <p className="record-line">{head.line}</p>
          </div>
        </div>

        <div className="rows">
          {damage && (
            <Row label={DAMAGE_TEXT.label} number>
              {damage.percent == null ? (
                <p className="row__main row__plain">{DAMAGE_TEXT.notComputed}</p>
              ) : (
                <p className="row__main row__damage">{damage.percent}</p>
              )}
            </Row>
          )}
          <Row label="Building">
            <p className="row__main row__main--clamp" title={result.label}>
              {result.label}
            </p>
          </Row>
          <Row label="Date">
            <p className="row__main">{fmtDate(result.claimed.claimed_date)}</p>
          </Row>
          <Row label="Window">
            <WindowValue result={result} />
          </Row>
          {notices.map((text) => (
            <p key={text} className="notice">
              {text}
            </p>
          ))}
        </div>

        <div className="record-foot">
          <CertificateFoot result={result} />
        </div>
      </section>

      <div className="record-side">
        {/* The map slot: the result map fills it; a pass picked in the chart stays in the chart. */}
        <div className="record-map">
          <ResultMap result={result} />
        </div>
        <section className="record-dock" aria-label="Chart">
          <EvidenceChart result={result} selectedPass={selectedPass} onSelectPass={setSelectedPass} />
        </section>
      </div>
    </main>
  )
}

/** A row of the sheet; `number` rows (the damage number) let a long label break into two lines. */
function Row({ label, number = false, children }: { label: string; number?: boolean; children: ReactNode }) {
  return (
    <div className={number ? 'row row--number' : 'row'}>
      <p className="row__label">{label}</p>
      <div className="row__value">{children}</div>
    </div>
  )
}

function WindowValue({ result }: { result: Result }) {
  const all = result.brackets?.all_track
  if (!all)
    return (
      <p className="row--plain">
        {result.verdict === 'not_detectable'
          ? `No window. None of the ${plural(usedPasses(result), 'pass', 'passes')} shows a lasting change at this sensitivity.`
          : 'No window. The passes are shown as they were read; none of them counts as a lasting change.'}
      </p>
    )
  const orbitAt = (iso: string) => result.passes.find((p) => Date.parse(p.time_utc) === Date.parse(iso))?.rel_orbit
  const fromOrbit = orbitAt(all.from_utc)
  const toOrbit = orbitAt(all.to_utc)
  return (
    <div className="passes">
      <i className="ring" aria-hidden />
      <p>
        <b>{fmtPass(all.from_utc)}</b>
        <span>last pass without change{fromOrbit != null ? ` · orbit ${fromOrbit}` : ''}</span>
      </p>
      <i className="disc" aria-hidden />
      <p>
        <b>{fmtPass(all.to_utc)}</b>
        <span>first pass with lasting change{toOrbit != null ? ` · orbit ${toOrbit}` : ''}</span>
      </p>
    </div>
  )
}
