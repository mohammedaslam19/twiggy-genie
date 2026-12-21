// Talks to the Twiggy REST API. The session token lives in localStorage.
const TOKEN_KEY = 'twiggy_token'

export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const setToken = (t) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY))

export class ApiError extends Error {
  constructor(status, body) {
    super(body?.message || `Request failed (HTTP ${status})`)
    this.status = status
    this.code = body?.error_code
    this.hint = body?.hint
  }
}

function headers(json) {
  const h = {}
  if (json) h['content-type'] = 'application/json'
  const t = getToken()
  if (t) h.authorization = `Bearer ${t}`
  return h
}

export async function api(path, { method = 'GET', body } = {}) {
  const res = await fetch(path, {
    method,
    headers: headers(body !== undefined),
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  const data = await res.json().catch(() => null)
  if (!res.ok) throw new ApiError(res.status, data)
  return data
}

// POST /api/chat answers with Server-Sent Events. EventSource only does GET, so read the stream by hand.
// Each event's data is JSON with a "type" field; onEvent gets that object.
export async function streamChat(body, onEvent, signal) {
  const res = await fetch('/api/chat', { method: 'POST', headers: headers(true), body: JSON.stringify(body), signal })
  if (!res.ok) throw new ApiError(res.status, await res.json().catch(() => null))
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let cut
    while ((cut = buffer.search(/\r?\n\r?\n/)) !== -1) {
      const block = buffer.slice(0, cut)
      buffer = buffer.slice(cut).replace(/^\r?\n\r?\n/, '')
      const data = block.split(/\r?\n/).filter((l) => l.startsWith('data:')).map((l) => l.slice(5).trimStart()).join('\n')
      if (data) onEvent(JSON.parse(data))
    }
  }
}

export const DIETS = ['veg', 'jain', 'eggetarian', 'nonveg']
export const ALLERGENS = ['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish']
export const CITIES = ['Bengaluru', 'Mumbai', 'Delhi', 'Hyderabad', 'Chennai', 'Pune']
export const ORDER_STEPS = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED']
