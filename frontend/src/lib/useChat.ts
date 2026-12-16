import { useCallback, useEffect, useRef, useState } from 'react'
import {
  createConversation, deleteConversation, getConversation, listConversations, pinConversation, renameConversation,
  streamChat, type Conversation, type Message, type ToolCall,
} from './api'
import { snapshotChatOptions } from './composer'

export function useChat(model?: string, mcpServers?: string[], embeddingModel?: string) {
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [isStreaming, setIsStreaming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  const refresh = useCallback(async () => {
    setHistoryLoading(true)
    try {
      setConversations(await listConversations())
      setHistoryError(null)
    } catch (err) {
      setHistoryError((err as Error).message)
    } finally { setHistoryLoading(false) }
  }, [])
  useEffect(() => {
    let active = true
    listConversations()
      .then((items) => { if (active) setConversations(items) })
      .catch((err: Error) => { if (active) setHistoryError(err.message) })
      .finally(() => { if (active) setHistoryLoading(false) })
    return () => { active = false }
  }, [])

  const open = useCallback(async (id: string) => {
    setBusy(true)
    setError(null)
    try {
      const conversation = await getConversation(id)
      setConversationId(id)
      setMessages(conversation.messages)
    } catch (err) { setError((err as Error).message) }
    finally { setBusy(false) }
  }, [])

  useEffect(() => {
    if (!conversationId || isStreaming || !messages.some((m) => m.status === 'streaming')) return
    let active = true
    let timer: number
    const poll = async () => {
      await open(conversationId)
      if (active) timer = window.setTimeout(() => { void poll() }, 3000)
    }
    timer = window.setTimeout(() => { void poll() }, 3000)
    return () => { active = false; window.clearTimeout(timer) }
  }, [conversationId, isStreaming, messages, open])

  const generate = useCallback(async (content?: string) => {
    if (isStreaming || busy || messages.some((m) => m.status === 'streaming')) return
    const text = content?.trim()
    if (content !== undefined && !text) return
    const requestOptions = snapshotChatOptions(model, mcpServers, embeddingModel)
    setError(null)
    setIsStreaming(true)
    const controller = new AbortController()
    abortRef.current = controller
    let id = conversationId
    const assistant: Message = { id: crypto.randomUUID(), role: 'assistant', content: '', status: 'streaming' }
    try {
      if (!id) {
        const created = await createConversation(controller.signal)
        id = created.id
        setConversationId(id)
      }
      const history = text ? [...messages, { id: crypto.randomUUID(), role: 'user' as const, content: text }] : messages
      setMessages([...history, assistant])
      const updateAssistant = (update: (m: Message) => Message) =>
        setMessages((prev) => prev.map((m) => m.id === assistant.id ? update(m) : m))
      const updateTools = (update: (tools: ToolCall[]) => ToolCall[]) =>
        updateAssistant((m) => ({ ...m, tools: update(m.tools ?? []) }))
      await streamChat(history, { ...requestOptions, conversationId: id, retry: !text }, {
        signal: controller.signal,
        onToken: (token) => updateAssistant((m) => ({ ...m, content: m.content + token })),
        onRetract: () => updateAssistant((m) => ({ ...m, content: '' })),
        onToolStart: ({ id, name, args }) =>
          updateTools((tools) => [...tools, { id, name, args, status: 'running' }]),
        onToolEnd: ({ id, status, output }) =>
          updateTools((tools) => tools.map((t) => t.id === id ? { ...t, status, output } : t)),
      })
    } catch (err) {
      if ((err as Error).name !== 'AbortError') setError((err as Error).message)
    } finally {
      abortRef.current = null
      if (id) {
        try {
          const conversation = await getConversation(id)
          setMessages((previous) => conversation.messages.map((message, index) => {
            if (index !== conversation.messages.length - 1 || message.role !== 'assistant') return message
            const tools = previous.find((m) => m.id === assistant.id)?.tools
            return tools ? { ...message, tools: tools.map((t) => t.status === 'running' ? { ...t, status: 'stopped' } : t) } : message
          }))
          await refresh()
        } catch (err) { setError((err as Error).message) }
      }
      setIsStreaming(false)
    }
  }, [busy, conversationId, isStreaming, messages, model, embeddingModel, mcpServers, refresh])

  const reset = useCallback(() => {
    setConversationId(null)
    setMessages([])
    setError(null)
  }, [])
  const rename = useCallback(async (id: string, title: string) => {
    const updated = await renameConversation(id, title)
    setConversations((items) => items.map((item) => item.id === id ? updated : item))
  }, [])
  const pin = useCallback(async (id: string, pinned: boolean) => {
    const updated = await pinConversation(id, pinned)
    setConversations((items) => items.map((item) => item.id === id ? updated : item))
  }, [])
  const remove = useCallback(async (id: string) => {
    setBusy(true)
    try {
      await deleteConversation(id)
      if (id === conversationId) reset()
      setConversations((items) => items.filter((item) => item.id !== id))
    }
    finally { setBusy(false) }
  }, [conversationId, reset])

  return {
    conversations, conversationId, messages, isStreaming, busy, error, open, rename, remove, pin,
    historyLoading, historyError, refresh,
    send: (text: string) => generate(text), retry: () => generate(),
    stop: () => abortRef.current?.abort(), reset,
  }
}
