import { useState } from 'react'
import { Copy, KeyRound, ShieldCheck } from 'lucide-react'
import { ALLERGENS, CITIES, DIETS, api } from '../api.js'
import AllergenPicker from '../components/AllergenPicker.jsx'

function Snippet({ title, text }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="snippet">
      <div className="snippet-head">
        <strong>{title}</strong>
        <button className="small" onClick={() => navigator.clipboard.writeText(text).then(() => setCopied(true))}>
          <Copy size={13} /> {copied ? 'Copied' : 'Copy'}
        </button>
      </div>
      <pre>{text}</pre>
    </div>
  )
}

export default function Profile({ user, onSaved, section = 'profile' }) {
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

  if (section === 'mcp') {
    return (
      <div className="page-pad">
        <p className="page-intro">
          Twiggy is an MCP server. Connect it to Claude Desktop, Cursor or any MCP client and order from there,
          with the same profile, cart and guardrails as here.
        </p>
        <div className="profile-grid">
          <section className="card">
            <h3><KeyRound size={17} /> Your MCP token</h3>
            <ol className="steps-list">
              <li>Create a token (it acts as you).</li>
              <li>Copy the config for your assistant below and paste it into its MCP settings.</li>
              <li>Restart the assistant and ask it to order food.</li>
            </ol>
            <p className="muted small" style={{ marginTop: 10 }}>Server URL: <code>{mcpUrl}</code></p>
            <div className="form-actions" style={{ marginTop: 12 }}>
              <button className="primary" onClick={newToken}>{token ? 'Create another token' : 'Get MCP token'}</button>
            </div>
            {token && <div className="token"><code>{token}</code></div>}
            <Snippet title="Claude Desktop (claude_desktop_config.json)" text={claudeDesktop} />
            <Snippet title="Cursor (.cursor/mcp.json)" text={cursor} />
            <Snippet title="ChatGPT (Settings → Connectors → Create; Authentication: No authentication)"
              text={`${mcpUrl}?token=${shown}`} />
          </section>
        </div>
      </div>
    )
  }

  return (
    <div className="page-pad">
      <p className="page-intro">Every search and every cart addition is checked against this profile, in code, whichever assistant you use.</p>
      <div className="profile-grid">
        <form className="card" onSubmit={save}>
          <h3><ShieldCheck size={17} /> Your food profile</h3>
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
            <label>Delivery address<input value={form.address_text} onChange={set('address_text')} /></label>
          </div>
          {user.warnings?.map((w) => <div className="warn" key={w}>{w}</div>)}
          <div className="form-actions">
            <button className="primary">Save changes</button>
            {msg && <span className="muted">{msg}</span>}
          </div>
        </form>
      </div>
    </div>
  )
}
