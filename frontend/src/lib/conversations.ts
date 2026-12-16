import type { Conversation } from './api'

const GROUPS = ['Today', 'Yesterday', 'Previous 7 days', 'Previous 30 days', 'Older'] as const

export function groupConversations(conversations: Conversation[], query = '', now = new Date()) {
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate())
  const boundary = (days: number) => new Date(start.getFullYear(), start.getMonth(), start.getDate() - days).getTime()
  const groups = new Map<string, Conversation[]>(['Pinned', ...GROUPS].map((name) => [name, []]))
  const normalized = query.trim().toLocaleLowerCase()
  const sorted = conversations.filter((c) => c.title.toLocaleLowerCase().includes(normalized))
    .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at) || a.id.localeCompare(b.id))
  for (const conversation of sorted) {
    const updated = Date.parse(conversation.updated_at)
    const group = conversation.is_pinned ? 'Pinned'
      : updated >= boundary(0) ? 'Today'
        : updated >= boundary(1) ? 'Yesterday'
          : updated >= boundary(7) ? 'Previous 7 days'
            : updated >= boundary(30) ? 'Previous 30 days' : 'Older'
    groups.get(group)!.push(conversation)
  }
  return [...groups].filter(([, items]) => items.length > 0).map(([label, items]) => ({ label, items }))
}

export function isConversationSearchShortcut(event: {
  key: string; ctrlKey: boolean; metaKey: boolean; shiftKey: boolean; altKey: boolean
  defaultPrevented: boolean; isComposing: boolean; repeat: boolean
}) {
  return event.key.toLowerCase() === 'k' && (event.ctrlKey || event.metaKey)
    && !event.altKey && !event.shiftKey && !event.defaultPrevented && !event.isComposing && !event.repeat
}
