import { useState } from 'react'
import { ALLERGENS, CITIES, DIETS, api } from '../api.js'
import AllergenPicker from '../components/AllergenPicker.jsx'

function Snippet({ title, text }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="snippet">
      <div className="snippet-head">
        <strong>{title}</strong>
        <button className="small" onClick={() => navigator.clipboard.writeText(text).then(() => setCopied(true))}>
          {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre>{text}</pre>
    </div>
  )
}

export default function Profile({ user, onSaved }) {
  const [form, setForm] = useState({
    name: user.name || '', city: user.city, diet: user.diet, allergens: user.allergens || [],
    default_budget: user.default_budget, address_text: user.address_text || '',
  })
  const [msg, setMsg] = useState('')
  const [token, setTokenValue] = useState('')
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })
  const mcpUrl = `${window.location.origin}/mcp`

  async function save(e) {
    e.preventDefault()
    try {
      const saved = await api('/api/profile', { method: 'PUT', body: { ...form, default_budget: Number(form.default_budget) } })
      onSaved(saved)
      setMsg('Saved.')
    } catch (err) {
      setMsg(err.message)
    }
  }

  async function newToken() {
    const res = await api('/api/profile/mcp-token', { method: 'POST' })
    setTokenValue(res.token)
  }

  const shown = token || '<click "Get MCP token">'
  const claudeDesktop = JSON.stringify({
    mcpServers: {
      twiggy: {
        command: 'npx',
        args: ['-y', 'mcp-remote', mcpUrl, '--header', 'Authorization:${TWIGGY_AUTH}'],
        env: { TWIGGY_AUTH: `Bearer ${shown}` },
      },
    },
  }, null, 2)
  const cursor = JSON.stringify({
    mcpServers: { twiggy: { url: mcpUrl, headers: { Authorization: `Bearer ${shown}` } } },
  }, null, 2)

  return (
    <div className="profile">
      <form className="card" onSubmit={save}>
        <h2>Your food profile</h2>
        <p className="muted">Every search and every cart addition is checked against this, in code, whichever assistant you use.</p>
        <label>Name<input value={form.name} onChange={set('name')} /></label>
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
          <label>Address<input value={form.address_text} onChange={set('address_text')} /></label>
        </div>
        {user.warnings?.map((w) => <div className="warn" key={w}>{w}</div>)}
        <button className="primary">Save</button>
        {msg && <span className="muted"> {msg}</span>}
      </form>

      <div className="card">
        <h2>Use Twiggy from any AI assistant</h2>
        <p className="muted">
          Twiggy is an MCP server at <code>{mcpUrl}</code>. Create a token, then paste one of these into your assistant’s MCP config.
          The token acts as you: same profile, same cart, same guardrails.
        </p>
        <button className="primary" onClick={newToken}>Get MCP token</button>
        {token && <div className="token"><code>{token}</code></div>}
        <Snippet title="Claude Desktop (claude_desktop_config.json)" text={claudeDesktop} />
        <Snippet title="Cursor (.cursor/mcp.json)" text={cursor} />
      </div>
    </div>
  )
}
