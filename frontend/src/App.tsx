import { useEffect, useState } from 'react'
import { Menu, Settings } from 'lucide-react'
import { Composer } from './components/Composer'
import { AccountMenu } from './components/AccountMenu'
import { ConversationSidebar } from './components/ConversationSidebar'
import { EmbeddingModelPicker } from './components/EmbeddingModelPicker'
import { MessageList } from './components/MessageList'
import { ModelPicker } from './components/ModelPicker'
import { ToolsMenu } from './components/ToolsMenu'
import { Button, Dropdown, IconButton, Tooltip } from './components/ui'
import { VersionInfo } from './components/VersionInfo'
import { useChat } from './lib/useChat'
import { useAuth } from './lib/useAuth'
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
    refresh: refreshModels,
    clearCopilotModels,
  } = useModels()
  const auth = useAuth(refreshModels, clearCopilotModels)
  const mcp = useMcpServers()
  const chat = useChat(selected, mcp.enabled, embeddingModel, auth.auth.user?.id ?? null, !auth.loading && !auth.sessionExpired)
  const [sidebar, setSidebar] = useState(true)
  const { theme, setTheme } = useTheme()
  const locked = auth.loading || auth.sessionExpired || chat.isStreaming || chat.busy || chat.messages.some((m) => m.status === 'streaming')
  const accountUiKey = `${auth.auth.user?.id ?? 'guest'}:${auth.sessionExpired}`
  const clearPrivateChat = chat.clearPrivateState
  const resetMcp = mcp.reset

  useEffect(() => {
    if (auth.sessionExpired) {
      clearPrivateChat()
      resetMcp()
    }
  }, [auth.sessionExpired, clearPrivateChat, resetMcp])

  const newChat = () => { chat.reset(); mcp.reset() }

  return (
    <div className="layout">
      <ConversationSidebar
        key={accountUiKey}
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
        <AccountMenu
          auth={auth.auth}
          loading={auth.loading}
          busy={auth.busy || auth.sessionExpired}
          error={auth.error}
          onSignIn={auth.signIn}
          onConnectGitHub={() => void auth.connectGitHub()}
          onDisconnectGitHub={() => void auth.disconnect()}
          onSignOut={() => void auth.logout()}
          onClearError={auth.clearError}
        />
        <a className="privacy-link" href="/privacy">Privacy Policy</a>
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
        {auth.sessionExpired && (
          <div className="error" role="alert">
            Your sign-in changed or expired. Private conversation state has been cleared.
            <Button variant="ghost" onClick={() => void auth.logout()}>
              Continue as guest
            </Button>
          </div>
        )}
        <main className={`main${!chat.conversationId && !chat.messages.length && !chat.isStreaming ? ' main-empty' : ''}`}>
          <div className="conversation-scroll">
            <MessageList messages={chat.messages} isStreaming={chat.isStreaming} onRetry={chat.retry} />
          </div>
          <footer className="footer">
            {chat.error && <div className="error">{chat.error}</div>}
            <Composer key={accountUiKey} onSend={chat.send} onStop={chat.stop} isStreaming={chat.isStreaming}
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
                loading={models.length === 0 && !modelsError} error={modelsError}
                onOpen={() => { void refreshModels().catch(() => {}) }} />}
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
