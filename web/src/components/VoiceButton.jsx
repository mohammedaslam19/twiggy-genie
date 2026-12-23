import { useRef, useState } from 'react'
import { Mic, Volume2, VolumeX } from 'lucide-react'

const Recognition = typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition)
const canSpeak = typeof window !== 'undefined' && 'speechSynthesis' in window

export function speak(text) {
  if (!canSpeak) return
  window.speechSynthesis.cancel()
  const u = new SpeechSynthesisUtterance(text.replace(/\*\*/g, ''))
  u.lang = 'en-IN'
  window.speechSynthesis.speak(u)
}

// Voice input (Web Speech API, en-IN so Hinglish works reasonably) and a toggle to read replies aloud.
// Each control is hidden when the browser does not support it.
export default function VoiceButton({ onText, speakOn, onToggleSpeak }) {
  const [listening, setListening] = useState(false)
  const rec = useRef(null)

  function toggleMic() {
    if (listening) {
      rec.current?.stop()
      return
    }
    const r = new Recognition()
    r.lang = 'en-IN'
    r.interimResults = true
    r.onresult = (e) => onText(Array.from(e.results).map((x) => x[0].transcript).join(''))
    r.onend = () => setListening(false)
    r.onerror = () => setListening(false)
    rec.current = r
    setListening(true)
    r.start()
  }

  return (
    <>
      {Recognition && (
        <button type="button" className={listening ? 'icon on' : 'icon'} onClick={toggleMic} title="Speak your order">
          <Mic size={18} />
        </button>
      )}
      {canSpeak && (
        <button type="button" className={speakOn ? 'icon on' : 'icon'} onClick={onToggleSpeak} title="Read replies aloud">
          {speakOn ? <Volume2 size={18} /> : <VolumeX size={18} />}
        </button>
      )}
    </>
  )
}
