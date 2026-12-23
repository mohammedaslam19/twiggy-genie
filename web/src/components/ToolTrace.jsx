import { Check, LoaderCircle, X } from 'lucide-react'

// One collapsible row per tool call: status, name, arguments, short result; expand for the raw JSON.

function summary(name, data) {
  if (!data) return ''
  switch (name) {
    case 'search_restaurants': {
      const n = data.restaurants?.length ?? 0
      return `${n} restaurant${n === 1 ? '' : 's'}${data.note ? ` · ${data.note}` : ''}`
    }
    case 'get_menu':
      return `${data.restaurant?.name ?? ''}: ${data.dishes?.length ?? 0} dishes you can eat`
    case 'add_to_cart':
    case 'view_cart':
      return `${data.item_count ?? 0} item(s), ₹${data.total ?? 0}`
    case 'preview_order':
      return `₹${data.total} · ${data.eta_minutes} min · ${data.confirmation_id}`
    case 'place_order':
      return `order ${data.order_id} placed`
    case 'track_order':
    case 'cancel_order':
      return `${data.order_id}: ${data.status}`
    default:
      return ''
  }
}

const short = (v) => {
  const s = JSON.stringify(v, null, 2)
  return s.length > 1500 ? `${s.slice(0, 1500)}\n…` : s
}

const ICON = { pending: LoaderCircle, ok: Check, fail: X }

export default function ToolTrace({ tools }) {
  return (
    <div className="trace">
      {tools.map((t, i) => {
        const state = t.ok === null || t.ok === undefined ? 'pending' : t.ok ? 'ok' : 'fail'
        const Icon = ICON[state]
        const args = Object.entries(t.args || {}).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(', ')
        return (
          <details key={i} className={`tool ${state}`}>
            <summary>
              <span className="st"><Icon size={12} strokeWidth={3} /></span>
              <code>{t.name}</code>
              <span className="args">({args})</span>
              <span className="result">
                {state === 'pending' && 'running…'}
                {state === 'ok' && summary(t.name, t.data)}
                {state === 'fail' && (t.error?.error_code || 'error')}
              </span>
            </summary>
            {t.ok === false && t.error && <div className="tool-error">{t.error.message} {t.error.hint}</div>}
            {t.data && <pre>{short(t.data)}</pre>}
          </details>
        )
      })}
    </div>
  )
}
