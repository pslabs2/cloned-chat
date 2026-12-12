import { useState } from 'react'
import { Composer } from './components/Composer'
import { MessageList } from './components/MessageList'
import { ModelPicker } from './components/ModelPicker'
import { ToolsMenu } from './components/ToolsMenu'
import { VersionInfo } from './components/VersionInfo'
import { useChat } from './lib/useChat'
import { useMcpServers } from './lib/useMcpServers'
import { useModels } from './lib/useModels'

export default function App() {
  const { models, selected, select, embeddingModels, embeddingModel, selectEmbedding } = useModels()
  const mcp = useMcpServers()
  const chat = useChat(selected, mcp.enabled, embeddingModel)
  const [sidebar, setSidebar] = useState(true)
  const locked = chat.isStreaming || chat.busy || chat.messages.some((m) => m.status === 'streaming')

  const newChat = () => { chat.reset(); mcp.reset() }
  const rename = (id: string, current: string) => {
    const title = window.prompt('Rename conversation', current)
    if (title?.trim()) void chat.rename(id, title.trim())
  }
  const remove = (id: string) => {
    if (window.confirm('Delete this conversation?')) void chat.remove(id)
  }

  return (
    <div className="layout">
      {sidebar && <aside className="sidebar" aria-label="Conversation history">
        <button className="ghost" onClick={newChat} disabled={locked}>New chat</button>
        <nav aria-label="Conversations">
          {chat.conversations.map((c) => <div className="conversation" key={c.id}>
            <button className="conversation-title" aria-current={c.id === chat.conversationId ? 'page' : undefined}
              onClick={() => void chat.open(c.id)} disabled={locked} title={c.title}>{c.title}</button>
            <button className="conversation-action" onClick={() => rename(c.id, c.title)} disabled={locked} aria-label={`Rename ${c.title}`}>✎</button>
            <button className="conversation-action" onClick={() => remove(c.id)} disabled={locked} aria-label={`Delete ${c.title}`}>×</button>
          </div>)}
        </nav>
      </aside>}
      <div className="app">
        <header className="header">
          <div className="header-leading">
            <button className="ghost" onClick={() => setSidebar(!sidebar)} aria-expanded={sidebar} aria-label="Toggle conversation history">☰</button>
            <span className="brand">Chat</span>
          </div>
          <div className="header-primary">
            <ModelPicker models={models} selected={selected} onSelect={select} disabled={locked} />
          </div>
          <div className="header-actions">
            {embeddingModels.length > 0 && <details className="settings">
              <summary>Settings</summary>
              <label>
                Embedding model{' '}
                <select value={embeddingModel} onChange={(e) => selectEmbedding(e.target.value)} disabled={locked}>
                  {embeddingModels.map((id) => <option key={id} value={id}>{id}</option>)}
                </select>
              </label>
            </details>}
          </div>
        </header>
        <main className="main">
          <MessageList messages={chat.messages} isStreaming={chat.isStreaming} onRetry={chat.retry} />
        </main>
        <footer className="footer">
          {chat.error && <div className="error">{chat.error}</div>}
          <Composer onSend={chat.send} onStop={chat.stop} isStreaming={chat.isStreaming}
            disabled={locked && !chat.isStreaming}
            actions={<ToolsMenu servers={mcp.servers} enabled={mcp.enabled ?? []}
              onToggle={mcp.toggle} onOpen={mcp.refresh} />} />
          <div className="footer-meta"><VersionInfo /></div>
        </footer>
      </div>
    </div>
  )
}
