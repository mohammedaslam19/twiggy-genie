import { test } from 'node:test'
import assert from 'node:assert/strict'
import { speechChunks, pickVoice } from './speech.js'

test('speechChunks strips markdown and emoji, keeps the words', () => {
  assert.deepEqual(speechChunks('**Paneer Tikka** (₹240) 🎉 is ready.'), ['Paneer Tikka (₹240) is ready.'])
})

test('speechChunks splits long text at sentence ends, each chunk short enough for Chrome', () => {
  const long = Array.from({ length: 12 }, (_, i) => `This is sentence number ${i + 1} of the reply.`).join(' ')
  const chunks = speechChunks(long)
  assert.ok(chunks.length > 1)
  assert.ok(chunks.every((c) => c.length <= 180))
  assert.equal(chunks.join(' '), long)
})

test('speechChunks of empty or emoji-only text is empty', () => {
  assert.deepEqual(speechChunks(''), [])
  assert.deepEqual(speechChunks('👍'), [])
})

test('pickVoice prefers Indian English, then any English, else none', () => {
  const v = (lang, name = lang) => ({ lang, name })
  assert.equal(pickVoice([v('en-US'), v('en-IN', 'Heera'), v('hi-IN')]).name, 'Heera')
  assert.equal(pickVoice([v('fr-FR'), v('en_GB', 'Hazel')]).name, 'Hazel')
  assert.equal(pickVoice([v('fr-FR')]), null)
  assert.equal(pickVoice([]), null)
})
