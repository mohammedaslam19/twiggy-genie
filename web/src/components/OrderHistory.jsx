const LABEL = { PLACED: 'Placed', ACCEPTED: 'Accepted', PREPARING: 'Preparing', OUT_FOR_DELIVERY: 'On the way', DELIVERED: 'Delivered', CANCELLED: 'Cancelled' }

const when = (iso) => new Date(iso).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

// Past and current orders; clicking one opens its live tracker above.
export default function OrderHistory({ orders, activeId, onSelect }) {
  return (
    <section className="card history">
      <h3>🧾 Your orders</h3>
      {orders.length === 0 ? (
        <p className="muted">No orders yet.</p>
      ) : (
        <ul>
          {orders.map((o) => (
            <li key={o.order_id}>
              <button className={o.order_id === activeId ? 'order-row active' : 'order-row'} onClick={() => onSelect(o.order_id)}>
                <span className="order-main">
                  <strong>{o.restaurant?.name}</strong>
                  <small>{(o.items || []).map((i) => `${i.qty} × ${i.name}`).join(', ')}</small>
                  <small className="muted">{when(o.placed_at)} · {o.order_id}</small>
                </span>
                <span className="order-side">
                  <span>₹{o.total}</span>
                  <span className={`status s-${o.status}`}>{LABEL[o.status] || o.status}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
