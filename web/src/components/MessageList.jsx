import { useEffect, useRef } from 'react'
import ToolTrace from './ToolTrace.jsx'

// Minimal formatting for model text: **bold** only; everything else stays plain text (no HTML injection).
function Formatted({ text }) {
  return text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') ? <strong key={i}>{part.slice(2, -2)}</strong> : part,
  )
}

export default function MessageList({ messages }) {
  const end = useRef(null)
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages])

  return (
    <div className="messages">
      {messages.map((m, i) => (
        <div key={i} className={`msg ${m.role}`}>
          {m.role === 'assistant' && m.tools.length > 0 && <ToolTrace tools={m.tools} />}
          {m.text && <div className="bubble"><Formatted text={m.text} /></div>}
          {m.streaming && !m.text && <div className="bubble typing"><span /><span /><span /></div>}
          {m.error && <div className="error">{m.error}</div>}
        </div>
      ))}
      <div ref={end} />
    </div>
  )
}
