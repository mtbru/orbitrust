// Run: node --test src/head.test.ts  (from web/; Node 24 strips the types itself)
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { verdictHead } from './head.ts'

const old = { verdicts: [{ verdict: 'inconclusive', colour: 'grey', en: 'Inconclusive: {reasons}.' }] } as never

test('an older service: the words from the page, the reason in words', () => {
  assert.deepEqual(verdictHead(old, 'supported'), {
    headline: 'Date supported',
    line: 'The building changed in the window below, which includes the stated date.',
  })
  assert.deepEqual(verdictHead(old, 'inconclusive', ['change_before']), {
    headline: 'Inconclusive',
    line: 'The building already changed before the test period.',
  })
})

test('never a raw code: unknown codes in words, several joined, none named', () => {
  assert.equal(verdictHead(old, 'inconclusive', ['too_small', 'new_code']).line, 'The building is too small for 10 m radar pixels; new code.')
  assert.equal(verdictHead(old, 'inconclusive', []).line, 'No reason was given.')
})

test('a newer service: its headline, its line, its phrases', () => {
  const method = {
    verdicts: [
      { verdict: 'date_differs', colour: 'amber', en: 'Changed outside the window.', headline: 'Date differs' },
      { verdict: 'inconclusive', colour: 'grey', en: 'No finding: {reasons}.', headline: 'Inconclusive' },
    ],
    reasons: { change_before: 'changed early' },
  } as never
  assert.deepEqual(verdictHead(method, 'date_differs'), { headline: 'Date differs', line: 'Changed outside the window.' })
  assert.equal(verdictHead(method, 'inconclusive', ['change_before']).line, 'No finding: changed early.')
})
