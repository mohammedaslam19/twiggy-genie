import { useCallback, useEffect, useRef, useState } from 'react'
import { api, streamChat } from '../api.js'
import CartPanel from '../components/CartPanel.jsx'
import ConversationList from '../components/ConversationList.jsx'
import MessageList from '../components/MessageList.jsx'
import OrderHistory from '../components/OrderHistory.jsx'
import OrderTracker from '../components/OrderTracker.jsx'
import VoiceButton, { speak } from '../components/VoiceButton.jsx'

const SUGGESTIONS = [
  'Something spicy under ₹300 that arrives in 30 minutes',
  'Order my usual',
  'Kuch halka sa khana hai, budget 250',
  'Biryani for 3 people under ₹900',
]

// Saved messages come back as user / model / tool rows; fold each turn's rows into one assistant bubble.
function fromHistory(rows) {
  const out = []
  for (const m of rows) {
    if (m.role === 'user') {
      out.push({ role: 'user', text: m.text })
      continue
    }
    let last = out[out.length - 1]
    if (!last || last.role !== 'assistant') {
      last = { role: 'assistant', text: '', tools: [] }
      out.push(last)
    }
    if (m.role === 'model') {
      last.text += m.text
      last.tools.push(...m.tool_calls.map((c) => ({ name: c.name, args: c.args, ok: null })))
    } else {
      for (const r of m.tool_results) {
        const t = last.tools.find((x) => x.name === r.name && x.ok === null)
        if (t) t.ok = r.ok
      }
    }
  }
  return out
}

