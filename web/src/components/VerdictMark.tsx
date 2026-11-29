import type { Verdict } from '../api/client'
import { verdictHead } from '../head'
import { useMethod } from '../method'

/** Colour dot and the verdict's name; its headline and line on hover (the reasons in words, never as codes). */
export function VerdictMark({ verdict, reasons }: { verdict: Verdict | null | undefined; reasons?: string[] | null }) {
  const { method, look } = useMethod()
  const found = look(verdict)
  if (!verdict || !found) return <span className="verdict-mark verdict-mark--none">No result</span>
  const head = verdictHead(method, verdict, reasons)
  return (
    <span className="verdict-mark" style={{ color: found.ink }} title={`${head.headline}. ${head.line}`}>
      <span className="verdict-mark__dot" style={{ background: found.ink }} aria-hidden />
      {found.name}
    </span>
  )
}
