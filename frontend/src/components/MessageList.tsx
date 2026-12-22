import { useEffect, useRef } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import type { Message } from '../lib/api'
import { ToolSteps } from './ToolSteps'
import { Button } from './ui'

interface Props {
  messages: Message[]
  isStreaming: boolean
  onRetry: () => void
}

export function MessageList({ messages, isStreaming, onRetry }: Props) {
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const behavior = window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth'
    endRef.current?.scrollIntoView({ behavior })
  }, [messages])

  if (messages.length === 0) {
    return (
      <div className="empty">
        <h1>What can we build today?</h1>
        <p>Experiment. Build. Explore.</p>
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
              {m.role === 'assistant' ? (
                <div className="markdown">
                  <ReactMarkdown remarkPlugins={[remarkGfm]} components={{ img: ({ alt }) => <>{alt}</> }}>
                    {m.content}
                  </ReactMarkdown>
                </div>
              ) : m.content}
              {streaming && <span className="cursor" aria-hidden />}
              {!streaming && m.role === 'assistant' && m.status !== 'completed' && m.status && (
                <div className="message-status">
                  {m.status === 'streaming' ? 'Response in progress' : m.status === 'failed' ? 'Response failed' : 'Response stopped'}
                  {m.status === 'failed' && i === messages.length - 1 && (
                    <Button variant="ghost" onClick={onRetry} disabled={isStreaming}>Retry</Button>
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
