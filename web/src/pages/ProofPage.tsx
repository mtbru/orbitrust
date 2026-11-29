// Page 5: the back-test for the pitch: dated cases, and learned against classical.
import { useQuery } from '@tanstack/react-query'
import type { BacktestReport } from '../api/client'
import { useService } from '../approach'
import { ErrorPanel } from '../components/ErrorPanel'
import { VerdictMark } from '../components/VerdictMark'
import { fmtDate, fmtDateTime, fmtShare } from '../format'
import { useMethod } from '../method'

export function ProofPage() {
  const { api } = useService()
  const report = useQuery({ queryKey: ['backtest'], queryFn: api.backtest })
  return (
    <main className="page">
      <h1 className="page-title">Proof on known cases</h1>
      <p className="page-lede">
        Buildings whose date of destruction is documented in two independent sources, run through the same method a claim
        gets. A case passes when the bracket contains the documented date.
      </p>
      {report.isPending && <p className="quiet">Loading the back-test…</p>}
      {report.isError && <ErrorPanel error={report.error} what="the back-test" onRetry={() => report.refetch()} />}
      {report.isSuccess && <Report report={report.data} />}
    </main>
  )
}

function Report({ report }: { report: BacktestReport }) {
  const { look } = useMethod()
  // The summary is a loose dict in the contract; read its known keys defensively.
  const num = (key: string) => {
    const value = report.summary[key]
    return typeof value === 'number' ? value : null
  }
  const s = { cases: num('cases') ?? report.cases.length, run: num('run') ?? 0, contains_date: num('contains_date'), median_hours: num('median_hours') }
  const widest = Math.max(1, ...report.cases.map((c) => Math.max(c.all_track_hours ?? 0, c.same_track_hours ?? 0)))
  return (
    <>
      <div className="proof-summary">
        <p>
          <span className="proof-summary__n">
            {s.run} of {s.cases}
          </span>
          cases run
        </p>
        <p>
          <span className="proof-summary__n">{s.contains_date ?? '–'}</span>
          brackets contain the documented date
        </p>
        <p>
          <span className="proof-summary__n">{s.median_hours != null ? `${Math.round(s.median_hours)} h` : '–'}</span>
          median bracket, all tracks
        </p>
      </div>
      <p className="quiet small">
        Scorer {report.scorer}, generated {fmtDateTime(report.generated_utc)}.
      </p>

      <section className="block" aria-labelledby="cases-title">
        <h2 id="cases-title" className="block__title">
          Cases
        </h2>
        <div className="table-wrap">
          <table className="cases">
            <thead>
              <tr>
                <th scope="col">Building</th>
                <th scope="col">Documented date</th>
                <th scope="col">Verdict</th>
                <th scope="col">Bracket width (dark: all tracks, light: same track)</th>
                <th scope="col">Contains the date</th>
              </tr>
            </thead>
            <tbody>
              {report.cases.map((c) => {
                const tone = look(c.verdict)
                return (
                  <tr key={c.key}>
                    <td>{c.name}</td>
                    <td className="nowrap">{fmtDate(c.event_date)}</td>
                    <td>{c.verdict ? <VerdictMark verdict={c.verdict} /> : <span className="quiet">{c.status}</span>}</td>
                    <td className="cases__bars">
                      {c.all_track_hours == null && c.same_track_hours == null ? (
                        <span className="quiet">–</span>
                      ) : (
                        <>
                          <Bar hours={c.same_track_hours} widest={widest} colour={tone?.wash ?? '#e7eaed'} />
                          <Bar hours={c.all_track_hours} widest={widest} colour={tone?.ink ?? '#66707c'} />
                        </>
                      )}
                    </td>
                    <td>{c.contains_date == null ? <span className="quiet">–</span> : c.contains_date ? 'yes' : 'no'}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="block" aria-labelledby="compare-title">
        <h2 id="compare-title" className="block__title">
          Learned against classical
        </h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th scope="col">Scorer</th>
                <th scope="col">Area split</th>
                <th scope="col" className="num">
                  Damaged / undamaged
                </th>
                <th scope="col" className="num">
                  Precision
                </th>
                <th scope="col" className="num">
                  Recall
                </th>
                <th scope="col" className="num">
                  False alarms
                </th>
                <th scope="col" className="num">
                  Median bracket
                </th>
              </tr>
            </thead>
            <tbody>
              {report.comparison.map((row) => (
                <tr key={row.scorer}>
                  <td>{row.scorer}</td>
                  <td>{row.split}</td>
                  <td className="num">
                    {row.n_damaged} / {row.n_undamaged}
                  </td>
                  <td className="num">{fmtShare(row.precision)}</td>
                  <td className="num">{fmtShare(row.recall)}</td>
                  <td className="num">{fmtShare(row.false_alarm_rate)}</td>
                  <td className="num">{row.median_bracket_hours != null ? `${Math.round(row.median_bracket_hours)} h` : '–'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </>
  )
}

function Bar({ hours, widest, colour }: { hours: number | null | undefined; widest: number; colour: string }) {
  if (hours == null) return null
  return (
    <div className="hbar">
      <div className="hbar__fill" style={{ width: `calc((100% - 3.5rem) * ${hours / widest})`, background: colour }} />
      <span>{Math.round(hours)} h</span>
    </div>
  )
}
