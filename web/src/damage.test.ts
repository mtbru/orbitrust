// Run: node --test src/damage.test.ts  (from web/; Node 24 strips the types itself)
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { test } from 'node:test'
import { damageRow, percent } from './damage.ts'

const contract = JSON.parse(readFileSync(new URL('../../contracts/examples/result.json', import.meta.url), 'utf8'))

test('the contract example: the percent alone', () => {
  assert.deepEqual(damageRow(contract.damage), { percent: '99 %' })
})

test('no probability (a building under 1,000 m²): not computed, without the note', () => {
  const small = { ...contract.damage, probability: null, probability_low: null, probability_high: null, changed_share: null, note: 'buildings under 1,000 m² are outside the calibration' }
  assert.deepEqual(damageRow(small), { percent: null })
})

test('an older result without damage: no row', () => {
  assert.equal(damageRow(undefined), null)
  assert.equal(damageRow(null), null)
})

test('percent keeps the ends apart, as the certificate does', () => {
  assert.equal(percent(0.004), 'under 1 %')
  assert.equal(percent(0.9926), '99 %')
  assert.equal(percent(0.996), 'over 99 %')
  assert.equal(percent(0.28), '28 %')
})
