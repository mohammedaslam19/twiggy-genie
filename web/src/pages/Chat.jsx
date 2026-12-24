import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowUp, MessagesSquare, Square, Wallet } from 'lucide-react'
import { api, streamChat } from '../api.js'
import CartPanel from '../components/CartPanel.jsx'
import CategoryRow from '../components/CategoryRow.jsx'
import ConversationList from '../components/ConversationList.jsx'
import MessageList from '../components/MessageList.jsx'
import OrderHistory from '../components/OrderHistory.jsx'
import OrderTracker from '../components/OrderTracker.jsx'
import VoiceButton from '../components/VoiceButton.jsx'
import { speak, stopSpeaking } from '../lib/speech.js'
import { awaitingYes, monthStats, withStatus } from '../lib/view.js'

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

export default function Chat({ user, orders, onOrdersChanged, onCart, onSeeOrders }) {
  const [conversations, setConversations] = useState([])
  const [conversationId, setConversationId] = useState(null)
  const [messages, setMessages] = useState([])
  const [cart, setCartState] = useState(null)
  const [orderId, setOrderId] = useState(null)
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [stats, setStats] = useState(null)
  const [speakOn, setSpeakOn] = useState(false)
  const [convsOpen, setConvsOpen] = useState(false)
  const abortRef = useRef(null)
  const inputRef = useRef(null)
  const convKey = `twiggy_conv_${user.id}`
  const loadOrders = onOrdersChanged

  const setCart = useCallback((c) => { setCartState(c); onCart?.(c) }, [onCart])

  // Track the order the user picked, else one that is still on its way.
  const trackedId = orderId || orders.find((o) => !['DELIVERED', 'CANCELLED'].includes(o.status))?.order_id || null

  const loadConversations = useCallback(() => {
    api('/api/conversations').then((r) => setConversations(r.conversations)).catch(() => {})
  }, [])

  useEffect(() => {
    loadConversations()
    api('/api/cart').then(setCart).catch(() => {})
    // Reopen the conversation that was open before a page reload.
    const saved = localStorage.getItem(convKey)
    if (saved) {
      api(`/api/conversations/${saved}/messages`)
        .then((r) => { setConversationId(saved); setMessages(fromHistory(r.messages)) })
        .catch(() => localStorage.removeItem(convKey))
    }
  }, [loadConversations, convKey, setCart])

  useEffect(() => {
    if (conversationId) localStorage.setItem(convKey, conversationId)
    else localStorage.removeItem(convKey)
  }, [conversationId, convKey])

  async function openConversation(id) {
    if (busy) return
    setConvsOpen(false)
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

  // Turning sound on reads the latest reply right away (the click is the user gesture browsers require);
  // turning it off stops any speech in progress.
  function toggleSpeak() {
    if (speakOn) {
      stopSpeaking()
      setSpeakOn(false)
      return
    }
    setSpeakOn(true)
    const last = messages.findLast((m) => m.role === 'assistant' && m.text && !m.streaming)
    speak(last ? last.text : 'Sound is on. I will read my replies aloud.')
  }

  const month = monthStats(orders)
  const showQuick = !busy && awaitingYes(messages)

  return (
    <div className="chat-layout">
      <ConversationList items={conversations} activeId={conversationId} onOpen={openConversation} open={convsOpen} />

      <main className="chat-main">
        <div className="chat-scroll" onClick={() => convsOpen && setConvsOpen(false)}>
          <button className="small only-narrow" onClick={(e) => { e.stopPropagation(); setConvsOpen(true) }} style={{ marginBottom: 12 }}>
            <MessagesSquare size={15} /> Chats
          </button>
          {messages.length === 0 ? (
            <div className="empty">
              <h2>Hi {user.name || 'there'}, what are you craving?</h2>
              <p className="muted">
                I’ll stick to <b>{user.diet}</b> food in {user.city}
                {user.allergens?.length ? <> and avoid <b>{user.allergens.map((a) => a.replace('_', ' ')).join(', ')}</b></> : null}
                , and I’ll always show you a preview before ordering.
              </p>
              <CategoryRow onPick={send} disabled={busy} />
              <div className="section-label">Or try</div>
              <div className="suggestions">
                {SUGGESTIONS.map((s) => <button key={s} className="chip" onClick={() => send(s)}>{s}</button>)}
              </div>
            </div>
          ) : (
            <MessageList
              messages={messages}
              cart={cart}
              footer={showQuick && (
                <div className="quick">
                  <button className="dark" onClick={() => send('yes')}>Yes, place it</button>
                  <button onClick={() => inputRef.current?.focus()}>Change something</button>
                </div>
              )}
            />
          )}
        </div>

        {stats && (
          <div className="stats">
            {stats.tool_calls ?? 0} tool calls · {((stats.latency_ms || 0) / 1000).toFixed(1)} s
            {stats.usage ? ` · ${stats.usage.input_tokens ?? 0} in / ${stats.usage.output_tokens ?? 0} out tokens` : ''}
          </div>
        )}

        <div className="composer-wrap">
          <form className="composer" onSubmit={(e) => { e.preventDefault(); send(input) }}>
            <VoiceButton onText={setInput} speakOn={speakOn} onToggleSpeak={toggleSpeak} />
            <input
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={busy ? 'Genie is working…' : 'Ask Genie… (e.g. “make it two”, “yes”)'}
              disabled={busy}
              autoFocus
            />
            {busy
              ? <button type="button" className="dark send" onClick={() => abortRef.current?.abort()} title="Stop"><Square size={14} fill="currentColor" /></button>
              : <button className="primary send" disabled={!input.trim()} title="Send"><ArrowUp size={18} /></button>}
          </form>
        </div>
      </main>

      <aside className="rail">
        <section className="card stat-card">
          <div className="k"><Wallet size={14} /> This month</div>
          {month.count
            ? <><div className="v">₹{month.spent.toLocaleString('en-IN')}</div><div className="muted small">from {month.count} order{month.count === 1 ? '' : 's'}</div></>
            : <div className="muted" style={{ marginTop: 4 }}>No orders yet this month</div>}
        </section>
        <CartPanel cart={cart} />
        {trackedId && <OrderTracker orderId={trackedId} key={trackedId} onFinal={() => { setOrderId(trackedId); loadOrders() }}
          onStatus={(s) => setMessages((ms) => withStatus(ms, s))} />}
        <OrderHistory orders={orders} activeId={trackedId} onSelect={setOrderId} limit={3} onSeeAll={onSeeOrders} title="Recent orders" />
      </aside>
    </div>
  )
}
