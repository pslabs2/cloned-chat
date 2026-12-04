export type Role = 'user' | 'assistant'

export interface Message {
  id: string
  role: Role
  content: string
}

interface StreamHandlers {
  onToken: (token: string) => void
  /** Drop the text streamed so far: it preceded a tool call, not the answer. */
  onRetract: () => void
  signal?: AbortSignal
}

export interface ApiVersion {
  version: string
  commit: string
}

export interface ModelInfo {
  /** `provider:model`, sent back as `model` in chat requests. */
  id: string
  provider: string
  name: string
}

export interface ModelList {
  models: ModelInfo[]
  default: string
}

export async function fetchModels(signal?: AbortSignal): Promise<ModelList> {
  const res = await fetch('/api/models', { signal })
  if (!res.ok) throw new Error(`Request failed: ${res.status}`)
  return res.json()
}

export async function fetchApiVersion(signal?: AbortSignal): Promise<ApiVersion> {
  const res = await fetch('/api/version', { signal })
  if (!res.ok) throw new Error(`Request failed: ${res.status}`)
  return res.json()
}

/** POSTs the conversation and consumes the server-sent event stream. */
export async function streamChat(
  messages: Pick<Message, 'role' | 'content'>[],
  model: string | undefined,
  { onToken, onRetract, signal }: StreamHandlers,
): Promise<void> {
  const res = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ messages, model }),
    signal,
  })
  if (!res.ok || !res.body) {
    const detail = await res.json().then((b) => b?.detail, () => undefined)
    throw new Error(typeof detail === 'string' ? detail : `Request failed: ${res.status}`)
  }

  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += value
    const frames = buffer.split('\n\n')
    buffer = frames.pop() ?? ''
    for (const frame of frames) {
      const event = /^event: (.*)$/m.exec(frame)?.[1]
      const data = JSON.parse(/^data: (.*)$/m.exec(frame)?.[1] ?? '{}')
      if (event === 'token') onToken(data.content)
      else if (event === 'retract') onRetract()
      else if (event === 'error') throw new Error(data.message)
      else if (event === 'done') return
    }
  }
}
