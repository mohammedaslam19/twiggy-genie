import { ShieldCheck, ShoppingBag } from 'lucide-react'
import { SPICE } from '../lib/view.js'

export default function CartPanel({ cart }) {
  const items = cart?.items || []
  return (
    <section className="card cart">
      <h3><ShoppingBag size={17} /> Your cart</h3>
      {items.length === 0 ? (
        <div className="empty-box"><div className="big">🛒</div>Empty. Genie fills this as you chat.</div>
      ) : (
        <>
          <div className="cart-rest">
            {cart.restaurant?.name}
            {cart.restaurant && cart.restaurant.is_open === false && <span className="badge closed">closed</span>}
          </div>
          <ul>
            {items.map((i) => (
              <li key={i.dish_id}>
                <span className={`vt ${i.veg_type}`} title={i.veg_type} />
                <span className="name">{i.qty} × {i.name} <small>{SPICE[i.spice_level] || ''}</small></span>
                <span className="amt">₹{i.line_total}</span>
              </li>
            ))}
          </ul>
          <div className="cart-total"><span className="muted">Total</span><strong>₹{cart.total}</strong></div>
          {cart.eta_minutes != null && <div className="muted small">Arrives in about {cart.eta_minutes} min</div>}
        </>
      )}
      <div className="cart-note"><ShieldCheck size={14} /> Genie shows a preview and waits for your “yes” before ordering.</div>
    </section>
  )
}
