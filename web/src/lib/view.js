// Pure view logic for the chat UI (no React): unit-tested with `npm test`.

// Food categories on the empty chat screen; clicking one sends its prompt as a normal chat message.
export const CATEGORIES = [
  { key: 'biryani', label: 'Biryani', emoji: '🍛', tint: '#fff4e5', prompt: 'Show me biryani options' },
  { key: 'healthy', label: 'Healthy', emoji: '🥗', tint: '#eefaf0', prompt: 'Something healthy and light' },
  { key: 'spicy', label: 'Spicy', emoji: '🌶️', tint: '#fff0f0', prompt: 'Something spicy under ₹300' },
  { key: 'chinese', label: 'Chinese', emoji: '🍜', tint: '#f3efff', prompt: 'Chinese food for dinner' },
  { key: 'dosa', label: 'Dosa', emoji: '🥞', tint: '#fff7e0', prompt: 'A South Indian dosa meal' },
  { key: 'desserts', label: 'Desserts', emoji: '🍰', tint: '#ffeef6', prompt: 'A dessert under ₹200' },
]

// The data of the last successful preview_order among a message's tool calls, or null.
export function previewFrom(tools) {
  for (let i = (tools?.length ?? 0) - 1; i >= 0; i--) {
    const t = tools[i]
    if (t.name === 'preview_order' && t.ok === true && t.data) return t.data
  }
  return null
}

// Show the "Yes, place it" quick reply only right after a live preview the user has not answered yet:
// not for a preview restored from history (no data) and not once its confirmation has expired.
export function awaitingYes(messages, now = new Date()) {
  const last = messages?.filter((m) => m.role !== 'status').at(-1)  // live tracking notes don't answer a preview
  if (!last || last.role !== 'assistant' || last.streaming) return false
  const tools = last.tools || []
  const p = tools.findLastIndex((t) => t.name === 'preview_order' && t.ok === true)
  if (p === -1 || !tools[p].data) return false
  const exp = tools[p].data.expires_at
  if (exp && new Date(exp) <= now) return false
  return !tools.slice(p + 1).some((t) => t.name === 'place_order' && t.ok === true)
}

// Spend and order count in the calendar month of `now`, ignoring cancelled orders.
export function monthStats(orders, now = new Date()) {
  let spent = 0
  let count = 0
  for (const o of orders || []) {
    const d = new Date(o.placed_at)
    if (o.status === 'CANCELLED' || d.getFullYear() !== now.getFullYear() || d.getMonth() !== now.getMonth()) continue
    spent += o.total || 0
    count += 1
  }
  return { spent, count }
}

export function addressText(address) {
  return address?.address_text || address?.line1 || ''
}

export const SPICE = ['', '🌶', '🌶🌶', '🌶🌶🌶', '🌶🌶🌶🌶', '🌶🌶🌶🌶🌶']
const DISH_EMOJI = [
  [/biryani|pulao|rice/i, '🍛'], [/dosa|idli|uttapam|vada/i, '🥞'], [/noodle|chow|hakka|ramen/i, '🍜'],
  [/roll|wrap|kathi/i, '🌯'], [/salad|bowl/i, '🥗'], [/pizza/i, '🍕'], [/burger/i, '🍔'], [/paneer|tikka|kebab/i, '🍢'],
  [/fish|prawn|crab|seafood/i, '🐟'], [/chicken|mutton|egg/i, '🍗'], [/cake|brownie|jamun|halwa|kheer|ice/i, '🍰'],
  [/chaat|pani|puri|bhel/i, '🥙'], [/curry|dal|masala|korma/i, '🥘'],
]

export function dishEmoji(name) {
  return DISH_EMOJI.find(([re]) => re.test(name || ''))?.[1] || '🍽️'
}

export const STATUS_LABEL = {
  PLACED: 'Placed', ACCEPTED: 'Accepted', PREPARING: 'Preparing', OUT_FOR_DELIVERY: 'On the way', DELIVERED: 'Delivered', CANCELLED: 'Cancelled',
}

// ---- G3: live order status, pushed over SSE, also shown as a note in the chat ----
const FINAL = new Set(['DELIVERED', 'CANCELLED'])

export function trackingText(s) {
  const from = s.restaurant?.name ? ` from ${s.restaurant.name}` : ''
  const eta = s.eta_remaining_minutes ? `, about ${s.eta_remaining_minutes} min to go` : ''
  return {
    PLACED: `🧾 Order ${s.order_id}${from} placed${eta}.`,
    ACCEPTED: `✅ The restaurant accepted your order${eta}.`,
    PREPARING: `👩‍🍳 Your order${from} is being prepared${eta}.`,
    OUT_FOR_DELIVERY: `🛵 Your order is on the way${eta}.`,
    DELIVERED: `🎉 Your order${from} has been delivered. Enjoy!`,
    CANCELLED: `Order ${s.order_id} was cancelled.`,
  }[s.status] || `Order ${s.order_id}: ${s.status}`
}

// Add a status note when an order's status changes. An order first seen already finished (an old order shown
// on page load) adds nothing. The note goes before a reply that is still streaming, because streamed text is
// always written into the last message.
export function withStatus(messages, s) {
  const prev = messages.findLast((m) => m.role === 'status' && m.orderId === s.order_id)
  if (prev ? prev.status === s.status : FINAL.has(s.status)) return messages
  const note = { role: 'status', orderId: s.order_id, status: s.status, text: trackingText(s), tools: [] }
  const last = messages[messages.length - 1]
  return last?.streaming ? [...messages.slice(0, -1), note, last] : [...messages, note]
}
