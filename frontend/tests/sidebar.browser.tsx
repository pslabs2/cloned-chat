import { useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ConversationSidebar } from '../src/components/ConversationSidebar'
import type { Conversation } from '../src/lib/api'
import '../src/index.css'

const fixtures: Conversation[] = [
  { id: 'a', title: 'Searchable conversation', updated_at: new Date().toISOString(), created_at: new Date().toISOString() },
  { id: 'b', title: 'An older conversation with a very long title that must not overflow the sidebar', updated_at: '2020-01-01T00:00:00Z', created_at: '2020-01-01T00:00:00Z' },
]
const calls: string[] = []
let failNext = false

export function Fixture() {
  const [conversations, setConversations] = useState(fixtures)
  const [open, setOpen] = useState(true)
  const [active, setActive] = useState<string | null>('a')
  return <div className="layout">
    <ConversationSidebar conversations={conversations} activeId={active} open={open} onOpenChange={setOpen}
      locked={false} loading={false} error={null} onRetry={() => {}} onNew={() => setActive(null)}
      onSelect={(id) => { calls.push(`select:${id}`); setActive(id) }}
      onRename={async (id, title) => {
        calls.push(`rename:${id}`)
        setConversations((items) => items.map((item) => item.id === id ? { ...item, title } : item))
      }}
      onDelete={async (id) => {
        if (failNext) { failNext = false; throw new Error('Deletion failed') }
        calls.push(`delete:${id}`)
        setConversations((items) => items.filter((item) => item.id !== id))
      }}
      onPin={async (id, pinned) => {
        calls.push(`pin:${pinned}`)
        setConversations((items) => items.map((item) => item.id === id ? { ...item, is_pinned: pinned } : item))
      }}>
      <details className="settings"><summary>Settings</summary></details>
    </ConversationSidebar>
    <main className="app"><button onClick={() => setOpen(!open)}>Toggle drawer</button></main>
  </div>
}

const results: string[] = []
const assert = (condition: unknown, message: string) => {
  if (!condition) throw new Error(message)
  results.push(message)
}
const waitFor = async (check: () => boolean) => {
  for (let i = 0; i < 100; i++) {
    if (check()) return
    await new Promise((resolve) => setTimeout(resolve, 20))
  }
  throw new Error('Timed out waiting for browser state')
}
const button = (text: string, root: ParentNode = document) => {
  const element = [...root.querySelectorAll<HTMLButtonElement>('button')]
    .find((item) => item.textContent?.trim() === text)
  if (!element) throw new Error(`Missing button: ${text}`)
  return element
}
const input = (element: HTMLInputElement, value: string) => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(element, value)
  element.dispatchEvent(new Event('input', { bubbles: true }))
}

createRoot(document.getElementById('root')!).render(<Fixture />)

