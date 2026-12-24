import { test } from 'node:test'
import assert from 'node:assert/strict'
import { CATEGORIES, addressText, awaitingYes, monthStats, previewFrom, trackingText, withStatus } from './view.js'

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

// ---- G3: live order status pushed into the chat ----
const snap = (status, extra = {}) => ({ order_id: 'ord_1', status, restaurant: { name: 'Dosa House' }, eta_remaining_minutes: 12, ...extra })

test('trackingText: says what happened in plain words', () => {
  assert.match(trackingText(snap('OUT_FOR_DELIVERY')), /on the way.*12 min/i)
  assert.match(trackingText(snap('DELIVERED')), /delivered/i)
  assert.match(trackingText(snap('PREPARING')), /Dosa House/)
})

test('withStatus: a new active order gets one note, a repeat of the same status gets none', () => {
  const ms = [user(), asst([placed])]
  const one = withStatus(ms, snap('PLACED'))
  assert.equal(one.length, 3)
  assert.deepEqual([one[2].role, one[2].status, one[2].orderId], ['status', 'PLACED', 'ord_1'])
  assert.equal(withStatus(one, snap('PLACED')), one)
  assert.equal(withStatus(one, snap('ACCEPTED')).length, 4)
})

test('withStatus: an order first seen already delivered adds nothing (old orders on page load)', () => {
  const ms = [user()]
  assert.equal(withStatus(ms, snap('DELIVERED')), ms)
  assert.equal(withStatus(ms, snap('CANCELLED')), ms)
  const tracked = withStatus(ms, snap('OUT_FOR_DELIVERY'))
  assert.equal(withStatus(tracked, snap('DELIVERED')).length, 3)  // but a live change to delivered does
})

test('withStatus: never lands inside a reply that is still streaming', () => {
  const streaming = { role: 'assistant', text: 'Look', tools: [], streaming: true }
  const out = withStatus([user(), streaming], snap('PLACED'))
  assert.equal(out[1].role, 'status')
  assert.equal(out[out.length - 1], streaming)
})

test('awaitingYes: a status note after an unanswered preview keeps the Yes button', () => {
  const ms = [user(), asst([preview(300)])]
  assert.equal(awaitingYes(withStatus(ms, snap('PREPARING', { order_id: 'ord_old' }))), true)
})