export default function Chat({ user }) {
  const [conversations, setConversations] = useState([])
  const [conversationId, setConversationId] = useState(null)
  const [messages, setMessages] = useState([])
  const [cart, setCart] = useState(null)
  const [orderId, setOrderId] = useState(null)
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [stats, setStats] = useState(null)
  const [speakOn, setSpeakOn] = useState(false)
  const [orders, setOrders] = useState([])
  const abortRef = useRef(null)
  const convKey = `twiggy_conv_${user.id}`

  const loadOrders = useCallback(() => {
    api('/api/orders').then((r) => setOrders(r.orders)).catch(() => {})
  }, [])

  const loadConversations = useCallback(() => {
    api('/api/conversations').then((r) => setConversations(r.conversations)).catch(() => {})
  }, [])

  useEffect(() => {
    loadConversations()
    api('/api/cart').then(setCart).catch(() => {})
    api('/api/orders')
      .then((r) => {
        setOrders(r.orders)
        const active = r.orders.find((o) => !['DELIVERED', 'CANCELLED'].includes(o.status))
        if (active) setOrderId(active.order_id)
      })
      .catch(() => {})
    // Reopen the conversation that was open before a page reload.
    const saved = localStorage.getItem(convKey)
    if (saved) {
      api(`/api/conversations/${saved}/messages`)
        .then((r) => { setConversationId(saved); setMessages(fromHistory(r.messages)) })
        .catch(() => localStorage.removeItem(convKey))
    }
  }, [loadConversations, convKey])

  useEffect(() => {
    if (conversationId) localStorage.setItem(convKey, conversationId)
    else localStorage.removeItem(convKey)
  }, [conversationId, convKey])

  async function openConversation(id) {
    if (busy) return
    setConversationId(id)
    setStats(null)
    if (!id) {
      setMessages([])
      return
    }
    const r = await api(`/api/conversations/${id}/messages`)
    setMessages(fromHistory(r.messages))
  }

  // Apply one streamed event to the assistant bubble that is being written (always the last message).
  function patchLast(fn) {
    setMessages((ms) => {
      const copy = ms.slice()
      const last = { ...copy[copy.length - 1], tools: [...copy[copy.length - 1].tools] }
      fn(last)
      copy[copy.length - 1] = last
      return copy
    })
  }

  async function send(text) {
    text = text.trim()
    if (!text || busy) return
    setInput('')
    setBusy(true)
    setStats(null)
    setMessages((ms) => [...ms, { role: 'user', text }, { role: 'assistant', text: '', tools: [], streaming: true }])
    let reply = ''
    const controller = new AbortController()
    abortRef.current = controller
    try {
      await streamChat({ message: text, conversation_id: conversationId }, (ev) => {
        switch (ev.type) {
          case 'conversation':
            setConversationId(ev.id)
            break
          case 'text_delta':
            reply += ev.text
            patchLast((m) => { m.text += ev.text })
            break
          case 'tool_call':
            patchLast((m) => { m.tools.push({ name: ev.name, args: ev.args, ok: null }) })
            break
          case 'tool_result':
            patchLast((m) => {
              const i = m.tools.findLastIndex((t) => t.name === ev.name && t.ok === null)
              if (i !== -1) m.tools[i] = { ...m.tools[i], ok: ev.ok, data: ev.data, error: ev.error }
            })
            if (ev.ok && ev.name === 'cancel_order') loadOrders()
            break
          case 'cart':
            setCart(ev.cart)
            break
          case 'order':
            setOrderId(ev.order_id)
            loadOrders()
            break
          case 'error':
            patchLast((m) => { m.error = ev.message })
            break
          case 'usage':
            setStats((s) => ({ ...s, usage: ev }))
            break
          case 'done':
            setStats((s) => ({ ...s, latency_ms: ev.latency_ms, tool_calls: ev.tool_calls }))
            break
          default:
        }
      }, controller.signal)
    } catch (err) {
      if (err.name !== 'AbortError') patchLast((m) => { m.error = err.hint ? `${err.message} ${err.hint}` : err.message })
    } finally {
      patchLast((m) => { m.streaming = false })
      setBusy(false)
      abortRef.current = null
      loadConversations()
      if (speakOn && reply) speak(reply)
    }
  }

  return (
    <div className="chat-layout">
      <ConversationList items={conversations} activeId={conversationId} onOpen={openConversation} />

      <main className="chat-main">
        {messages.length === 0 ? (
          <div className="empty">
            <h2>Hi {user.name || 'there'}! What are you in the mood for?</h2>
            <p className="muted">I’ll stick to <b>{user.diet}</b>{user.allergens?.length ? <> and avoid <b>{user.allergens.join(', ')}</b></> : null}, and I’ll always show you a preview before ordering.</p>
            <div className="suggestions">
              {SUGGESTIONS.map((s) => <button key={s} className="chip" onClick={() => send(s)}>{s}</button>)}
            </div>
          </div>
        ) : (
          <MessageList messages={messages} />
        )}

        {stats && (
          <div className="stats">
            {stats.tool_calls ?? 0} tool calls · {((stats.latency_ms || 0) / 1000).toFixed(1)} s
            {stats.usage ? ` · ${stats.usage.input_tokens ?? 0} in / ${stats.usage.output_tokens ?? 0} out tokens` : ''}
          </div>
        )}

        <form className="composer" onSubmit={(e) => { e.preventDefault(); send(input) }}>
          <VoiceButton onText={setInput} speakOn={speakOn} onToggleSpeak={() => setSpeakOn(!speakOn)} />
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={busy ? 'Genie is working…' : 'Ask Genie… (e.g. “make it two”, “yes”)'}
            disabled={busy}
            autoFocus
          />
          {busy
            ? <button type="button" onClick={() => abortRef.current?.abort()}>Stop</button>
            : <button className="primary" disabled={!input.trim()}>Send</button>}
        </form>
      </main>

      <aside className="side">
        <CartPanel cart={cart} />
        {orderId && <OrderTracker orderId={orderId} key={orderId} onFinal={loadOrders} />}
        <OrderHistory orders={orders} activeId={orderId} onSelect={setOrderId} />
      </aside>
    </div>
  )
}
