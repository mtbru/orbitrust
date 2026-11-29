// The core evidence: the building's change score per radar pass against the band of its comparison places,
// the window between the two passes that bound the change, the stated date, and under the curve one line per
// orbit with what each pass showed. Hand-written SVG in px of its box; every pass is a control that picks it.
import { useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import type { Pass, Result } from '../api/client'
import { fmtClock, fmtDate, fmtDay, fmtPass, humanize } from '../format'
import { windowDays } from './chartText'

// ---------- measures (px of the SVG box, the same at every size) ----------
const LEFT = 46 // plot's left edge; the score numbers sit left of it
const RIGHT = 16 // plot's right inset
const TOP = 30 // top of the plot area: the window's band starts here, its bar sits above it
const AXIS_FROM_BOTTOM = 44 // time axis at H - this; the key's row lies under it
const ZERO_ABOVE_AXIS = 10 // score 0 this far above the axis
const SCALE_BELOW_TOP = 12 // the score scale's top this far below TOP
const SCORE_NUMBERS_X = 38 // right edge of the score numbers
const SCORE_STEPS = 4 // grid lines above 0
const PAD_DAYS = 3 // time before the first and after the last thing drawn
const DRAWN_DAYS = 45 // passes from this many days before the stated date on are drawn
const MARK_R = 4.5 // a pass's mark
const MARK_R_DENSE = 3.5 // ... when more than DENSE_FROM passes are drawn
const DENSE_FROM = 24
const HIT_PAD = 10 // a pass's click area around its mark
const PICK_R = 8 // the ring around a picked pass
const WINDOW_BAR = 4 // the accent bar on the window's top edge
const STATED_TOP = 22 // the stated date's line starts here; its triangle (10 x 7) has its top at STATED_TOP - 4
const TICK_EDGE = 14 // no axis tick this close to the plot's edges
const WINDOW_LABEL_CLEAR = 62 // an axis date this close to the window's dates keeps its tick, loses its name
const WINDOW_LABEL_INSET = 36 // the window's dates keep their centre this far inside the plot
const KEY_BELOW_AXIS = 36 // the key's baseline
const KEY_GAP = 20 // between key entries
const LABEL_CHAR = 6.3 // rough width of one character of a bold label
const TEXT_CHAR = 5.1 // ... of a plain one
const KEY_CHAR = 5.6 // ... of a key word (as the design measured it)
const LABEL_CLEAR = 3 // labels keep this far from marks, lines and other labels
const STATED_ROOM = 80 // below this many px left of the stated date, its label goes to the right
const SCORE_LABEL_GAP = 16 // below this many px between grid lines, only every other one carries its number
const TIP_WIDTH = 270 // the pass tip, to flip it left near the right edge
const BAND_WORDS = '99 % confidence band'

const DAY = 86_400_000

type Look = 'disc' | 'ring' | 'unclear' | 'tick'

/** What a pass showed: lasting change, without change, unclear, or not usable. */
function lookOf(pass: Pass): Look {
  if (pass.state === 'thin' || pass.state === 'invalid') return 'tick'
  if (pass.lasting) return 'disc'
  if (pass.state === 'clean') return 'ring'
  return 'unclear'
}

function passWords(pass: Pass): string {
  const look = lookOf(pass)
  if (look === 'disc') return 'pass with lasting change'
  if (look === 'ring') return 'pass without change'
  if (look === 'unclear') return 'pass unclear'
  return 'pass not usable'
}

const hasScore = (pass: Pass) => pass.score != null && lookOf(pass) !== 'tick'

/** 0 to a round top in SCORE_STEPS steps that covers `max`. */
function scoreTop(max: number): number {
  if (!(max > 0)) return 1
  const raw = max / SCORE_STEPS
  const power = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 4, 5, 10].map((m) => m * power).find((s) => s >= raw - 1e-9) ?? 10 * power
  return step * SCORE_STEPS
}

/** A label's box: left, top, right, bottom. */
type Box = [number, number, number, number]

const overlaps = (a: Box, b: Box) => a[0] < b[2] && b[0] < a[2] && a[1] < b[3] && b[1] < a[3]

