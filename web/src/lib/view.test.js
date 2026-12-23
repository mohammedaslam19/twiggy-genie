import { test } from 'node:test'
import assert from 'node:assert/strict'
import { CATEGORIES, addressText, awaitingYes, monthStats, previewFrom } from './view.js'

const preview = (total, ok = true) => ({ name: 'preview_order', ok, data: ok ? { total, restaurant: { name: 'R' }, items: [] } : undefined })
const placed = { name: 'place_order', ok: true, data: { order_id: 'ord_1' } }
const asst = (tools, extra = {}) => ({ role: 'assistant', text: 'ok', tools, ...extra })
const user = (text = 'hi') => ({ role: 'user', text })

test('previewFrom: nothing, or only a failed preview, gives null', () => {
  assert.equal(previewFrom([]), null)
  assert.equal(previewFrom([preview(100, false)]), null)
})

test('previewFrom: returns the last ok preview', () => {
  assert.equal(previewFrom([preview(100), preview(250)]).total, 250)
})

test('awaitingYes: true right after a preview', () => {
  assert.equal(awaitingYes([user(), asst([preview(272)])]), true)
})

test('awaitingYes: false once the order is placed in the same message', () => {
  assert.equal(awaitingYes([user(), asst([preview(272), placed])]), false)
})

test('awaitingYes: false when the user has already replied', () => {
  assert.equal(awaitingYes([user(), asst([preview(272)]), user('yes')]), false)
})

test('awaitingYes: false while the reply is still streaming', () => {
  assert.equal(awaitingYes([user(), asst([preview(272)], { streaming: true })]), false)
})

test('awaitingYes: false for an empty chat', () => {
  assert.equal(awaitingYes([]), false)
})

test('monthStats: counts only this calendar month and skips cancelled orders', () => {
  const now = new Date('2026-12-23T12:00:00Z')
  const orders = [
    { placed_at: '2026-12-02T10:00:00Z', total: 300, status: 'DELIVERED' },
    { placed_at: '2026-12-20T10:00:00Z', total: 200, status: 'CANCELLED' },
    { placed_at: '2026-11-30T10:00:00Z', total: 500, status: 'DELIVERED' },
  ]
  assert.deepEqual(monthStats(orders, now), { spent: 300, count: 1 })
  assert.deepEqual(monthStats([], now), { spent: 0, count: 0 })
})

test('CATEGORIES: six categories, each with a ready-made request', () => {
  assert.equal(CATEGORIES.length, 6)
  for (const c of CATEGORIES) assert.ok(c.prompt && c.label && c.emoji)
})

test('addressText: text, line1, or empty', () => {
  assert.equal(addressText({ address_text: 'Pune (city centre)', city: 'Pune' }), 'Pune (city centre)')
  assert.equal(addressText({ line1: '12 MG Road' }), '12 MG Road')
  assert.equal(addressText(null), '')
})

test('awaitingYes: false for a preview restored from history (no data)', () => {
  assert.equal(awaitingYes([user(), asst([{ name: 'preview_order', ok: true }])]), false)
})

test('awaitingYes: false once the confirmation has expired', () => {
  const now = new Date('2026-12-23T12:00:00Z')
  const stale = { name: 'preview_order', ok: true, data: { total: 272, expires_at: '2026-12-23T11:50:00Z' } }
  const fresh = { name: 'preview_order', ok: true, data: { total: 272, expires_at: '2026-12-23T12:04:00Z' } }
  assert.equal(awaitingYes([user(), asst([stale])], now), false)
  assert.equal(awaitingYes([user(), asst([fresh])], now), true)
})
