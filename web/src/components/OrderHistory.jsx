import { Receipt } from 'lucide-react'
import { STATUS_LABEL } from '../lib/view.js'

const when = (iso) => new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

// Past and current orders; clicking one opens its live tracker. `limit` shows only the newest few.
export default function OrderHistory({ orders, activeId, onSelect, limit, onSeeAll, title = 'Your orders' }) {
  const shown = limit ? orders.slice(0, limit) : orders
  return (
    <section className="card history">
      <div className="card-head">
        <h3><Receipt size={17} /> {title}</h3>
        {onSeeAll && orders.length > 0 && <button className="link small" onClick={onSeeAll}>See all</button>}
      </div>
      {orders.length === 0 ? (
        <div className="empty-box"><div className="big">🧾</div>No orders yet. Ask Genie for something tasty.</div>
      ) : (
        <ul>
          {shown.map((o) => (
            <li key={o.order_id}>
              <button className={o.order_id === activeId ? 'order-row active' : 'order-row'} onClick={() => onSelect(o.order_id)}>
                <span className="order-main">
                  <strong>{o.restaurant?.name}</strong>
                  <small>{(o.items || []).map((i) => `${i.qty} × ${i.name}`).join(', ')}</small>
                  <small className="muted">{when(o.placed_at)} · {o.order_id}</small>
                </span>
                <span className="order-side">
                  <span>₹{o.total}</span>
                  <span className={`status s-${o.status}`}>{STATUS_LABEL[o.status] || o.status}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