async function run() {
  await waitFor(() => Boolean(document.querySelector('nav[aria-label="Conversations"]')))
  if (matchMedia('(max-width: 600px)').matches) {
    await waitFor(() => Boolean(document.querySelector('.sidebar-drawer')))
    button('Toggle drawer').click()
    await waitFor(() => Boolean(document.querySelector('.sidebar-drawer[open]')))
    assert(document.querySelector('.sidebar-drawer')!.getBoundingClientRect().width <= innerWidth, 'Mobile drawer stays within viewport')
  }
  const nav = () => document.querySelector<HTMLElement>('nav[aria-label="Conversations"]')!
  assert(Boolean(nav().querySelector('[aria-current="page"]')), 'Active conversation is identified')
  assert(nav().scrollWidth <= nav().clientWidth, 'Long titles do not overflow')
  const actions = () => document.querySelector<HTMLButtonElement>('button[aria-label="Actions for Searchable conversation"]')!
  actions().click()
  await waitFor(() => Boolean(document.querySelector('.conversation-actions')))
  button('Pin').click()
  await waitFor(() => Boolean(nav().querySelector('section[aria-label="Pinned"]')))
  assert(calls.includes('pin:true'), 'Pin moves conversation into Pinned')
  actions().click()
  await waitFor(() => Boolean(document.querySelector('.conversation-actions')))
  button('Unpin').click()
  await waitFor(() => !nav().querySelector('section[aria-label="Pinned"]'))
  assert(calls.includes('pin:false'), 'Unpin returns conversation to chronological history')
  actions().click()
  await waitFor(() => Boolean(document.querySelector('.conversation-actions')))
  button('Rename').click()
  await waitFor(() => Boolean(document.querySelector('dialog[open] form input')))
  input(document.querySelector<HTMLInputElement>('dialog[open] form input')!, 'Renamed conversation')
  await new Promise((resolve) => setTimeout(resolve, 20))
  button('Save').click()
  await waitFor(() => Boolean(nav().querySelector('button[aria-label="Renamed conversation"]')))
  assert(calls.includes('rename:a'), 'Rename updates the visible title')
  const openActions = () => document.querySelector<HTMLButtonElement>('button[aria-label="Actions for Renamed conversation"]')!.click()
  openActions()
  await waitFor(() => Boolean(document.querySelector('.conversation-actions')))
  button('Delete', document.querySelector('.conversation-actions')!).click()
  await waitFor(() => Boolean(document.querySelector('.delete-confirmation')))
  assert(!calls.includes('delete:a'), 'Delete requires confirmation')
  button('Cancel').click()
  await waitFor(() => !document.querySelector('.delete-confirmation'))
  document.dispatchEvent(new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true, cancelable: true }))
  await waitFor(() => Boolean(document.querySelector('.conversation-search-dialog[open]')))
  const search = document.querySelector<HTMLInputElement>('#conversation-search')!
  input(search, 'older')
  await waitFor(() => document.querySelectorAll('.search-result').length === 1)
  assert(document.querySelector('.search-result')!.textContent!.includes('older'), 'Search includes older complete history')
  input(search, 'no-such-title')
  await waitFor(() => Boolean(document.querySelector('.search-results')!.textContent!.includes('No conversations match')))
  assert(true, 'Search provides a no-results state')
  input(search, 'Renamed')
  await waitFor(() => document.querySelectorAll('.search-result').length === 1)
  ;(document.querySelector('.search-result') as HTMLButtonElement).click()
  await waitFor(() => !document.querySelector('.conversation-search-dialog[open]'))
  if (matchMedia('(max-width: 600px)').matches) {
    assert(!document.querySelector('.sidebar-drawer[open]'), 'Selecting a mobile search result closes drawer')
    button('Toggle drawer').click()
    await waitFor(() => Boolean(document.querySelector('.sidebar-drawer[open]')))
  }
  openActions()
  await waitFor(() => Boolean(document.querySelector('.conversation-actions')))
  button('Delete', document.querySelector('.conversation-actions')!).click()
  await waitFor(() => Boolean(document.querySelector('.delete-confirmation')))
  failNext = true
  button('Delete', document.querySelector('dialog[open] form')!).click()
  await waitFor(() => Boolean(document.querySelector('dialog[open] [role="alert"]')))
  assert(document.querySelector('dialog[open] [role="alert"]')!.textContent === 'Deletion failed', 'Mutation errors remain visible for retry')
  button('Delete', document.querySelector('dialog[open] form')!).click()
  await waitFor(() => !nav().querySelector('button[aria-label="Renamed conversation"]'))
  assert(calls.includes('delete:a'), 'Confirmed delete removes the conversation')
  document.documentElement.dataset.tests = 'passed'
  return results
}

if (!new URLSearchParams(location.search).has('manual')) {
  run().then((passed) => {
    console.log('SIDEBAR TESTS PASSED', passed)
  }).catch((error: unknown) => {
    document.documentElement.dataset.tests = 'failed'
    console.error(error)
    const output = document.createElement('pre')
    output.id = 'test-failure'
    output.textContent = String(error)
    document.body.append(output)
  })
}
