import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { useService } from '../approach'
import { MethodContext } from '../method'
import { ErrorPanel } from './ErrorPanel'

export function MethodProvider({ children }: { children: ReactNode }) {
  const { api } = useService()
  const method = useQuery({ queryKey: ['method'], queryFn: api.method, staleTime: Infinity })
  if (method.isPending) return <p className="booting">Loading the method…</p>
  if (method.isError)
    return (
      <main className="page">
        <ErrorPanel error={method.error} what="the method texts" onRetry={() => method.refetch()} />
      </main>
    )
  return <MethodContext.Provider value={method.data}>{children}</MethodContext.Provider>
}

