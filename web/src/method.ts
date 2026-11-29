// GET /api/method, loaded once: every verdict text and colour on every page
// comes from here, never from the front end's own wording.
import { createContext, useContext } from 'react'
import type { MethodInfo, Verdict } from './api/client'
import { fmtDate, fmtDateTime, fmtDay } from './format'

/** The service names colours; these are their calm on-screen tones. No red. */
const TONES: Record<string, { ink: string; wash: string }> = {
  green: { ink: '#2c6a4d', wash: '#e2eee7' },
  amber: { ink: '#9a5b06', wash: '#f5e9d3' },
  grey: { ink: '#66707c', wash: '#e7eaed' },
}

/** The certificate's verdict signs and tones; the record sheet uses these instead of TONES. */
export const SIGNS: Record<Verdict, { sign: 'disc' | 'triangle' | 'ring' | 'diamond'; tone: string }> = {
  supported: { sign: 'disc', tone: '#2c6a4d' },
  date_differs: { sign: 'triangle', tone: '#8a5a00' },
  not_detectable: { sign: 'ring', tone: '#57626e' },
  inconclusive: { sign: 'diamond', tone: '#57626e' },
}

export interface VerdictLook {
  verdict: Verdict
  /** The enum, made readable ("date_differs" -> "Date differs"); the method has no short labels. */
  name: string
  colour: string
  ink: string
  wash: string
  template: string
}

export const MethodContext = createContext<MethodInfo | null>(null)

export function useMethod() {
  const method = useContext(MethodContext)
  if (!method) throw new Error('useMethod outside MethodProvider')

  function look(verdict: Verdict | null | undefined): VerdictLook | null {
    if (!verdict) return null
    const entry = method!.verdicts.find((item) => item.verdict === verdict)
    const colour = entry?.colour ?? 'grey'
    const tone = TONES[colour] ?? TONES.grey
    const name = verdict.replace(/_/g, ' ')
    return {
      verdict,
      name: name.charAt(0).toUpperCase() + name.slice(1),
      colour,
      ink: tone.ink,
      wash: tone.wash,
      template: entry?.en ?? verdict,
    }
  }

  /**
   * The method's sentence with the bracket filled in, as the engine does it. `days`: the bracket in days
   * ("24 May" to "29 May 2024", the start's year only when it differs), the minutes left to the passes.
   */
  function sentence(
    verdict: Verdict | null | undefined,
    start?: string | null,
    end?: string | null,
    reasons?: string[],
    days = false,
  ): string {
    const found = look(verdict)
    if (!found) return ''
    const sameYear = start && end && new Date(start).getUTCFullYear() === new Date(end).getUTCFullYear()
    const startText = days ? (sameYear ? fmtDay(start) : fmtDate(start)) : fmtDateTime(start)
    const endText = days ? fmtDate(end) : fmtDateTime(end)
    return found.template
      .replace('{start}', start ? startText : '?')
      .replace('{end}', end ? endText : '?')
      .replace('{reasons}', reasons && reasons.length ? reasons.join(', ') : 'none given')
  }

  return { method: method!, look, sentence }
}
