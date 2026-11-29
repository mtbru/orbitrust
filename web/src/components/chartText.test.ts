// Run: node --test src/components/chartText.test.ts  (from web/)
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { windowDays } from './chartText.ts'

test('the window as one span: month once in one month, both across two', () => {
  assert.equal(windowDays('2024-05-24T15:21:23Z', '2024-05-29T15:29:10Z'), '24 – 29 May')
  assert.equal(windowDays('2024-05-28T04:00:00Z', '2024-06-02T04:00:00Z'), '28 May – 2 Jun')
  assert.equal(windowDays('2023-12-30T04:00:00Z', '2024-01-02T04:00:00Z'), '30 Dec – 2 Jan')
})
