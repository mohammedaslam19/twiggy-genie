import { useEffect, useState } from 'react'
import { Bike } from 'lucide-react'
import { ORDER_STEPS, getToken } from '../api.js'

const LABEL = { PLACED: 'Placed', ACCEPTED: 'Accepted', PREPARING: 'Preparing', OUT_FOR_DELIVERY: 'On the way', DELIVERED: 'Delivered' }

// G3: live tracking pushed by the server over SSE (EventSource cannot send headers, so the token rides in the URL).
export default function OrderTracker({ orderId, onFinal, onStatus }) {
  const [snap, setSnap] = useState(null)
  const [lost, setLost] = useState(false)

  useEffect(() => {
    const es = new EventSource(`/api/orders/${orderId}/events?token=${encodeURIComponent(getToken())}`)
    es.addEventListener('status', (e) => {
      const s = JSON.parse(e.data)
      setSnap(s)
      setLost(false)
      onStatus?.(s)
      if (s.status === 'DELIVERED' || s.status === 'CANCELLED') {
        es.close()
        onFinal?.()
      }
    })
    es.onerror = () => setLost(true)
    return () => es.close()
  }, [orderId]) // eslint-disable-line react-hooks/exhaustive-deps

  const current = snap ? ORDER_STEPS.indexOf(snap.status) : -1
  return (
    <section className="card tracker">
      <h3><Bike size={17} /> Live tracking <small className="muted" style={{ fontWeight: 500 }}>{orderId}</small></h3>
      {snap?.restaurant && <div className="muted">{snap.restaurant.name} · ₹{snap.total}</div>}
      {snap?.status === 'CANCELLED' ? (
        <div className="badge closed">Cancelled</div>
      ) : (
        <ol className="steps">
          {ORDER_STEPS.map((step, i) => (
            <li key={step} className={i < current ? 'done' : i === current ? 'now' : ''}>
              <span className="pip" />{LABEL[step]}
            </li>
          ))}
        </ol>
      )}
      {snap && snap.status !== 'DELIVERED' && snap.status !== 'CANCELLED' && (
        <div className="muted">About {snap.eta_remaining_minutes} min to go</div>
      )}
      {!snap && <div className="muted">Connecting…</div>}
      {lost && snap?.status !== 'DELIVERED' && <div className="muted small">Reconnecting…</div>}
    </section>
  )
}
