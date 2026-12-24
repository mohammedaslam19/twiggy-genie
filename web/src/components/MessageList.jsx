import { useEffect, useRef } from 'react'
import { TriangleAlert } from 'lucide-react'
import { previewFrom } from '../lib/view.js'
import PreviewCard from './PreviewCard.jsx'
import ToolTrace from './ToolTrace.jsx'

// Minimal formatting for model text: **bold** only; everything else stays plain text (no HTML injection).
function Formatted({ text }) {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') ? <strong key={i}>{part.slice(2, -2)}</strong> : part,
  )
}

export default function MessageList({ messages, cart, footer }) {
  const end = useRef(null)
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }) }, [messages])

  return (
    <div className="messages">
      {messages.map((m, i) => {
        if (m.role === 'status') return <div key={i} className="status-note" role="status">{m.text}</div>
        const preview = m.role === 'assistant' ? previewFrom(m.tools) : null
        return (
          <div key={i} className={`msg ${m.role}`}>
            {m.role === 'assistant' && m.tools.length > 0 && <ToolTrace tools={m.tools} />}
            {m.text && <div className="bubble"><Formatted text={m.text} /></div>}
            {preview && <PreviewCard preview={preview} cart={cart} />}
            {m.streaming && !m.text && <div className="bubble typing"><span /><span /><span /></div>}
            {m.error && <div className="error"><TriangleAlert size={16} /> <span>{m.error}</span></div>}
          </div>
        )
      })}
      {footer}
      <div ref={end} className="end-marker" />
    </div>
  )
}
