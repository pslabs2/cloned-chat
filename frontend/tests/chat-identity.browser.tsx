import { useState } from 'react'
import { createRoot } from 'react-dom/client'
import { useChat } from '../src/lib/useChat'

const pending = new Map<string, (response: Response) => void>()
window.fetch = async (_url, init) => new Promise<Response>((resolve) => {
  const identity = new Headers(init?.headers).get('X-Expected-Identity')
  if (!identity) throw new Error('Missing expected identity')
  pending.set(identity, resolve)
})

export function Fixture() {
  const [account, setAccount] = useState<{ id: string | null; enabled: boolean }>({
    id: null, enabled: false,
  })
  const chat = useChat(undefined, undefined, undefined, account.id, account.enabled)
  return <>
    <button onClick={() => setAccount({ id: 'alice', enabled: true })}>Sign in</button>
    <button onClick={() => setAccount({ id: 'bob', enabled: true })}>Switch account</button>
    <span id="titles">{chat.conversations.map(({ title }) => title).join(',')}</span>
    <span id="loading">{String(chat.historyLoading)}</span>
  </>
}

const waitFor = async (condition: () => boolean) => {
  for (let i = 0; i < 100; i++) {
    if (condition()) return
    await new Promise((resolve) => setTimeout(resolve, 20))
  }
  throw new Error('Timed out waiting for chat state')
}
const respond = (identity: string, title: string) => {
  const resolve = pending.get(identity)
  if (!resolve) throw new Error(`Missing request for ${identity}`)
  pending.delete(identity)
  resolve(Response.json([{ id: identity, title }]))
}
const click = (label: string) => {
  const button = [...document.querySelectorAll('button')].find((item) => item.textContent === label)
  if (!button) throw new Error(`Missing button: ${label}`)
  button.click()
}

createRoot(document.getElementById('root')!).render(<Fixture />)

async function run() {
  await waitFor(() => document.querySelectorAll('button').length === 2)
  click('Sign in')
  await waitFor(() => pending.has('alice'))
  respond('alice', 'Alice history')
  await waitFor(() => document.getElementById('titles')?.textContent === 'Alice history')
  click('Switch account')
  await waitFor(() => pending.has('bob'))
  if (document.getElementById('titles')?.textContent) throw new Error('Old history was not cleared')
  respond('bob', 'Bob history')
  await waitFor(() => document.getElementById('titles')?.textContent === 'Bob history')
  await waitFor(() => document.getElementById('loading')?.textContent === 'false')
  click('Sign in')
  await waitFor(() => pending.has('alice'))
  click('Switch account')
  await waitFor(() => pending.has('bob'))
  respond('bob', 'Bob latest')
  await waitFor(() => document.getElementById('titles')?.textContent === 'Bob latest')
  respond('alice', 'Stale Alice history')
  await new Promise((resolve) => setTimeout(resolve, 50))
  if (document.getElementById('titles')?.textContent !== 'Bob latest') {
    throw new Error('Stale history replaced the active account history')
  }
  document.documentElement.dataset.tests = 'passed'
}

void run().catch((error: unknown) => {
  console.error(error)
  document.documentElement.dataset.tests = 'failed'
})
