import { useState } from 'react'
import { Bike, Package, Wallet } from 'lucide-react'
import OrderHistory from '../components/OrderHistory.jsx'
import OrderTracker from '../components/OrderTracker.jsx'
import { STATUS_LABEL, monthStats } from '../lib/view.js'

const isActive = (o) => !['DELIVERED', 'CANCELLED'].includes(o.status)

export default function Orders({ orders, onChanged }) {
  const active = orders.find(isActive)
  const [selected, setSelected] = useState(active?.order_id || orders[0]?.order_id || null)
  const month = monthStats(orders)

  if (orders.length === 0) {
    return (
      <div className="page-pad">
        <section className="card"><div className="empty-box"><div className="big">🧾</div>
          No orders yet. Ask Genie for something tasty and your orders will show up here, with live tracking.
        </div></section>
      </div>
    )
  }

  return (
    <div className="page-pad">
      <p className="page-intro">Every order you placed through Genie or an MCP client. Click one to follow it live.</p>
      <div className="stat-grid">
        <section className="card stat-card">
          <div className="k"><Wallet size={14} /> Spent this month</div>
          <div className="v">₹{month.spent.toLocaleString('en-IN')}</div>
          <div className="muted small">{month.count} order{month.count === 1 ? '' : 's'}</div>
        </section>
        <section className="card stat-card">
          <div className="k"><Package size={14} /> All orders</div>
          <div className="v">{orders.length}</div>
          <div className="muted small">{orders.filter((o) => o.status === 'DELIVERED').length} delivered</div>
        </section>
        <section className="card stat-card">
          <div className="k"><Bike size={14} /> On the way</div>
          <div className="v">{active ? STATUS_LABEL[active.status] : 'None'}</div>
          <div className="muted small">{active ? `${active.restaurant?.name} · ₹${active.total}` : 'Nothing in progress'}</div>
        </section>
      </div>
      <div className="orders-grid">
        <OrderHistory orders={orders} activeId={selected} onSelect={setSelected} />
        {selected
          ? <OrderTracker orderId={selected} key={selected} onFinal={onChanged} />
          : <section className="card"><div className="empty-box">Pick an order to track it.</div></section>}
      </div>
    </div>
  )
}
