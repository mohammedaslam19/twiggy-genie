export default function AllergenPicker({ options, value, onChange }) {
  const toggle = (a) => onChange(value.includes(a) ? value.filter((x) => x !== a) : [...value, a])
  return (
    <fieldset className="chips">
      <legend>Allergies (Genie will never add these)</legend>
      {options.map((a) => (
        <button type="button" key={a} className={value.includes(a) ? 'chip on' : 'chip'} onClick={() => toggle(a)}>
          {a.replace('_', ' ')}
        </button>
      ))}
    </fieldset>
  )
}
