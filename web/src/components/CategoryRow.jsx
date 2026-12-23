import { CATEGORIES } from '../lib/view.js'

// Food categories: a click sends the category's request as a normal chat message.
export default function CategoryRow({ onPick, disabled }) {
  return (
    <div className="categories">
      {CATEGORIES.map((c) => (
        <button key={c.key} className="cat" onClick={() => onPick(c.prompt)} disabled={disabled} title={c.prompt}>
          <span className="ic" style={{ background: c.tint }}>{c.emoji}</span>
          {c.label}
        </button>
      ))}
    </div>
  )
}
