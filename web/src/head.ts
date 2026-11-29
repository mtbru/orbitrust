// The sheet's head: the verdict's headline (a few words) and the one line under it.
// The service names both in GET /api/method (each verdict's `headline`, its `en` the line; inconclusive: the line
// is a template with {reasons}, filled from the method's `reasons` phrases). An engine or mock without them gets
// the same words from here, so the page reads the same against either.
import type { MethodInfo, Verdict } from './api/client'

/** The words the service hands out, kept here for services that do not yet. */
export const HEADS: Record<Verdict, { headline: string; line: string }> = {
  supported: { headline: 'Date supported', line: 'The building changed in the window below, which includes the stated date.' },
  date_differs: {
    headline: 'Date differs',
    line: 'The building changed in the window below, which does not include the stated date. For review by a person.',
  },
  not_detectable: { headline: 'Not detectable', line: 'No lasting change at this sensitivity. That does not rule damage out.' },
  inconclusive: { headline: 'Inconclusive', line: '{reasons}' },
}

/** The service's reason phrases (orbitrust.verdict.REASON_TEXT), for services that do not hand them out. */
export const REASONS: Record<string, string> = {
  too_small: 'the building is too small for 10 m radar pixels',
  too_few_patches: 'too few comparable places around the building',
  change_before: 'the building already changed before the test period',
  thin_normal: 'too few earlier passes to know what normal looks like',
  too_few_passes: 'too few radar passes after the claimed date',
  unconfirmed: 'a change appears but no later pass confirms it yet',
  no_clean_pass: 'no pass shows the building unchanged before the change',
  area_wide: 'area-wide change: more than 30% of the comparable places changed on the same passes',
}

/** Older services and the mock send neither `headline` nor `reasons`, whatever the types say. */
type Method = Omit<MethodInfo, 'verdicts' | 'reasons'> & {
  verdicts: { verdict: Verdict; en: string; headline?: string | null }[]
  reasons?: Record<string, string> | null
}

/** Reason codes in words, joined as the engine joins them; a code without a phrase is never shown as a code. */
export function reasonWords(codes: string[] | null | undefined, phrases: Record<string, string>): string {
  if (!codes || codes.length === 0) return 'no reason was given'
  return codes.map((code) => phrases[code] ?? REASONS[code] ?? code.replace(/_/g, ' ')).join('; ')
}

/** The headline and line of a verdict; the line as a sentence (capital first letter, closing full stop). */
export function verdictHead(method: Method, verdict: Verdict, reasons?: string[] | null): { headline: string; line: string } {
  const entry = method.verdicts.find((item) => item.verdict === verdict)
  const fromService = entry?.headline ? { headline: entry.headline, line: entry.en } : HEADS[verdict]
  const filled = fromService.line.replace('{reasons}', reasonWords(reasons, method.reasons ?? REASONS))
  const line = filled.charAt(0).toUpperCase() + filled.slice(1)
  return { headline: fromService.headline, line: /[.!?]$/.test(line) ? line : `${line}.` }
}
