import { useCallback, useEffect, useRef, useState } from 'react'
import {
  createConversation, deleteConversation, getConversation, listConversations, pinConversation, renameConversation,
  streamChat, type Conversation, type Message, type ToolCall,
} from './api'
import { snapshotChatOptions } from './composer'

export function useChat(
  model?: string,
  mcpServers?: string[],
  embeddingModel?: string,
  expectedIdentity: string | null = null,
  enabled = true,
) {
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [isStreaming, setIsStreaming] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [historyLoading, setHistoryLoading] = useState(true)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const stateGenerationRef = useRef(0)

  const refresh = useCallback(async () => {
    const generation = stateGenerationRef.current
    setHistoryLoading(true)
    try {
      const items = await listConversations(expectedIdentity)
      if (generation === stateGenerationRef.current) {
        setConversations(items)
        setHistoryError(null)
      }
    } catch (err) {
      if (generation === stateGenerationRef.current) setHistoryError((err as Error).message)
    } finally {
      if (generation === stateGenerationRef.current) setHistoryLoading(false)
    }
  }, [expectedIdentity])
  useEffect(() => {
    if (!enabled) return
    let active = true
    const generation = stateGenerationRef.current
    listConversations(expectedIdentity)
      .then((items) => {
        if (active && generation === stateGenerationRef.current) setConversations(items)
      })
      .catch((err: Error) => {
        if (active && generation === stateGenerationRef.current) setHistoryError(err.message)
      })
      .finally(() => {
        if (active && generation === stateGenerationRef.current) setHistoryLoading(false)
      })
    return () => { active = false }
  }, [enabled, expectedIdentity])

  const open = useCallback(async (id: string) => {
    const generation = stateGenerationRef.current
    setBusy(true)
    setError(null)
    try {
      const conversation = await getConversation(id, expectedIdentity)
      if (generation === stateGenerationRef.current) {
        setConversationId(id)
        setMessages(conversation.messages)
      }
    } catch (err) {
      if (generation === stateGenerationRef.current) setError((err as Error).message)
    } finally {
      if (generation === stateGenerationRef.current) setBusy(false)
    }
  }, [expectedIdentity])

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
    const generation = stateGenerationRef.current
    const text = content?.trim()
    if (content !== undefined && !text) return
    const requestOptions = {
      ...snapshotChatOptions(model, mcpServers, embeddingModel),
      expectedIdentity,
    }
    setError(null)
    setIsStreaming(true)
    const controller = new AbortController()
    abortRef.current = controller
    let id = conversationId
    const assistant: Message = { id: crypto.randomUUID(), role: 'assistant', content: '', status: 'streaming' }
    try {
      if (!id) {
        const created = await createConversation(expectedIdentity, controller.signal)
        if (generation !== stateGenerationRef.current) return
        id = created.id
        setConversationId(id)
      }
      const history = text ? [...messages, { id: crypto.randomUUID(), role: 'user' as const, content: text }] : messages
      setMessages([...history, assistant])
      const updateAssistant = (update: (m: Message) => Message) =>
        setMessages((prev) => generation === stateGenerationRef.current
          ? prev.map((m) => m.id === assistant.id ? update(m) : m)
          : prev)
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
      if (generation === stateGenerationRef.current && (err as Error).name !== 'AbortError') {
        setError((err as Error).message)
      }
    } finally {
      if (generation === stateGenerationRef.current) {
        abortRef.current = null
      }
      if (id && generation === stateGenerationRef.current) {
        try {
          const conversation = await getConversation(id, expectedIdentity)
          if (generation === stateGenerationRef.current) {
            setMessages((previous) => conversation.messages.map((message, index) => {
              if (index !== conversation.messages.length - 1 || message.role !== 'assistant') return message
              const tools = previous.find((m) => m.id === assistant.id)?.tools
              return tools ? { ...message, tools: tools.map((t) => t.status === 'running' ? { ...t, status: 'stopped' } : t) } : message
            }))
            await refresh()
          }
        } catch (err) {
          if (generation === stateGenerationRef.current) setError((err as Error).message)
        }
      }
      if (generation === stateGenerationRef.current) setIsStreaming(false)
    }
  }, [busy, conversationId, isStreaming, messages, model, embeddingModel, mcpServers, expectedIdentity, refresh])

  const reset = useCallback(() => {
    setConversationId(null)
    setMessages([])
    setError(null)
  }, [])
  const rename = useCallback(async (id: string, title: string) => {
    const generation = stateGenerationRef.current
    const updated = await renameConversation(id, title, expectedIdentity)
    if (generation !== stateGenerationRef.current) return
    setConversations((items) => items.map((item) => item.id === id ? updated : item))
  }, [expectedIdentity])
  const pin = useCallback(async (id: string, pinned: boolean) => {
    const generation = stateGenerationRef.current
    const updated = await pinConversation(id, pinned, expectedIdentity)
    if (generation !== stateGenerationRef.current) return
    setConversations((items) => items.map((item) => item.id === id ? updated : item))
  }, [expectedIdentity])
  const remove = useCallback(async (id: string) => {
    const generation = stateGenerationRef.current
    setBusy(true)
    try {
      await deleteConversation(id, expectedIdentity)
      if (generation !== stateGenerationRef.current) return
      if (id === conversationId) reset()
      setConversations((items) => items.filter((item) => item.id !== id))
    } finally {
      if (generation === stateGenerationRef.current) setBusy(false)
    }
  }, [conversationId, expectedIdentity, reset])

  const clearPrivateState = useCallback(() => {
    stateGenerationRef.current += 1
    abortRef.current?.abort()
    abortRef.current = null
    setConversations([])
    setConversationId(null)
    setMessages([])
    setIsStreaming(false)
    setBusy(false)
    setError(null)
    setHistoryError(null)
    setHistoryLoading(false)
  }, [])

  const previousIdentityRef = useRef(expectedIdentity)
  useEffect(() => {
    if (previousIdentityRef.current !== expectedIdentity) {
      previousIdentityRef.current = expectedIdentity
      clearPrivateState()
    }
  }, [clearPrivateState, expectedIdentity])

  return {
    conversations, conversationId, messages, isStreaming, busy, error, open, rename, remove, pin,
    historyLoading, historyError, refresh,
    send: (text: string) => generate(text), retry: () => generate(),
    stop: () => abortRef.current?.abort(), reset, clearPrivateState,
  }
}
