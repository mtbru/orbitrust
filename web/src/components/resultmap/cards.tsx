// The map's cards: the view card top right and the change layer's legend bottom left. White cards
// inside the slot, 14 px from its edges.
import type { CSSProperties, ReactNode } from 'react'

/** What the map shows: the street map (with a change layer over it, if any), the change picture, or a Sentinel-2 picture. */
export type View = 'map' | 'change' | 'before' | 'after'

export type ViewRow = {
  view: View
  name: string
  sub: string
  /** The small picture's background. */
  thumb: CSSProperties
  disabled: boolean
}

/** One row per view, exactly one pressed. A pointer click leaves no focus on the row (a later key would ring it beside the pressed one). */
export function ViewCard({ rows, value, onChange }: { rows: ViewRow[]; value: View; onChange: (v: View) => void }) {
  return (
    <div className="rmap-card rmap-views" role="group" aria-label="The map shows">
      <p className="rmap-views__head">The map shows</p>
      {rows.map((row) => (
        <button
          key={row.view}
          type="button"
          className="rmap-view"
          aria-pressed={value === row.view}
          disabled={row.disabled}
          onClick={(e) => {
            onChange(row.view)
            if (e.detail > 0) e.currentTarget.blur()
          }}
        >
          <span className="rmap-view__pic" style={row.thumb} />
          <span>
            <span className="rmap-view__name">{row.name}</span>
            <small>{row.sub}</small>
          </span>
        </button>
      ))}
    </div>
  )
}

/** The change layer's legend, bottom left, while the first row is chosen; `bar`: a bare colour bar, drawn on the map without a card. */
export function Legend(props: { title: string; children?: ReactNode; muted?: ReactNode; compact: boolean; bar?: boolean }) {
  const { title, children, muted, compact, bar } = props
  return (
    <div className={bar ? 'rmap-legend rmap-legend--bar' : 'rmap-card rmap-legend'} aria-label="Legend">
      {title && <b className="rmap-legend__head">{title}</b>}
      {children}
      {!compact && muted && <p className="rmap-muted">{muted}</p>}
    </div>
  )
}

export const Explain = ({ compact, children }: { compact: boolean; children: ReactNode }) => (compact ? null : <p>{children}</p>)

export function Scale({ steps }: { steps: { colour: string; label: string }[] }) {
  return (
    <div className="rmap-scale">
      {steps.map((s) => (
        <div key={s.label}>
          <i style={{ background: s.colour }} />
          {s.label}
        </div>
      ))}
    </div>
  )
}

/** The change picture's legend: the colour bar alone, "little" under its left end, "much" under its right. */
export function HeatBar({ background }: { background: string }) {
  return (
    <div className="rmap-heat">
      <i style={{ background }} />
      <span>little</span>
      <span>much</span>
    </div>
  )
}
