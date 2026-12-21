import { useEffect, useState } from 'react'
import { api, getToken, setToken } from './api.js'
import Auth from './pages/Auth.jsx'
import Chat from './pages/Chat.jsx'
import Profile from './pages/Profile.jsx'

export default function App() {
  const [user, setUser] = useState(null)
  const [checking, setChecking] = useState(Boolean(getToken()))
  const [page, setPage] = useState('chat')

  useEffect(() => {
    if (!getToken()) return
    api('/api/profile')
      .then(setUser)
      .catch(() => setToken(null))
      .finally(() => setChecking(false))
  }, [])

  const signedIn = (token, profile) => {
    setToken(token)
    setUser(profile)
  }
  const signOut = () => {
    setToken(null)
    setUser(null)
  }

  if (checking) return <div className="splash">Loading…</div>
  if (!user) return <Auth onSignedIn={signedIn} />

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">🧞 Twiggy <span>Genie</span></div>
        <nav>
          <button className={page === 'chat' ? 'tab active' : 'tab'} onClick={() => setPage('chat')}>Chat</button>
          <button className={page === 'profile' ? 'tab active' : 'tab'} onClick={() => setPage('profile')}>Profile &amp; MCP</button>
        </nav>
        <div className="who">
          {user.name || user.email} · {user.diet} · {user.city}
          <button className="link" onClick={signOut}>Sign out</button>
        </div>
      </header>
      {/* Both pages stay mounted so switching tabs never loses the chat in progress. */}
      <div className={page === 'chat' ? 'page' : 'page hidden'}><Chat user={user} /></div>
      {page === 'profile' && <div className="page"><Profile user={user} onSaved={setUser} /></div>}
    </div>
  )
}
