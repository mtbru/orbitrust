// Dev only: renders ResultMap in a slot of a given size against a running service (see harness.html).
import '@fontsource-variable/source-sans-3'
import '../../styles.css'
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { createRoot } from 'react-dom/client'
import { ApproachContext, APPROACHES, serviceFor, useService, type ApproachState } from '../../approach'
import { ResultMap } from './ResultMap'

const params = new URLSearchParams(window.location.search)
const W = Number(params.get('w') ?? 965)
const H = Number(params.get('h') ?? 542)
const approach = APPROACHES.find((a) => a.id === (params.get('via') ?? 'mock')) ?? APPROACHES[0]
const scorer = params.get('scorer')
const service = serviceFor(approach, scorer)
const state: ApproachState = { ...service, approach, scorer, choice: approach.id }

export function Harness() {
  const { api } = useService()
  const claim = params.get('claim') ?? 'demo-0001'
  const result = useQuery({ queryKey: ['result', claim], queryFn: () => api.result(claim) })
  if (!result.data) return <p>{result.isError ? String(result.error) : 'Loading…'}</p>
  return (
    <div id="slot" style={{ width: W, height: H, position: 'relative' }}>
      <ResultMap result={result.data} />
    </div>
  )
}

createRoot(document.getElementById('root')!).render(
  <ApproachContext.Provider value={state}>
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } } })}>
      <Harness />
    </QueryClientProvider>
  </ApproachContext.Provider>,
)
