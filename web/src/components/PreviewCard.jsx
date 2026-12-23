import { Clock, MapPin, ShieldCheck } from 'lucide-react'
import { SPICE, addressText, dishEmoji } from '../lib/view.js'

// The order preview Genie showed, as a card. Veg mark and spice come from the live cart when it has the dish.
export default function PreviewCard({ preview, cart }) {
  const extra = Object.fromEntries((cart?.items || []).map((i) => [i.dish_id, i]))
  return (
    <div className="preview">
      <div className="preview-head">
        <div>
          <div className="label">Order preview</div>
          <strong>{preview.restaurant?.name}</strong>
        </div>
        <span className="badge">waiting for your yes</span>
      </div>
      {(preview.items || []).map((it) => {
        const e = extra[it.dish_id]
        return (
          <div className="dish" key={it.dish_id}>
            <div className="thumb">{dishEmoji(it.name)}</div>
            <div className="dish-main">
              <strong>{it.qty} × {it.name}</strong>
              <span className="dish-meta">
                {e?.veg_type && <span className={`vt ${e.veg_type}`} title={e.veg_type} />}
                ₹{it.price} each{e?.spice_level ? <> · {SPICE[e.spice_level]}</> : null}
              </span>
            </div>
            <strong>₹{it.line_total}</strong>
          </div>
        )
      })}
      {preview.high_value && <div className="hv">Over ₹2,000: Genie will ask you to confirm the amount once more.</div>}
      <div className="preview-foot">
        <div className="preview-total"><span>Total</span><span>₹{preview.total}</span></div>
        {preview.eta_minutes != null && <div className="preview-line"><Clock size={14} /> Arrives in about {preview.eta_minutes} min</div>}
        {addressText(preview.address) && <div className="preview-line"><MapPin size={14} /> {addressText(preview.address)}</div>}
        <div className="preview-line"><ShieldCheck size={14} /> Checked against your diet and allergies</div>
      </div>
    </div>
  )
}
