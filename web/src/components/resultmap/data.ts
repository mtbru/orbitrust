// The map's own data: the cells of the change layer and the method's kind.
// Dev only: `?mapfixture=example` answers the cells from the contract example whatever the
// service says; `?mapfixture=none` answers "none" (to see the map without the layer).
import { useQuery } from '@tanstack/react-query'
import { mapCalls, type CellGrid, type Result } from '../../api/client'
import { useService } from '../../approach'

type Fixture = 'example' | 'none' | null

function fixtureMode(): Fixture {
  if (!import.meta.env.DEV || typeof window === 'undefined') return null
  const value = new URLSearchParams(window.location.search).get('mapfixture')
  return value === 'example' || value === 'none' ? value : null
}

// `import.meta.env.DEV` is a constant: the production build drops the fixtures entirely.
async function exampleCells(): Promise<CellGrid | null> {
  if (!import.meta.env.DEV) return null
  return (await import('./fixtures/cells.example.json')).default as unknown as CellGrid
}

/** The cells of the result, null when it has none (older result, method without them, 404). */
export function useCells(result: Result) {
  const service = useService()
  const fixture = fixtureMode()
  return useQuery({
    queryKey: ['map-cells', service.base, result.claim_id, fixture],
    queryFn: async () => {
      if (fixture === 'example') return exampleCells()
      if (fixture === 'none') return null
      return mapCalls(service).cells(result.claim_id)
    },
    staleTime: Infinity,
    retry: false,
  })
}

/** Is the method a learned one, and its label? From GET /api/scorers; unknown counts as not learned. */
export function useLearned(scorer: string | undefined) {
  const { api, base } = useService()
  const list = useQuery({ queryKey: ['scorers', base], queryFn: () => api.scorers(), staleTime: Infinity, retry: false })
  const found = list.data?.scorers?.find((s) => s.name === scorer)
  return { learned: found?.kind === 'learned', label: found?.label ?? scorer ?? '' }
}
