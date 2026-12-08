import { useEffect, useRef } from 'react'
import type { Message } from '../lib/api'
import { ToolSteps } from './ToolSteps'

interface Props {
  messages: Message[]
  isStreaming: boolean
  onRetry: () => void
}

export function MessageList({ messages, isStreaming, onRetry }: Props) {
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  if (messages.length === 0) {
    return (
      <div className="empty">
        <h1>How can I help you today?</h1>
        <p>Ask anything to get started.</p>
      </div>
    )
  }

  return (
    <div className="messages">
      {messages.map((m, i) => {
        const streaming = isStreaming && i === messages.length - 1 && m.role === 'assistant'
        return (
          <div key={m.id} className={`message ${m.role}`}>
            <div className="bubble">
              {m.tools && m.tools.length > 0 && <ToolSteps tools={m.tools} streaming={streaming} />}
              {m.content}
              {streaming && <span className="cursor" aria-hidden />}
              {!streaming && m.role === 'assistant' && m.status !== 'completed' && m.status && (
                <div className="message-status">
                  {m.status === 'streaming' ? 'Response in progress' : m.status === 'failed' ? 'Response failed' : 'Response stopped'}
                  {m.status === 'failed' && i === messages.length - 1 && (
                    <button className="ghost" onClick={onRetry} disabled={isStreaming}>Retry</button>
                  )}
                </div>
              )}
            </div>
          </div>
        )
      })}
      <div ref={endRef} />
    </div>
  )
}
