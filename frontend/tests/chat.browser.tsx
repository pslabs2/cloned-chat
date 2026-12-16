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
      <button onClick={() => { setMessages((items) => [...items, { id: 'stream', role: 'assistant', content: 'New response', status: 'streaming' }]); setStreaming(true) }}>Stream</button>
      <button onClick={() => setMessages((items) => items.map((item) => item.id === 'stream' ? { ...item, content: `${item.content} additional content` } : item))}>Append token</button>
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
