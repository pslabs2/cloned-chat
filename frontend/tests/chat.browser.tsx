import { useState } from 'react'
import { createRoot } from 'react-dom/client'
import { Composer } from '../src/components/Composer'
import { MessageList } from '../src/components/MessageList'
import type { Message } from '../src/lib/api'
import '../src/index.css'

const initial: Message[] = Array.from({ length: 18 }, (_, index) => ({
  id: String(index),
  role: index % 2 ? 'assistant' : 'user',
  content: index % 2
    ? `## Response ${index}\n\nHere is a helpful answer with **bold** text.\n\n\`\`\`js\nconst answer = 42\n\`\`\`\n\n| Item | Status |\n| --- | --- |\n| Example | Ready |`
    : `Question ${index}`,
  status: 'completed',
}))

export function Fixture() {
  const [messages, setMessages] = useState<Message[]>([])
  const [streaming, setStreaming] = useState(false)
  const [cluster, setCluster] = useState(false)
  const [sent, setSent] = useState('')
  return <div className="app">
    <header className="header">
      <button onClick={() => setMessages(initial)}>Load conversation</button>
      <button onClick={() => setCluster(!cluster)}>Toggle cluster</button>
      <button onClick={() => { setMessages((items) => [...items, { id: 'stream', role: 'assistant', content: `New response\n\n\`\`\`js\n${'const longLine = "a".repeat(100);'.repeat(12)}\n\`\`\`\n\n| A | B |\n| --- | --- |\n| one | two |`, status: 'streaming' }]); setStreaming(true) }}>Stream</button>
      <button onClick={() => setMessages((items) => items.map((item) => item.id === 'stream' ? { ...item, content: `${item.content}\n\nadditional content` } : item))}>Append token</button>
      <output id="sent">{sent}</output>
    </header>
    <main className={`main${messages.length ? '' : ' main-empty'}`}>
      <MessageList messages={messages} conversationId="fixture" isStreaming={streaming} onRetry={() => {}} />
      <footer className="footer">
        <Composer onSend={(text) => setSent(text)} onStop={() => setStreaming(false)} isStreaming={streaming}
          tools={null} model={null} embeddingModel={null} showSuggestions={!messages.length} clusterConfigured={cluster} />
      </footer>
    </main>
  </div>
}

createRoot(document.getElementById('root')!).render(<Fixture />)

async function checkStreamingRender() {
  const waitFor = async (condition: () => unknown) => {
    for (let i = 0; i < 100; i++) {
      if (condition()) return
      await new Promise((resolve) => setTimeout(resolve, 30))
    }
    throw new Error('Timed out waiting for browser state')
  }
  const assert = (condition: unknown, message: string) => {
    if (!condition) throw new Error(message)
  }
  const button = (label: string) => {
    const element = [...document.querySelectorAll('button')].find((item) => item.textContent?.trim() === label)
    if (!element) throw new Error(`Missing button: ${label}`)
    return element
  }
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText: async () => {} } })
  await waitFor(() => [...document.querySelectorAll('button')].some((item) => item.textContent?.trim() === 'Load conversation'))
  button('Load conversation').click()
  await waitFor(() => document.querySelector('.message.assistant .markdown'))
  const previous = document.querySelector('.message.assistant .markdown')
  const previousCount = document.querySelectorAll('.message.assistant .markdown').length
  button('Stream').click()
  await waitFor(() => document.querySelectorAll('.message.assistant .markdown').length === previousCount + 1)
  const markdown = [...document.querySelectorAll('.message.assistant .markdown')].at(-1)
  if (!markdown) throw new Error('Missing streaming response')
  const code = markdown.querySelector('pre')
  const table = markdown.querySelector('.table-scroll')
  const copy = markdown.querySelector<HTMLButtonElement>('[aria-label="Copy code"]')
  if (!code || !table || !copy) throw new Error('Missing Markdown controls')
  assert(code.scrollWidth > code.clientWidth, 'Code must overflow for the scroll test')
  code.scrollLeft = 150
  copy.focus()
  copy.click()
  await waitFor(() => copy.querySelector('.lucide-check'))
  const scroll = code.scrollLeft
  assert(scroll === 150 && copy.querySelector('.lucide-check'), 'Copy and scroll setup failed')
  button('Append token').click()
  await waitFor(() => markdown.textContent?.includes('additional content'))
  assert(markdown.textContent?.includes('additional content'), 'Streaming content did not update')
  assert(markdown.querySelector('pre') === code && code.scrollLeft === scroll, 'Code scroll was reset')
  assert(markdown.querySelector('.table-scroll') === table, 'Table was remounted')
  assert(markdown.querySelector('[aria-label="Copy code"]') === copy, 'Copy control was remounted')
  assert(copy.querySelector('.lucide-check') && document.activeElement === copy, 'Copy state or focus was reset')
  assert(document.querySelector('.message.assistant .markdown') === previous, 'Previous response was remounted')
  document.documentElement.dataset.tests = 'passed'
}

if (new URLSearchParams(location.search).has('regression')) {
  checkStreamingRender().catch((error: unknown) => {
    document.documentElement.dataset.tests = 'failed'
    console.error(error)
  })
}
