// Read-aloud with the browser's speech synthesis. Pure helpers are exported for tests.
const MAX_CHUNK = 180   // Chrome stops long utterances after ~15 s, so speak sentence-sized pieces

export function speechChunks(text) {
  const clean = (text || '')
    .replace(/[*_`#>]/g, '')
    .replace(/\p{Extended_Pictographic}\uFE0F?/gu, '')
    .replace(/\s+/g, ' ')
    .trim()
  if (!clean) return []
  const sentences = clean.match(/[^.!?]+[.!?]*\s*/g).map((s) => s.trim()).filter(Boolean)
  const chunks = []
  for (const s of sentences) {
    const last = chunks[chunks.length - 1]
    if (last && last.length + 1 + s.length <= MAX_CHUNK) chunks[chunks.length - 1] = `${last} ${s}`
    else chunks.push(...(s.match(new RegExp(`.{1,${MAX_CHUNK}}(\\s|$)`, 'g')) || [s]).map((c) => c.trim()))
  }
  return chunks.filter(Boolean)
}

export function pickVoice(voices) {
  const lang = (v) => (v.lang || '').replace('_', '-').toLowerCase()
  return voices.find((v) => lang(v) === 'en-in') || voices.find((v) => lang(v).startsWith('en')) || null
}

export const canSpeak = typeof window !== 'undefined' && 'speechSynthesis' in window

const keep = []   // hold utterances so they are not garbage-collected mid-speech (a Chrome bug)

export function stopSpeaking() {
  if (!canSpeak) return
  keep.length = 0
  window.speechSynthesis.cancel()
}

export function speak(text) {
  if (!canSpeak) return
  const synth = window.speechSynthesis
  stopSpeaking()
  const voice = pickVoice(synth.getVoices())
  // Chrome can drop an utterance queued in the same tick as cancel(), so queue on the next tick.
  setTimeout(() => {
    for (const chunk of speechChunks(text)) {
      const u = new SpeechSynthesisUtterance(chunk)
      if (voice) { u.voice = voice; u.lang = voice.lang } else u.lang = 'en-IN'
      u.onend = u.onerror = () => keep.splice(keep.indexOf(u), 1)
      keep.push(u)
      synth.speak(u)
    }
    synth.resume()   // Chrome sometimes starts paused
  }, 50)
}

// Voices load asynchronously in Chrome; touching the list early makes them ready by the first reply.
if (canSpeak) window.speechSynthesis.getVoices()
