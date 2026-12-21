import { useState } from 'react'
import { ALLERGENS, CITIES, DIETS, api } from '../api.js'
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
      <form className="card auth-card" onSubmit={submit}>
        <h1>🧞 Twiggy Genie</h1>
        <p className="muted">Order food by chatting. Genie respects your diet and allergies and always shows a preview before it orders.</p>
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
        <button className="primary" disabled={busy}>{busy ? '…' : mode === 'login' ? 'Log in' : 'Create account'}</button>
      </form>
    </div>
  )
}
