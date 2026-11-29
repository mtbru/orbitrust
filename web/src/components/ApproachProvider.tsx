import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useMemo, useState, type ReactNode } from 'react'
import { useSearchParams } from 'react-router'
import { ApproachContext, choiceId, DEFAULT_APPROACH, parseChoice, serviceFor, VIA_PARAM, type ApproachState } from '../approach'

// One cache per approach: answers of one service never show under another, and
// switching back finds the earlier answers still there.
const clients = new Map<string, QueryClient>()
function clientFor(id: string): QueryClient {
  let client = clients.get(id)
  if (!client) {
    client = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } })
    clients.set(id, client)
  }
  return client
}

/** An earlier version kept the switch's last choice here; with no switch it would hold a method nobody sees. */
const STORAGE_KEY = 'orbitrust.approach'
try {
  localStorage.removeItem(STORAGE_KEY)
} catch {
  /* private mode: nothing stored */
}

/**
 * Holds the approach and method ("live" or "live:logratio"): ?via= in the link, else the default approach with its
 * service's default method. A link's ?via= holds after navigating away from that link (scripts and the mock use it).
 */
export function ApproachProvider({ children }: { children: ReactNode }) {
  const [params] = useSearchParams()
  const linked = parseChoice(params.get(VIA_PARAM))
  const via = linked && choiceId(linked.approach.id, linked.scorer)
  const [chosen, setChosen] = useState(via ?? DEFAULT_APPROACH)
  const [seenVia, setSeenVia] = useState(via)
  if (via !== seenVia) {
    setSeenVia(via)
    if (via) setChosen(via)
  }

  const state = useMemo<ApproachState>(() => {
    const { approach, scorer } = parseChoice(chosen) ?? parseChoice(DEFAULT_APPROACH)!
    return { ...serviceFor(approach, scorer), approach, scorer, choice: choiceId(approach.id, scorer) }
  }, [chosen])

  return (
    <ApproachContext.Provider value={state}>
      <QueryClientProvider client={clientFor(state.approach.id)}>{children}</QueryClientProvider>
    </ApproachContext.Provider>
  )
}
