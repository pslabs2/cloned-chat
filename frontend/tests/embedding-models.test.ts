import assert from 'node:assert/strict'
import { test } from 'node:test'
import {
  DISABLED_EMBEDDING_MODEL,
  getEmbeddingOptions,
  getEmbeddingStatus,
  resolveEmbeddingPreference,
} from '../src/lib/embedding-models.ts'

const models = [{
  id: 'custom:embedding-v2',
  name: 'Friendly embedding name',
  provider: 'ollama',
  description: 'Finds relevant conversation history.',
  available: null,
  capabilities: ['conversation-retrieval'],
}]

test('uses backend metadata and includes Disabled only when advertised', () => {
  assert.deepEqual(getEmbeddingOptions(models, false), [{
    id: 'custom:embedding-v2',
    label: 'Friendly embedding name',
    provider: 'ollama',
    description: 'Finds relevant conversation history.',
    availability: null,
  }])
  const withDisabled = getEmbeddingOptions(models, true)
  assert.equal(withDisabled[1].id, DISABLED_EMBEDDING_MODEL)
  assert.equal(withDisabled[1].label, 'Disabled')
})

test('validates stored embedding choices and reports unavailable previous selections', () => {
  assert.deepEqual(
    resolveEmbeddingPreference('custom:embedding-v2', ['custom:embedding-v2', 'none'], 'none'),
    { selected: 'custom:embedding-v2', unavailable: null },
  )
  assert.deepEqual(
    resolveEmbeddingPreference('removed:model', ['custom:embedding-v2', 'none'], 'custom:embedding-v2'),
    { selected: 'custom:embedding-v2', unavailable: 'removed:model' },
  )
  assert.deepEqual(
    resolveEmbeddingPreference('none', ['custom:embedding-v2'], 'custom:embedding-v2'),
    { selected: 'custom:embedding-v2', unavailable: 'none' },
  )
  assert.deepEqual(resolveEmbeddingPreference(null, [], 'missing'), {
    selected: undefined,
    unavailable: null,
  })
  assert.deepEqual(
    resolveEmbeddingPreference(null, ['custom:embedding-v2', 'none'], 'custom:embedding-v2', 'none'),
    { selected: 'none', unavailable: null },
  )
  assert.deepEqual(
    resolveEmbeddingPreference(
      'custom:embedding-v2',
      ['custom:embedding-v2', 'none'],
      'custom:embedding-v2',
      'none',
    ),
    { selected: 'none', unavailable: null },
  )
})

test('status distinguishes disabled, loading, failure, and backend capabilities', () => {
  assert.equal(getEmbeddingStatus(models, 'none', false, null), 'Disabled (retrieval off)')
  assert.equal(getEmbeddingStatus([], undefined, true, null), 'Loading…')
  assert.equal(getEmbeddingStatus([], undefined, false, 'Network error'), 'Unavailable')
  assert.equal(getEmbeddingStatus([], undefined, false, null), 'No embedding models configured')
  assert.equal(
    getEmbeddingStatus(models, models[0].id, false, null),
    'Friendly embedding name · ollama · availability unknown · supports conversation retrieval',
  )
  assert.equal(
    getEmbeddingStatus([{ ...models[0], capabilities: [] }], models[0].id, false, null),
    'Friendly embedding name · ollama · availability unknown',
  )
})
