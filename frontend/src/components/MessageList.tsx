import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { ArrowDown, Check, Copy, FlaskConical, RotateCw, Square, Volume2 } from 'lucide-react'
import type { Message } from '../lib/api'
import { Markdown } from './Markdown'
import { ToolSteps } from './ToolSteps'
import { Button, IconButton, Tooltip } from './ui'

interface Props {
  messages: Message[]
  conversationId?: string | null
  isStreaming: boolean
  onRetry: () => void
}

function ResponseActions({ content, retry, onRetry }: { content: string; retry: boolean; onRetry: () => void }) {
  const [copyState, setCopyState] = useState<'idle' | 'copied' | 'error'>('idle')
  const [speaking, setSpeaking] = useState(false)
  const [speechError, setSpeechError] = useState(false)
  const speechAvailable = typeof window !== 'undefined' && 'speechSynthesis' in window && 'SpeechSynthesisUtterance' in window
  useEffect(() => {
    return () => { if ('speechSynthesis' in window) window.speechSynthesis.cancel() }
  }, [])
  const copy = async () => {
    try { await navigator.clipboard.writeText(content); setCopyState('copied') }
    catch { setCopyState('error') }
  }
  const speak = () => {
    if (speaking) { window.speechSynthesis.cancel(); setSpeaking(false); return }
    setSpeechError(false)
    const utterance = new SpeechSynthesisUtterance(content)
    utterance.onend = () => setSpeaking(false)
    utterance.onerror = (event) => {
      setSpeaking(false)
      if (event.error !== 'canceled' && event.error !== 'interrupted') setSpeechError(true)
    }
    window.speechSynthesis.cancel()
    window.speechSynthesis.speak(utterance)
    setSpeaking(true)
  }
  return <>
    <div className="response-actions">
      {content && <Tooltip content={copyState === 'copied' ? 'Copied' : 'Copy response'}>
        <IconButton label="Copy response" onClick={() => void copy()}>
          {copyState === 'copied' ? <Check size={16} aria-hidden /> : <Copy size={16} aria-hidden />}
        </IconButton>
      </Tooltip>}
      {content && speechAvailable && <Tooltip content={speaking ? 'Stop reading' : 'Read aloud'}>
        <IconButton label={speaking ? 'Stop reading' : 'Read aloud'} onClick={speak}>
          {speaking ? <Square size={15} aria-hidden /> : <Volume2 size={16} aria-hidden />}
        </IconButton>
      </Tooltip>}
      {retry && <Tooltip content="Retry failed response">
        <IconButton label="Retry failed response" onClick={onRetry}><RotateCw size={16} aria-hidden /></IconButton>
      </Tooltip>}
    </div>
    {copyState === 'error' && <p role="alert" className="action-error">Could not copy response. Select and copy it manually.</p>}
    {speechError && <p role="alert" className="action-error">Could not read this response aloud.</p>}
  </>
}

export function MessageList({ messages, conversationId, isStreaming, onRetry }: Props) {
  const scrollRef = useRef<HTMLDivElement>(null)
  const followRef = useRef(true)
  const [showBottom, setShowBottom] = useState(false)

  useLayoutEffect(() => {
    const scroll = scrollRef.current
    if (scroll && followRef.current) scroll.scrollTop = scroll.scrollHeight
  }, [messages, conversationId])

  if (messages.length === 0) {
    if (isStreaming) return <div className="conversation-scroll"><div className="messages">
      <span className="streaming-status" role="status"><span className="spinner" aria-hidden /> Starting conversation…</span>
    </div></div>
    return <div className="conversation-scroll"><div className="empty">
      <h1>What can we build today?</h1>
      <p>Experiment. Build. Explore.</p>
    </div></div>
  }

  return <div className="conversation-area">
    <div className="conversation-scroll" ref={scrollRef} onScroll={(event) => {
      const el = event.currentTarget
      const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 96
      followRef.current = nearBottom
      setShowBottom(!nearBottom)
    }}>
      <div className="messages">
        {messages.map((m, i) => {
          const streaming = isStreaming && i === messages.length - 1 && m.role === 'assistant'
          const retry = !isStreaming && i === messages.length - 1 && m.role === 'assistant' && m.status === 'failed'
          return <article key={m.id} className={`message ${m.role}`} aria-label={m.role === 'user' ? 'Your message' : 'Pukar Labs response'}>
            {m.role === 'assistant' && <span className="message-brand" aria-hidden><FlaskConical size={17} /></span>}
            <div className="bubble">
              {m.tools && m.tools.length > 0 && <ToolSteps tools={m.tools} streaming={streaming} />}
              {m.role === 'assistant' ? <Markdown content={m.content} /> : <div className="user-content">{m.content}</div>}
              {streaming && <span className="streaming-status" role="status"><span className="spinner" aria-hidden /> Generating response…</span>}
              {!streaming && m.role === 'assistant' && m.status && m.status !== 'completed' && (
                <div className="message-status">{m.status === 'streaming' ? 'Response in progress' : m.status === 'failed' ? 'Response failed' : 'Response stopped'}</div>
              )}
              {!streaming && m.role === 'assistant' && <ResponseActions content={m.content} retry={retry} onRetry={onRetry} />}
            </div>
          </article>
        })}
      </div>
    </div>
    {showBottom && <Tooltip content="Scroll to latest message">
      <Button className="scroll-bottom" onClick={() => {
        followRef.current = true
        scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: 'auto' })
        setShowBottom(false)
      }} aria-label="Scroll to latest message"><ArrowDown size={16} aria-hidden /> Latest</Button>
    </Tooltip>}
  </div>
}