/** Does the polyline through `points` run through the box? Sampled every 2 px along each segment. */
function crosses(box: Box, points: [number, number][]): boolean {
  for (let i = 1; i < points.length; i++) {
    const [x0, y0] = points[i - 1]
    const [x1, y1] = points[i]
    if (Math.max(x0, x1) < box[0] || Math.min(x0, x1) > box[2]) continue
    const n = Math.max(1, Math.ceil(Math.hypot(x1 - x0, y1 - y0) / 2))
    for (let k = 0; k <= n; k++) {
      const px = x0 + ((x1 - x0) * k) / n
      const py = y0 + ((y1 - y0) * k) / n
      if (px >= box[0] && px <= box[2] && py >= box[1] && py <= box[3]) return true
    }
  }
  return false
}

/** The box of an 11.5 px label at (x, baseline y), anchored start or end, grown by LABEL_CLEAR. */
function textBox(x: number, y: number, chars: number, charWidth: number, anchor: 'start' | 'end'): Box {
  const width = chars * charWidth
  const left = anchor === 'start' ? x : x - width
  return [left - LABEL_CLEAR, y - 9 - LABEL_CLEAR, left + width + LABEL_CLEAR, y + 3 + LABEL_CLEAR]
}

function useBoxSize() {
  const ref = useRef<HTMLDivElement>(null)
  const [size, setSize] = useState({ w: 0, h: 0 })
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    const measure = () => setSize({ w: Math.round(el.clientWidth), h: Math.round(el.clientHeight) })
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return { ref, ...size }
}

