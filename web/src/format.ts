// Dates and numbers, always in UTC as the record states them.
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']

const pad = (n: number) => String(n).padStart(2, '0')

/** "2024-05-25" -> "25 May 2024" */
export function fmtDate(iso: string | null | undefined): string {
  if (!iso) return '–'
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso)
  if (Number.isNaN(d.getTime())) return iso
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`
}

/** "2024-05-24T15:21:23Z" -> "24 May" (UTC; a day without its year) */
export function fmtDay(iso: string | null | undefined): string {
  if (!iso) return '–'
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00Z` : iso)
  if (Number.isNaN(d.getTime())) return iso
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`
}

/** "2024-05-24T15:21:23Z" -> "15:21" (UTC) */
export function fmtClock(iso: string | null | undefined): string {
  if (!iso) return '–'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`
}

/** A pass by name: "2024-05-24T15:21:23Z" -> "Fri 24 May 2024, 15:21 UTC" */
export function fmtPass(iso: string | null | undefined): string {
  if (!iso) return '–'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return `${DAYS[d.getUTCDay()]} ${fmtDate(iso)}, ${fmtClock(iso)} UTC`
}

/** Two days as a span with the year once: "24 May to 29 May 2024", "28 Dec 2023 to 3 Jan 2024". */
export function fmtSpan(fromIso: string, toIso: string): string {
  const sameYear = new Date(fromIso).getUTCFullYear() === new Date(toIso).getUTCFullYear()
  return `${sameYear ? fmtDay(fromIso) : fmtDate(fromIso)} to ${fmtDate(toIso)}`
}

/** "2024-05-24T15:21:23Z" -> "24 May 2024, 15:21 UTC" */
export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return '–'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return `${fmtDate(iso)}, ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())} UTC`
}

/** Short form for tables and axes: "24 May 15:21" */
export function fmtShort(iso: string | null | undefined, withYear = false): string {
  if (!iso) return '–'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const day = `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}${withYear ? ` ${d.getUTCFullYear()}` : ''}`
  return `${day} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`
}

/** 120.1 -> "120 h (5.0 days)" */
export function fmtHours(hours: number | null | undefined): string {
  if (hours == null) return '–'
  return `${Math.round(hours)} h (${(hours / 24).toFixed(1)} days)`
}

export function fmtArea(m2: number | null | undefined): string {
  if (m2 == null) return '–'
  return `${Math.round(m2).toLocaleString('en-GB')} m²`
}

export function fmtShare(share: number | null | undefined, digits = 0): string {
  if (share == null) return '–'
  return `${(share * 100).toFixed(digits)} %`
}

/** "copernicus_traces" -> "Copernicus traces" */
export function humanize(key: string): string {
  const text = key.replace(/_/g, ' ')
  return text.charAt(0).toUpperCase() + text.slice(1)
}
