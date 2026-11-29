// Page 3: the page a certificate's QR code opens, usually on a phone.
import { useMutation, useQuery } from '@tanstack/react-query'
import { useEffect, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'
import type { VerifyReport } from '../api/client'
import { useService } from '../approach'
import { DownloadPdf } from '../components/CertificatePdf'
import { ErrorPanel } from '../components/ErrorPanel'
import { VerdictMark } from '../components/VerdictMark'
import { fmtDate, fmtDateTime, humanize } from '../format'
import { useMethod } from '../method'

export function CheckPage() {
  const [params, setParams] = useSearchParams()
  const recordId = params.get('record')?.trim() ?? ''
  return (
    <main className="page page--narrow">
      <h1 className="page-title">Record check</h1>
      {recordId ? <RecordCheck key={recordId} recordId={recordId} /> : <AskRecord onSubmit={(id) => setParams({ record: id })} />}
    </main>
  )
}

function AskRecord({ onSubmit }: { onSubmit: (id: string) => void }) {
  const [value, setValue] = useState('')
  function submit(event: FormEvent) {
    event.preventDefault()
    if (value.trim()) onSubmit(value.trim())
  }
  return (
    <form className="ask-record" onSubmit={submit}>
      <p className="page-lede">
        Scan the QR code on a certificate, or type the record number printed under it.
      </p>
      <label htmlFor="record-id">Record number</label>
      <div className="ask-record__row">
        <input id="record-id" type="text" value={value} onChange={(e) => setValue(e.target.value)} placeholder="r-example-0001" autoComplete="off" />
        <button type="submit" className="button button--primary">
          Check
        </button>
      </div>
    </form>
  )
}

function RecordCheck({ recordId }: { recordId: string }) {
  const { api, links } = useService()
  const record = useQuery({ queryKey: ['record', recordId], queryFn: () => api.record(recordId) })
  const claimId = record.data?.claim_id
  const result = useQuery({
    queryKey: ['result', claimId],
    queryFn: () => api.result(claimId!),
    enabled: !!claimId,
    retry: false,
  })
  const verify = useMutation({ mutationFn: (rerun: boolean) => api.verify(recordId, rerun) })
  const { mutate } = verify

  // The plain check runs as soon as the record is known.
  useEffect(() => {
    if (record.isSuccess) mutate(false)
  }, [record.isSuccess, mutate])

  if (record.isPending) return <p className="quiet">Looking up record {recordId}…</p>
  if (record.isError) return <ErrorPanel error={record.error} what={`record ${recordId}`} onRetry={() => record.refetch()} />

  const data = record.data
  return (
    <>
      <section className="record-card" aria-label="The record">
        <p className="record-card__id">Record {data.record_id}</p>
        <h2 className="record-card__label">{data.label}</h2>
        <div className="record-card__verdict">
          <VerdictMark verdict={data.verdict} />
          {result.isSuccess && <p className="record-card__text">{result.data.verdict_text}</p>}
        </div>
        <dl className="facts facts--stack">
          <div>
            <dt>Issued</dt>
            <dd>{fmtDateTime(data.issued_utc)}</dd>
          </div>
          {result.isSuccess && (
            <div>
              <dt>Claimed date</dt>
              <dd>{fmtDate(result.data.claimed.claimed_date)}</dd>
            </div>
          )}
          <div>
            <dt>Signature</dt>
            <dd>{data.signed ? 'signed' : 'not signed'}{data.timestamped ? ', timestamped' : ''}</dd>
          </div>
        </dl>
        <div className="check-pdf">
          <DownloadPdf claimId={data.claim_id} primary />
          <a className="button" href={links.certificatePdf(data.claim_id)} target="_blank" rel="noreferrer">
            Open the certificate (PDF)
          </a>
        </div>
      </section>

      <section className="checks-block" aria-labelledby="checks-title" aria-live="polite">
        <h2 id="checks-title" className="block__title">
          Checks
        </h2>
        {verify.isPending && <p className="quiet">{verify.variables ? 'Re-running from Copernicus data, this can take a while…' : 'Checking…'}</p>}
        {verify.isError && <ErrorPanel error={verify.error} what="the check" onRetry={() => mutate(false)} />}
        {verify.isSuccess && <Report report={verify.data} />}
        {!verify.isPending && (
          <button type="button" className="button" onClick={() => mutate(true)}>
            Re-run from Copernicus data
          </button>
        )}
      </section>

      <section className="record-more" aria-label="More">
        <Link className="button" to={`/claims/${encodeURIComponent(data.claim_id)}`}>
          Open the full result
        </Link>
        <ul className="files">
          {data.files.map((name) => (
            <li key={name}>
              <a href={links.recordFile(data.record_id, name)} download>
                {name}
              </a>
            </li>
          ))}
        </ul>
        <KeyLine />
        <Limits />
      </section>
    </>
  )
}

const MARK = {
  ok: { sign: '✓', word: 'passed', cls: 'check-line--ok' },
  bad: { sign: '✕', word: 'failed', cls: 'check-line--bad' },
  none: { sign: '–', word: 'not run', cls: 'check-line--none' },
}

function Report({ report }: { report: VerifyReport }) {
  return (
    <>
      <p className={`check-banner ${report.ok ? 'check-banner--ok' : 'check-banner--bad'}`} role="status">
        {report.ok ? 'Record unchanged' : 'Record does not check out'}
      </p>
      <ul className="check-lines">
        {report.checks.map((check) => {
          const mark = check.ok === true ? MARK.ok : check.ok === false ? MARK.bad : MARK.none
          return (
            <li key={check.name} className={`check-line ${mark.cls}`}>
              <span className="check-line__sign" aria-hidden>
                {mark.sign}
              </span>
              <div>
                <p className="check-line__name">
                  {humanize(check.name)} <span className="sr-only">{mark.word}</span>
                </p>
                <p className="check-line__detail">{check.detail}</p>
              </div>
            </li>
          )
        })}
      </ul>
      <p className="quiet small">Checked {fmtDateTime(report.checked_utc)}</p>
    </>
  )
}

function KeyLine() {
  const { api } = useService()
  const key = useQuery({ queryKey: ['key'], queryFn: api.key, staleTime: Infinity })
  if (!key.isSuccess) return null
  return (
    <p className="quiet small key-line">
      Signed with the {key.data.algorithm} key “{key.data.key_id}”: <code>{key.data.public_key}</code>
    </p>
  )
}

function Limits() {
  const { method } = useMethod()
  return (
    <details className="limits-short">
      <summary>What a record does not show</summary>
      <ul>
        {method.limits.map((limit) => (
          <li key={limit}>{limit}</li>
        ))}
      </ul>
    </details>
  )
}
