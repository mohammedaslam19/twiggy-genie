const SPICE = ['', '🌶', '🌶🌶', '🌶🌶🌶', '🌶🌶🌶🌶', '🌶🌶🌶🌶🌶']

export default function CartPanel({ cart }) {
  const items = cart?.items || []
  return (
    <section className="card cart">
      <h3>🛒 Cart</h3>
      {items.length === 0 ? (
        <p className="muted">Empty. Genie fills this as you chat.</p>
      ) : (
        <>
          <div className="cart-rest">
            {cart.restaurant?.name}
            {cart.restaurant && !cart.restaurant.is_open && <span className="badge closed">closed</span>}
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
          <div className="cart-total">
            <span>Total</span><strong>₹{cart.total}</strong>
          </div>
          {cart.eta_minutes != null && <div className="muted">Arrives in about {cart.eta_minutes} min</div>}
          <p className="muted small">Genie shows a preview and waits for your “yes” before ordering.</p>
        </>
      )}
    </section>
  )
}