export function EvidenceChart({
  result,
  selectedPass,
  onSelectPass,
}: {
  result: Result
  /** The picked pass's time_utc, or null. */
  selectedPass: string | null
  onSelectPass: (timeUtc: string | null) => void
}) {
  const box = useBoxSize()
  const [hover, setHover] = useState<string | null>(null)
  const places = result.patches?.count ?? 300

  const stated = Date.parse(`${result.claimed.claimed_date}T00:00:00Z`)
  const cut = stated - DRAWN_DAYS * DAY
  const passes = [...result.passes].sort((a, b) => Date.parse(a.time_utc) - Date.parse(b.time_utc))
  const drawn = passes.filter((p) => Date.parse(p.time_utc) >= cut)
  const picked = drawn.find((p) => p.time_utc === selectedPass) ?? null

  if (result.passes.length === 0) return <p className="quiet">No radar pass was read for this claim.</p>

  const toggle = (time: string) => onSelectPass(selectedPass === time ? null : time)
  const tipPass = drawn.find((p) => p.time_utc === hover && hasScore(p)) ?? null

  let svg: ReactNode = null
  let tip: ReactNode = null
  let pickedLine: ReactNode = null
  const { w: W, h: H } = box
  if (W > 0 && H > 0) {
    const axisY = H - AXIS_FROM_BOTTOM
    const claimedFrom = Date.parse(result.claimed.from_utc)
    const claimedTo = Date.parse(result.claimed.to_utc)
    const times = drawn.map((p) => Date.parse(p.time_utc))
    const t0 = Math.min(...times, claimedFrom) - PAD_DAYS * DAY
    const t1 = Math.max(...times, claimedTo) + PAD_DAYS * DAY
    const x = (t: number) => LEFT + ((t - t0) / (t1 - t0)) * (W - LEFT - RIGHT)
    const xOf = (iso: string) => x(Date.parse(iso))
    const top = scoreTop(Math.max(0, ...drawn.flatMap((p) => [p.score ?? 0, p.neighbours?.p99 ?? 0])))
    const zeroY = axisY - ZERO_ABOVE_AXIS
    const y = (v: number) => zeroY - (v / top) * (zeroY - TOP - SCALE_BELOW_TOP)
    const r = drawn.length > DENSE_FROM ? MARK_R_DENSE : MARK_R
    const window = result.brackets?.all_track ?? null
    const wa = window ? xOf(window.from_utc) : 0
    const wb = window ? xOf(window.to_utc) : 0
    const parts: ReactNode[] = []

    // the window between the two passes: a band to the axis, a bar on its top edge; no word in the plot
    if (window)
      parts.push(
        <g key="window">
          <rect className="window" x={wa} y={TOP} width={wb - wa} height={axisY - TOP} />
          <rect className="window-bar" x={wa} y={TOP - WINDOW_BAR} width={wb - wa} height={WINDOW_BAR} />
        </g>,
      )

    // grid and the score axis; in a low chart only every other grid line carries its number
    const everyOther = y(0) - y(top / SCORE_STEPS) < SCORE_LABEL_GAP
    for (let i = 0; i <= SCORE_STEPS; i++) {
      const v = (top / SCORE_STEPS) * i
      parts.push(
        <g key={`grid-${i}`}>
          <line className="grid" x1={LEFT} x2={W - RIGHT} y1={y(v)} y2={y(v)} />
          {(!everyOther || i % 2 === 0) && (
            <text x={SCORE_NUMBERS_X} y={y(v) + 4} textAnchor="end">
              {Number(v.toFixed(2))}
            </text>
          )}
        </g>,
      )
    }
    parts.push(
      <text key="score-name" x={0} y={TOP - 16}>
        change score
      </text>,
    )

    // where the comparison places lie: their middle (p50) to the level 99 of 100 stay below (p99)
    const banded = drawn.filter((p) => p.neighbours)
    const upper: [number, number][] = banded.map((p) => [xOf(p.time_utc), y(p.neighbours!.p99)])
    const lower = banded.map((p) => `${xOf(p.time_utc)},${y(p.neighbours!.p50)}`).reverse()
    if (banded.length > 0) parts.push(<polygon key="band" className="band" points={[...upper.map(([px, py]) => `${px},${py}`), ...lower].join(' ')} />)

    // time axis: a tick at each 1st and 15th, named unless it lies under the window's dates
    const windowMid = window ? Math.min(Math.max((wa + wb) / 2, LEFT + WINDOW_LABEL_INSET), W - RIGHT - WINDOW_LABEL_INSET) : null
    parts.push(<line key="axis" className="axis" x1={LEFT} x2={W - RIGHT} y1={axisY} y2={axisY} />)
    const day = new Date(t0)
    day.setUTCHours(0, 0, 0, 0)
    for (; day.getTime() <= t1; day.setUTCDate(day.getUTCDate() + 1)) {
      if (day.getTime() < t0 || (day.getUTCDate() !== 1 && day.getUTCDate() !== 15)) continue
      const tx = x(day.getTime())
      if (tx < LEFT + TICK_EDGE || tx > W - RIGHT - TICK_EDGE) continue
      parts.push(
        <g key={`tick-${day.getTime()}`}>
          <line className="axis" x1={tx} x2={tx} y1={axisY} y2={axisY + 4} />
          {(windowMid == null || Math.abs(tx - windowMid) >= WINDOW_LABEL_CLEAR) && (
            <text x={tx} y={axisY + 16} textAnchor="middle">
              {fmtDay(day.toISOString())}
            </text>
          )}
        </g>,
      )
    }
    // the window's dates on the axis: two ticks under its edges, the span between them
    if (window && windowMid != null)
      parts.push(
        <g key="window-days">
          <line className="window-tick" x1={wa} x2={wa} y1={axisY} y2={axisY + 5} />
          <line className="window-tick" x1={wb} x2={wb} y1={axisY} y2={axisY + 5} />
          <text className="ink" x={windowMid} y={axisY + 16} textAnchor="middle">
            {windowDays(window.from_utc, window.to_utc)}
          </text>
        </g>,
      )

    // the stated date: a line at the middle of the stated span, a triangle on top
    const sx = x((claimedFrom + claimedTo) / 2)
    parts.push(
      <g key="stated">
        <line className="stated" x1={sx} x2={sx} y1={STATED_TOP} y2={axisY} />
        <path className="stated-mark" d={`M${sx - 5},${STATED_TOP - 4} h10 l-5,7 z`} />
      </g>,
    )

    // the building's line and the boxes labels keep clear of
    const scored = drawn.filter(hasScore)
    const curve: [number, number][] = scored.map((p) => [xOf(p.time_utc), y(p.score!)])
    const marks: Box[] = curve.map(([mx, my]) => [mx - r - LABEL_CLEAR, my - r - LABEL_CLEAR, mx + r + LABEL_CLEAR, my + r + LABEL_CLEAR])
    const statedLine: [number, number][] = [
      [sx, STATED_TOP],
      [sx, axisY],
    ]
    const placed: Box[] = []
    type Spot = { x: number; y: number; anchor: 'start' | 'end' }
    /** The first spot whose box touches no mark, no line and no label placed before; else the first one. */
    function place(spots: Spot[], chars: number, charWidth: number): Spot {
      const boxOf = (spot: Spot) => textBox(spot.x, spot.y, chars, charWidth, spot.anchor)
      const free = (spot: Spot) => {
        const b = boxOf(spot)
        return b[0] >= 0 && b[2] <= W && !marks.some((m) => overlaps(b, m)) && !placed.some((m) => overlaps(b, m)) && !crosses(b, curve) && !crosses(b, statedLine)
      }
      const spot = spots.find(free) ?? spots[0]
      placed.push(boxOf(spot))
      return spot
    }
    const labels: ReactNode[] = []

    // "stated date": left of its line (or of the window when the line lies inside it), else right of it
    {
      const inside = window != null && sx >= wa && sx <= wb
      const leftAt = (inside ? wa : sx) - 9
      const rightAt = (inside ? wb : sx) + 9
      const left: Spot = { x: leftAt, y: TOP - 9, anchor: 'end' }
      const right: Spot = { x: rightAt, y: TOP - 9, anchor: 'start' }
      const spot = place(leftAt - LEFT < STATED_ROOM ? [right, left] : [left, right], 'stated date'.length, LABEL_CHAR)
      labels.push(
        <text key="stated-label" className="ink" x={spot.x} y={spot.y} textAnchor={spot.anchor}>
          stated date
        </text>,
      )
    }

    // "this building": above its last marks, else under them, else above its first marks
    if (scored.length > 0) {
      const last = curve.slice(-3).map(([, py]) => py)
      const first = curve.slice(0, 3).map(([, py]) => py)
      const spot = place(
        [
          { x: W - RIGHT, y: Math.min(...last) - 14, anchor: 'end' },
          { x: W - RIGHT, y: Math.max(...last) + 18, anchor: 'end' },
          { x: curve[0][0], y: Math.min(...first) - 14, anchor: 'start' },
        ],
        'this building'.length,
        LABEL_CHAR,
      )
      labels.push(
        <text key="building-label" className="ink halo" x={spot.x} y={spot.y} textAnchor={spot.anchor}>
          this building
        </text>,
      )
    }

    // the band's words, always on its upper edge (under it they would read as the places' middle): at the left
    // end, else at the right end, else at the left end with the halo interrupting what lies under it
    if (banded.length > 0) {
      const width = BAND_WORDS.length * TEXT_CHAR
      const x0 = upper[0][0] + 2
      const x1 = upper[upper.length - 1][0] - 2
      const spot = place(
        [
          { x: x0, y: edgeAt(upper, x0, x0 + width, Math.min) - 6, anchor: 'start' },
          { x: x1, y: edgeAt(upper, x1 - width, x1, Math.min) - 6, anchor: 'end' },
        ],
        BAND_WORDS.length,
        TEXT_CHAR,
      )
      labels.push(
        <text key="band-label" className="halo" x={spot.x} y={spot.y} textAnchor={spot.anchor}>
          {BAND_WORDS}
        </text>,
      )
    }

    if (scored.length > 1) parts.push(<polyline key="line" className="line" points={curve.map(([cx, cy]) => `${cx},${cy}`).join(' ')} />)

    // each pass with a mark: one control
    for (const p of scored) {
      const px = xOf(p.time_utc)
      const cy = y(p.score!)
      const look = lookOf(p)
      const on = p.time_utc === selectedPass
      parts.push(
        <g
          key={`pass-${p.time_utc}`}
          className="pass"
          tabIndex={0}
          role="button"
          aria-pressed={on}
          aria-label={`Pass of ${fmtDate(p.time_utc)}, ${fmtClock(p.time_utc)} UTC, orbit ${p.rel_orbit}`}
          onClick={() => toggle(p.time_utc)}
          onKeyDown={(event: KeyboardEvent) => {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault()
              toggle(p.time_utc)
            }
          }}
          onPointerEnter={() => setHover(p.time_utc)}
          onPointerLeave={() => setHover((h) => (h === p.time_utc ? null : h))}
          onFocus={() => setHover(p.time_utc)}
          onBlur={() => setHover((h) => (h === p.time_utc ? null : h))}
        >
          <rect className="hit" x={px - r - HIT_PAD} y={cy - r - HIT_PAD} width={2 * (r + HIT_PAD)} height={2 * (r + HIT_PAD)} />
          {on && <circle className="pick" cx={px} cy={cy} r={PICK_R} />}
          <Mark look={look} cx={px} cy={cy} r={r} />
        </g>,
      )
    }
    parts.push(...labels)

    // the key under the axis, only the kinds drawn; a picked pass's line takes its place
    const keyY = axisY + KEY_BELOW_AXIS
    if (picked) {
      pickedLine = (
        <p className="key--picked" style={{ left: LEFT, top: keyY - 10 }}>
          <span>
            <i className="pick" aria-hidden />
            <b>
              {fmtPass(picked.time_utc)} · orbit {picked.rel_orbit} · {passWords(picked)}
            </b>
          </span>
          <button type="button" onClick={() => onSelectPass(null)}>
            Clear
          </button>
        </p>
      )
    } else {
      const kinds = new Set(scored.map(lookOf))
      let kx = LEFT
      for (const [look, words] of [
        ['ring', 'no change'],
        ['disc', 'lasting change'],
        ['unclear', 'unclear'],
      ] as const) {
        if (!kinds.has(look)) continue
        parts.push(
          <g key={`key-${look}`} className="key" transform={`translate(${kx} ${keyY})`}>
            <Mark look={look} cx={5} cy={-4} r={look === 'disc' ? 4 : 3.6} />
            <text x={15}>{words}</text>
          </g>,
        )
        kx += 15 + words.length * KEY_CHAR + KEY_GAP
      }
    }

    svg = (
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} width={W} height={H} role="group" aria-label="Change score of the building per radar pass against the comparison places">
        {parts}
      </svg>
    )
    if (tipPass) {
      const px = xOf(tipPass.time_utc)
      const right = px + 16 + TIP_WIDTH > W
      tip = (
        <div className="pass-tip" style={right ? { right: W - px + 16, top: 0 } : { left: px + 16, top: 0 }}>
          <PassTip pass={tipPass} places={places} />
        </div>
      )
    }
  }

  return (
    <div className="chart-box" ref={box.ref}>
      {svg}
      {pickedLine}
      {tip}
    </div>
  )
}

