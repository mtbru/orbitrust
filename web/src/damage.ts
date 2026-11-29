// The damage number of a result (Result.damage), in the certificate's words.
// The service does not hand out the certificate's rows (orbitrust.texts.damage_rows), so the wording is copied here,
// in this one place: change it here and the page follows.
import type { Result } from './api/client'

export type Damage = NonNullable<Result['damage']>

export const DAMAGE_TEXT = {
  label: 'Damage probability',
  notComputed: 'not computed',
}

/** A share as a whole percent; under 1 and over 99 kept apart (as the certificate writes it). */
export function percent(share: number): string {
  if (share < 0.005) return 'under 1 %'
  if (share > 0.995) return 'over 99 %'
  return `${Math.round(share * 100)} %`
}

/** The "Damage probability" row: the percent alone; `percent` null = not computed.
 *  Null without a damage block (older results): no row. */
export function damageRow(damage: Damage | null | undefined): { percent: string | null } | null {
  if (!damage) return null
  return { percent: damage.probability == null ? null : percent(damage.probability) }
}
