import { useCallback, useEffect, useState } from 'react'
import { LogOut, MessageCircle, Plug, Receipt, ShoppingBag, User } from 'lucide-react'
import { api, getToken, setToken } from './api.js'
import Logo from './components/Logo.jsx'
import Auth from './pages/Auth.jsx'
import Chat from './pages/Chat.jsx'
import Orders from './pages/Orders.jsx'
import Profile from './pages/Profile.jsx'

const PAGES = [
  { key: 'chat', label: 'Ask Genie', short: 'Genie', icon: MessageCircle },
  { key: 'orders', label: 'Orders', short: 'Orders', icon: Receipt },
  { key: 'profile', label: 'Profile', short: 'Profile', icon: User },
  { key: 'mcp', label: 'MCP access', short: 'MCP', icon: Plug },
]

export default function App() {
  const [user, setUser] = useState(null)
  const [checking, setChecking] = useState(Boolean(getToken()))
  const [page, setPage] = useState('chat')
  const [orders, setOrders] = useState([])
  const [cart, setCart] = useState(null)

  useEffect(() => {
    if (!getToken()) return
    api('/api/profile')
      .then(setUser)
      .catch(() => setToken(null))
      .finally(() => setChecking(false))
  }, [])

  const loadOrders = useCallback(() => {
    api('/api/orders').then((r) => setOrders(r.orders)).catch(() => {})
  }, [])

  useEffect(() => { if (user) loadOrders() }, [user?.id, loadOrders]) // eslint-disable-line react-hooks/exhaustive-deps

  const signedIn = (token, profile) => {
    setToken(token)
    setUser(profile)
    setPage('chat')
  }
  const signOut = () => {
    setToken(null)
    setUser(null)
    setOrders([])
    setCart(null)
  }

  if (checking) return <div className="splash">Loading…</div>
  if (!user) return <Auth onSignedIn={signedIn} />

  const current = PAGES.find((p) => p.key === page)
  const cartCount = cart?.item_count ?? (cart?.items || []).reduce((n, i) => n + i.qty, 0)

  return (
    <div className="shell">
      <aside className="sidebar">
        <Logo />
        {PAGES.map(({ key, label, icon: Icon }) => (
          <button key={key} className={page === key ? 'nav-item active' : 'nav-item'} onClick={() => setPage(key)}>
            <Icon size={18} /> {label}
          </button>
        ))}
        <div className="sidebar-foot">
          <div className="who-name">{user.name || user.email}</div>
          <div className="tags">
            <span className={user.diet === 'nonveg' ? 'tag' : 'tag veg'}>{user.diet}</span>
            <span className="tag">{user.city}</span>
            {(user.allergens || []).map((a) => <span key={a} className="tag alg">no {a.replace('_', ' ')}</span>)}
          </div>
          <button className="link" onClick={signOut} style={{ alignSelf: 'flex-start' }}><LogOut size={15} /> Sign out</button>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <h1>{current.label}</h1>
          <div className="spacer" />
          <button className="cart-badge" onClick={() => setPage('chat')} title="Cart">
            <ShoppingBag size={16} /> {cartCount || 0}
          </button>
          <button className="icon only-mobile" onClick={signOut} title="Sign out"><LogOut size={18} /></button>
        </header>

        {/* Chat stays mounted so switching pages never loses the conversation in progress. */}
        <div className={page === 'chat' ? 'page' : 'page hidden'}>
          <Chat user={user} orders={orders} onOrdersChanged={loadOrders} onCart={setCart} onSeeOrders={() => setPage('orders')} />
        </div>
        {page === 'orders' && <div className="page"><Orders orders={orders} onChanged={loadOrders} /></div>}
        {page === 'profile' && <div className="page"><Profile user={user} onSaved={setUser} section="profile" /></div>}
        {page === 'mcp' && <div className="page"><Profile user={user} onSaved={setUser} section="mcp" /></div>}
      </div>

      <nav className="tabbar">
        {PAGES.map(({ key, short, icon: Icon }) => (
          <button key={key} className={page === key ? 'active' : ''} onClick={() => setPage(key)}>
            <Icon size={20} /> {short}
          </button>
        ))}
      </nav>
    </div>
  )
}
