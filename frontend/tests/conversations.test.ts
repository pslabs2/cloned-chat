import assert from 'node:assert/strict'
import { test } from 'node:test'
import { groupConversations, isConversationSearchShortcut } from '../src/lib/conversations.ts'
import type { Conversation } from '../src/lib/api.ts'

const now = new Date(2026, 11, 16, 12)
const conversation = (id: string, daysAgo: number, pinned = false): Conversation => ({
  id, title: `Title ${id}`, is_pinned: pinned,
  created_at: new Date(2026, 11, 16 - daysAgo, 9).toISOString(),
  updated_at: new Date(2026, 11, 16 - daysAgo, 10).toISOString(),
})

test('groups calendar boundaries and sorts newest first with separate pins', () => {
  const input = [
    conversation('old', 31), conversation('month', 30), conversation('week', 7),
    conversation('yesterday', 1), conversation('today', 0), conversation('pin', 100, true),
    conversation('two', 2), conversation('eight', 8),
  ]
  const result = groupConversations(input, '', now)
  assert.deepEqual(result.map(({ label, items }) => [label, items.map(({ id }) => id)]), [
    ['Pinned', ['pin']], ['Today', ['today']], ['Yesterday', ['yesterday']],
    ['Previous 7 days', ['two', 'week']], ['Previous 30 days', ['eight', 'month']],
    ['Older', ['old']],
  ])
  assert.equal(input[0].id, 'old')
})

test('title search is case-insensitive, trimmed, literal, and includes older and pinned history', () => {
  const input = [conversation('old', 365), conversation('pin', 200, true), conversation('today', 0)]
  assert.equal(groupConversations(input, '  TITLE OLD ', now)[0].items[0].id, 'old')
  assert.equal(groupConversations(input, 'pin', now)[0].label, 'Pinned')
  assert.deepEqual(groupConversations(input, '%', now), [])
  assert.deepEqual(groupConversations([], '', now), [])
})

test('search shortcut recognizes Ctrl/Cmd K and respects reserved or handled keys', () => {
  const event = {
    key: 'k', ctrlKey: true, metaKey: false, altKey: false, shiftKey: false,
    defaultPrevented: false, isComposing: false, repeat: false,
  }
  assert.equal(isConversationSearchShortcut(event), true)
  assert.equal(isConversationSearchShortcut({ ...event, ctrlKey: false, metaKey: true }), true)
  for (const change of [{ defaultPrevented: true }, { altKey: true }, { shiftKey: true }, { isComposing: true }, { repeat: true }, { ctrlKey: false }, { key: 'p' }]) {
    assert.equal(isConversationSearchShortcut({ ...event, ...change }), false)
  }
})
