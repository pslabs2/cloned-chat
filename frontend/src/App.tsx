import { useState } from 'react'
import { Menu, Pencil, Plus, Settings, Trash2 } from 'lucide-react'
import { Brand } from './components/Brand'
import { Composer } from './components/Composer'
import { EmbeddingModelPicker } from './components/EmbeddingModelPicker'
import { MessageList } from './components/MessageList'
import { ModelPicker } from './components/ModelPicker'
import { ToolsMenu } from './components/ToolsMenu'
import { Button, Dropdown, IconButton, Tooltip } from './components/ui'
import { VersionInfo } from './components/VersionInfo'
import { useChat } from './lib/useChat'
import { getEmbeddingStatus } from './lib/embedding-models'
import { useMcpServers } from './lib/useMcpServers'
import { useModels } from './lib/useModels'
import { getThemePreference } from './lib/theme'
import { useTheme } from './lib/useTheme'

export default function App() {
  const {
    models,
    selected,
    select,
    embeddingModels,
    embeddingModel,
    selectEmbedding,
    embeddingLoading,
    modelsError,
    unavailableEmbeddingModel,
    supportsDisabledEmbedding,
  } = useModels()
  const mcp = useMcpServers()
  const chat = useChat(selected, mcp.enabled, embeddingModel)
  const [sidebar, setSidebar] = useState(true)
  const { theme, setTheme } = useTheme()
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
        <Brand />
        <Button className="new-chat" onClick={newChat} disabled={locked}>
          <Plus aria-hidden size={16} />
          New chat
        </Button>
        <nav aria-label="Conversations">
          {chat.conversations.map((c) => <div className="conversation" key={c.id}>
            <Button className="conversation-title" variant="ghost" aria-current={c.id === chat.conversationId ? 'page' : undefined}
              onClick={() => void chat.open(c.id)} disabled={locked} title={c.title}>{c.title}</Button>
            <Tooltip content={`Rename ${c.title}`}>
              <IconButton className="conversation-action" label={`Rename ${c.title}`}
                onClick={() => rename(c.id, c.title)} disabled={locked}>
                <Pencil aria-hidden size={15} />
              </IconButton>
            </Tooltip>
            <Tooltip content={`Delete ${c.title}`}>
              <IconButton className="conversation-action" label={`Delete ${c.title}`}
                onClick={() => remove(c.id)} disabled={locked}>
                <Trash2 aria-hidden size={15} />
              </IconButton>
            </Tooltip>
          </div>)}
        </nav>
        <details className="settings">
          <summary><Settings size={17} aria-hidden /> Settings</summary>
          <div className="settings-panel">
            <label>
              Appearance
              <Dropdown value={theme} onChange={(e) => setTheme(getThemePreference(e.target.value))}
                aria-label="Color theme">
                <option value="dark">Dark</option>
                <option value="light">Light</option>
                <option value="system">System</option>
              </Dropdown>
            </label>
            <details className="settings-about">
              <summary>About</summary>
              <VersionInfo />
            </details>
          </div>
        </details>
      </aside>}
      <div className="app">
        <header className="header">
          <div className="header-leading">
            <Tooltip content={sidebar ? 'Hide conversation history' : 'Show conversation history'}>
              <IconButton label="Toggle conversation history" onClick={() => setSidebar(!sidebar)}
                aria-expanded={sidebar}>
                <Menu aria-hidden size={18} />
              </IconButton>
            </Tooltip>
          </div>
        </header>
        <main className={`main${!chat.conversationId && !chat.messages.length && !chat.isStreaming ? ' main-empty' : ''}`}>
          <div className="conversation-scroll">
            <MessageList messages={chat.messages} isStreaming={chat.isStreaming} onRetry={chat.retry} />
          </div>
          <footer className="footer">
            {chat.error && <div className="error">{chat.error}</div>}
            <Composer onSend={chat.send} onStop={chat.stop} isStreaming={chat.isStreaming}
              disabled={locked && !chat.isStreaming}
              modelLabel={models.find((model) => model.id === selected)?.name ?? (modelsError ? 'Unavailable' : undefined)}
              embeddingModelLabel={getEmbeddingStatus(
                embeddingModels,
                embeddingModel,
                embeddingLoading,
                modelsError,
              )}
              tools={<ToolsMenu servers={mcp.servers} enabled={mcp.enabled ?? []}
                onToggle={mcp.toggle} onOpen={mcp.refresh} />}
              model={<ModelPicker models={models} selected={selected} onSelect={select}
                loading={models.length === 0 && !modelsError} error={modelsError} />}
              embeddingModel={<EmbeddingModelPicker
                models={embeddingModels}
                selected={embeddingModel}
                onSelect={selectEmbedding}
                loading={embeddingLoading}
                error={modelsError}
                unavailableModel={unavailableEmbeddingModel}
                supportsDisabled={supportsDisabledEmbedding}
              />} />
          </footer>
        </main>
      </div>
    </div>
  )
}
