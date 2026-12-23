import { useState } from 'react'
import { ALLERGENS, CITIES, DIETS, api } from '../api.js'
import { Eye, Plug, ShieldCheck } from 'lucide-react'
import Logo from '../components/Logo.jsx'
import AllergenPicker from '../components/AllergenPicker.jsx'

export default function Auth({ onSignedIn }) {
  const [mode, setMode] = useState('login')
  const [form, setForm] = useState({
    email: '', password: '', name: '', city: 'Bengaluru', diet: 'veg', allergens: [], default_budget: 500, address_text: '',
  })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  async function submit(e) {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      const body = mode === 'login'
        ? { email: form.email, password: form.password }
        : { ...form, default_budget: Number(form.default_budget) || 500, address_text: form.address_text || null }
      const res = await api(`/api/auth/${mode}`, { method: 'POST', body })
      onSignedIn(res.token, res.user)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth">
      <section className="auth-hero">
        <Logo />
        <div>
          <h1>Tell Genie what you’re craving. It handles the rest.</h1>
          <ul>
            <li><ShieldCheck /> Respects your diet and allergies, checked in code</li>
            <li><Eye /> Always shows you a preview before it orders</li>
            <li><Plug /> Also works inside Claude, Cursor and other AI apps (MCP)</li>
          </ul>
        </div>
        <div className="auth-emoji">🍛 🥗 🌯 🍜 🥞</div>
      </section>
      <div className="auth-side">
      <form className="card auth-card" onSubmit={submit}>
        <h2>{mode === 'login' ? 'Welcome back' : 'Create your account'}</h2>
        <p className="muted">{mode === 'login' ? 'Log in to keep ordering with Genie.' : 'Tell us how you eat; Genie will never break it.'}</p>
        <div className="seg">
          <button type="button" className={mode === 'login' ? 'on' : ''} onClick={() => setMode('login')}>Log in</button>
          <button type="button" className={mode === 'signup' ? 'on' : ''} onClick={() => setMode('signup')}>Sign up</button>
        </div>
        {mode === 'signup' && (
          <label>Name<input value={form.name} onChange={set('name')} /></label>
        )}
        <label>Email<input type="email" required value={form.email} onChange={set('email')} /></label>
        <label>Password<input type="password" required minLength={8} value={form.password} onChange={set('password')} /></label>
        {mode === 'signup' && (
          <>
            <div className="row2">
              <label>City
                <select value={form.city} onChange={set('city')}>{CITIES.map((c) => <option key={c}>{c}</option>)}</select>
              </label>
              <label>Diet
                <select value={form.diet} onChange={set('diet')}>{DIETS.map((d) => <option key={d}>{d}</option>)}</select>
              </label>
            </div>
            <AllergenPicker options={ALLERGENS} value={form.allergens} onChange={(allergens) => setForm({ ...form, allergens })} />
            <div className="row2">
              <label>Usual budget (₹)<input type="number" min="50" value={form.default_budget} onChange={set('default_budget')} /></label>
              <label>Address<input placeholder="optional" value={form.address_text} onChange={set('address_text')} /></label>
            </div>
          </>
        )}
        {error && <div className="error">{error}</div>}
        <button className="primary block" disabled={busy}>{busy ? 'Please wait…' : mode === 'login' ? 'Log in' : 'Create account'}</button>
      </form>
      </div>
    </div>
  )
}
