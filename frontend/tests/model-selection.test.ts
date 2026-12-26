import assert from 'node:assert/strict'
import { test } from 'node:test'
import { resolveModelSelection } from '../src/lib/model-selection.ts'
import type { ModelInfo } from '../src/lib/api.ts'

const models: ModelInfo[] = [
  { id: 'ollama:first', provider: 'ollama', name: 'First' },
  { id: 'ollama:second', provider: 'ollama', name: 'Second' },
]

test('model refresh preserves a valid in-memory choice when storage has no saved value', () => {
  assert.equal(resolveModelSelection(models, null, 'ollama:second', 'ollama:first'), 'ollama:second')
})

test('model refresh keeps the current choice when storage retains an older valid value', () => {
  assert.equal(
    resolveModelSelection(models, 'ollama:first', 'ollama:second', 'ollama:first'),
    'ollama:second',
  )
})

test('model refresh falls back when the current selection is no longer offered', () => {
  assert.equal(resolveModelSelection(models, null, 'github_copilot:model', 'ollama:first'), 'ollama:first')
})
