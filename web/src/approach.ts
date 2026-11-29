// Detection approaches: each is one running OrbiTrust service, listed in
// web/approaches.json (plus approaches.local.json). A link's ?via= picks the
// service and, optionally, the method its claims name ("live:logratio");
// without it the default approach runs its service's default method. Pages
// never name a service: they call useService().
import { createContext, useContext } from 'react'
import { createService, type Service } from './api/client'

export type Approach = { id: string; label: string; url: string; note: string }

declare const __APPROACHES__: Approach[]
declare const __DEFAULT_APPROACH__: string

export const APPROACHES: Approach[] = __APPROACHES__
export const DEFAULT_APPROACH: string = __DEFAULT_APPROACH__

/** The search parameter that picks an approach (and method) in a shared link: /claims/x?via=live:logratio */
export const VIA_PARAM = 'via'

export const findApproach = (id: string | null | undefined) => APPROACHES.find((a) => a.id === id)

/** An approach, and the method its claims name (null: the service's default). */
export type Choice = { approach: Approach; scorer: string | null }

const SCORER_NAME = /^[a-z0-9_]+$/

/** "live" or "live:logratio" -> the choice; undefined when the approach is unknown. */
export function parseChoice(value: string | null | undefined): Choice | undefined {
  if (!value) return undefined
  const [id, scorer] = value.split(':', 2)
  const approach = findApproach(id)
  if (!approach) return undefined
  return { approach, scorer: scorer && SCORER_NAME.test(scorer) ? scorer : null }
}

export const choiceId = (approachId: string, scorer: string | null) => (scorer ? `${approachId}:${scorer}` : approachId)

/** The calls of an approach's service, through its dev-proxy prefix; claims name the method. */
export const serviceFor = (approach: Approach, scorer: string | null = null) => createService(`/via/${approach.id}`, scorer)

export type ApproachState = Service & {
  approach: Approach
  /** The method claims name; null runs the service's default. */
  scorer: string | null
  /** approach id, or "approach:method" */
  choice: string
}

export const ApproachContext = createContext<ApproachState | null>(null)

export function useApproach(): ApproachState {
  const state = useContext(ApproachContext)
  if (!state) throw new Error('useApproach outside ApproachProvider')
  return state
}

/** The calls of the chosen approach's service. */
export const useService = (): Service => useApproach()
