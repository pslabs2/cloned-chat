import { Composer } from './components/Composer'
import { MessageList } from './components/MessageList'
import { ModelPicker } from './components/ModelPicker'
import { ToolsMenu } from './components/ToolsMenu'
import { VersionInfo } from './components/VersionInfo'
import { useChat } from './lib/useChat'
import { useMcpServers } from './lib/useMcpServers'
import { useModels } from './lib/useModels'

export default function App() {
  const { models, selected, select } = useModels()
  const mcp = useMcpServers()
  const { messages, isStreaming, error, send, stop, reset } = useChat(selected, mcp.enabled)

  const newChat = () => {
    reset()
    mcp.reset()
  }

  return (
    <div className="app">
      <header className="header">
        <span className="brand">Chat</span>
        <ModelPicker
          models={models}
          selected={selected}
          onSelect={select}
          disabled={isStreaming}
        />
        <VersionInfo />
        <button className="ghost" onClick={newChat} disabled={messages.length === 0}>
          New chat
        </button>
      </header>
      <main className="main">
        <MessageList messages={messages} isStreaming={isStreaming} />
      </main>
      <footer className="footer">
        {error && <div className="error">{error}</div>}
        <Composer
          onSend={send}
          onStop={stop}
          isStreaming={isStreaming}
          actions={
            <ToolsMenu
              servers={mcp.servers}
              enabled={mcp.enabled ?? []}
              onToggle={mcp.toggle}
              onOpen={mcp.refresh}
            />
          }
        />
      </footer>
    </div>
  )
}
