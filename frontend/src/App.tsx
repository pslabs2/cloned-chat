import { useState } from 'react'
import { Menu, Settings } from 'lucide-react'
import { Composer } from './components/Composer'
import { ConversationSidebar } from './components/ConversationSidebar'
import { EmbeddingModelPicker } from './components/EmbeddingModelPicker'
import { MessageList } from './components/MessageList'
import { ModelPicker } from './components/ModelPicker'
import { ToolsMenu } from './components/ToolsMenu'
import { Dropdown, IconButton, Tooltip } from './components/ui'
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
  const empty = !chat.conversationId && !chat.messages.length && !chat.isStreaming

  const newChat = () => { chat.reset(); mcp.reset() }

  return (
    <div className="layout">
      <ConversationSidebar
        conversations={chat.conversations} activeId={chat.conversationId}
        open={sidebar} onOpenChange={setSidebar} locked={locked}
        loading={chat.historyLoading} error={chat.historyError} onRetry={() => void chat.refresh()}
        onNew={newChat} onSelect={(id) => void chat.open(id)}
        onRename={chat.rename} onDelete={chat.remove} onPin={chat.pin}
      >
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
      </ConversationSidebar>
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
        <main className={`main${empty ? ' main-empty' : ''}`}>
          <MessageList key={chat.conversationId ?? 'new'} messages={chat.messages} conversationId={chat.conversationId} isStreaming={chat.isStreaming} onRetry={chat.retry} />
          <footer className="footer">
            {chat.error && <div className="error" role="alert">{chat.error}</div>}
            <Composer onSend={chat.send} onStop={chat.stop} isStreaming={chat.isStreaming}
              disabled={locked && !chat.isStreaming}
              showSuggestions={empty}
              clusterConfigured={mcp.servers.some((server) => server.id === 'kubernetes') && (mcp.enabled?.includes('kubernetes') ?? false)}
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
