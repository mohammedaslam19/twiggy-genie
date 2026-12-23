import { Plus } from 'lucide-react'

export default function ConversationList({ items, activeId, onOpen, open }) {
  return (
    <aside className={open ? 'convs open' : 'convs'}>
      <button className="dark new" onClick={() => onOpen(null)}><Plus size={16} /> New chat</button>
      {items.length > 0 && <div className="convs-label">Recent chats</div>}
      <ul>
        {items.map((c) => (
          <li key={c.id}>
            <button className={c.id === activeId ? 'conv active' : 'conv'} onClick={() => onOpen(c.id)} title={c.title}>
              {c.title || 'Untitled chat'}
            </button>
          </li>
        ))}
      </ul>
    </aside>
  )
}
