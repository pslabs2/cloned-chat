import { useCallback, useRef, useState } from 'react'
import { streamChat, type Message, type ToolCall } from './api'

/**
 * `model` and `mcpServers` are sent with each request, so changing them mid-conversation
 * applies from the next message; `undefined` lets the server use its defaults.
 */
export function useChat(model?: string, mcpServers?: string[]) {
  const [messages, setMessages] = useState<Message[]>([])
  const [isStreaming, setIsStreaming] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  const send = useCallback(
    async (content: string) => {
      const text = content.trim()
      if (!text || isStreaming) return

      const user: Message = { id: crypto.randomUUID(), role: 'user', content: text }
      const assistant: Message = { id: crypto.randomUUID(), role: 'assistant', content: '' }
      const history = [...messages, user]
      setMessages([...history, assistant])
      setError(null)
      setIsStreaming(true)

      const updateAssistant = (update: (m: Message) => Message) =>
        setMessages((prev) => prev.map((m) => (m.id === assistant.id ? update(m) : m)))
      const updateTools = (update: (tools: ToolCall[]) => ToolCall[]) =>
        updateAssistant((m) => ({ ...m, tools: update(m.tools ?? []) }))

      const controller = new AbortController()
      abortRef.current = controller
      try {
        await streamChat(
          history.map(({ role, content }) => ({ role, content })),
          { model, mcpServers },
          {
            signal: controller.signal,
            onToken: (token) => updateAssistant((m) => ({ ...m, content: m.content + token })),
            onRetract: () => updateAssistant((m) => ({ ...m, content: '' })),
            onToolStart: ({ id, name, args }) =>
              updateTools((tools) => [...tools, { id, name, args, status: 'running' }]),
            onToolEnd: ({ id, status, output }) =>
              updateTools((tools) => tools.map((t) => (t.id === id ? { ...t, status, output } : t))),
          },
        )
      } catch (err) {
        if ((err as Error).name !== 'AbortError') setError((err as Error).message)
      } finally {
        // Tools still running when the stream ends (stopped or failed) will never report back.
        updateTools((tools) =>
          tools.map((t) => (t.status === 'running' ? { ...t, status: 'stopped' } : t)),
        )
        setIsStreaming(false)
        abortRef.current = null
      }
    },
    [messages, isStreaming, model, mcpServers],
  )

  const stop = useCallback(() => abortRef.current?.abort(), [])
  const reset = useCallback(() => {
    abortRef.current?.abort()
    setMessages([])
    setError(null)
  }, [])

  return { messages, isStreaming, error, send, stop, reset }
}
