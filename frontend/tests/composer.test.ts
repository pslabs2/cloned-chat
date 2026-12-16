import assert from 'node:assert/strict'
import { test } from 'node:test'
import { shouldSubmitOnEnter, snapshotChatOptions } from '../src/lib/composer.ts'

test('Enter submits but Shift+Enter and IME composition do not', () => {
  const enter = { key: 'Enter', shiftKey: false, isComposing: false, keyCode: 13 }
  assert.equal(shouldSubmitOnEnter(enter, false), true)
  assert.equal(shouldSubmitOnEnter({ ...enter, shiftKey: true }, false), false)
  assert.equal(shouldSubmitOnEnter({ ...enter, isComposing: true }, false), false)
  assert.equal(shouldSubmitOnEnter(enter, true), false)
  assert.equal(shouldSubmitOnEnter({ ...enter, keyCode: 229 }, false), false)
  assert.equal(shouldSubmitOnEnter({ ...enter, key: 'a' }, false), false)
})

test('snapshots the language model, embedding model and enabled integrations per request', () => {
  const enabled = ['kubernetes', 'context7']
  const snapshot = snapshotChatOptions('ollama:example', enabled, 'embedding-a')
  enabled.splice(0, 1)
  assert.deepEqual(snapshot, {
    model: 'ollama:example',
    mcpServers: ['kubernetes', 'context7'],
    embeddingModel: 'embedding-a',
  })
  assert.equal(snapshotChatOptions(undefined, undefined, undefined).mcpServers, undefined)
})