/** A pass's mark: no change a ring, lasting change a disc, unclear a ring with its left half filled. */
function Mark({ look, cx, cy, r }: { look: Look; cx: number; cy: number; r: number }) {
  if (look === 'unclear')
    return (
      <>
        <circle className="unclear" cx={cx} cy={cy} r={r} />
        <path className="half" d={`M${cx},${cy - r} a${r},${r} 0 0 0 0,${2 * r} z`} />
      </>
    )
  return <circle className={look} cx={cx} cy={cy} r={r} />
}

/** The highest y (`pick` Math.min) of a polyline between two x, its ends interpolated. */
function edgeAt(points: [number, number][], from: number, to: number, pick: (...v: number[]) => number): number {
  const at = (px: number) => {
    if (px <= points[0][0]) return points[0][1]
    for (let i = 1; i < points.length; i++) {
      const [x0, y0] = points[i - 1]
      const [x1, y1] = points[i]
      if (px <= x1) return x1 === x0 ? y1 : y0 + ((y1 - y0) * (px - x0)) / (x1 - x0)
    }
    return points[points.length - 1][1]
  }
  return pick(at(from), at(to), ...points.filter(([px]) => px > from && px < to).map(([, py]) => py))
}

function PassTip({ pass, places }: { pass: Pass; places: number }) {
  return (
    <>
      <p className="pass-tip__when">{fmtPass(pass.time_utc)}</p>
      <p>
        {pass.platform}, orbit {pass.rel_orbit} {pass.direction}
      </p>
      <p>{passWords(pass).replace(/^pass/, 'Pass')}</p>
      {pass.score != null && <p>Change score {pass.score.toFixed(2)}</p>}
      {pass.rank != null && (
        <p>
          {Math.round(pass.rank * places)} of {places} comparison places score lower
        </p>
      )}
      {(pass.quality ?? []).length > 0 && (
        <ul className="pass-tip__notes">
          {(pass.quality ?? []).map((note) => (
            <li key={note}>{humanize(note)}</li>
          ))}
        </ul>
      )}
      {pass.area_wide && <p className="pass-tip__note">Change across the whole area, not only this building.</p>}
    </>
  )
}
