// Words of the evidence chart that are worth a test of their own (no imports, so node --test runs it as it is).

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** The window's two passes as one date span on the time axis: "24 – 29 May" in one month, "28 May – 2 Jun" across
 *  two (days in UTC, as the axis). */
export function windowDays(fromIso: string, toIso: string): string {
  const from = new Date(fromIso)
  const to = new Date(toIso)
  const day = (d: Date) => `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`
  const sameMonth = from.getUTCMonth() === to.getUTCMonth() && from.getUTCFullYear() === to.getUTCFullYear()
  return sameMonth ? `${from.getUTCDate()} – ${day(to)}` : `${day(from)} – ${day(to)}`
}
