export default function ConversationList({ items, activeId, onOpen }) {
  return (
    <aside className="convs">
      <button className="primary new" onClick={() => onOpen(null)}>+ New chat</button>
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
