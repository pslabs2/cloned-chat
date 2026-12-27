export type Role = 'user' | 'assistant'

export type ToolStatus = 'running' | 'success' | 'error' | 'stopped'

/** A tool the agent ran while answering. */
export interface ToolCall {
  id: string
  name: string
  args: Record<string, unknown>
  status: ToolStatus
  /** The tool's result, truncated by the server; set once it finishes. */
  output?: string
}

export interface Message {
  id: string
  role: Role
  content: string
  tools?: ToolCall[]
  status?: 'streaming' | 'completed' | 'stopped' | 'failed'
}

export interface Conversation {
  id: string
  title: string
  created_at: string
  updated_at: string
  is_pinned?: boolean
}

export interface ConversationDetail extends Conversation {
  messages: Message[]
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init)
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    const detail = body?.detail
    if (detail?.code === 'AUTH_STATE_CHANGED') signalIdentityChange()
    throw new Error(typeof detail === 'string' ? detail : detail?.message ?? `Request failed: ${res.status}`)
  }
  return res.status === 204 ? undefined as T : res.json()
}

export const AUTH_STATE_CHANGED_EVENT = 'cloned-chat:auth-state-changed'
const identityHeaders = (expectedIdentity?: string | null) => ({
  'X-Expected-Identity': expectedIdentity ?? 'guest',
})
const signalIdentityChange = () => {
  if (typeof window !== 'undefined') window.dispatchEvent(new Event(AUTH_STATE_CHANGED_EVENT))
}

export const listConversations = (expectedIdentity?: string | null) =>
  request<Conversation[]>('/api/conversations', { headers: identityHeaders(expectedIdentity) })
export const createConversation = (expectedIdentity?: string | null, signal?: AbortSignal) =>
  request<Conversation>('/api/conversations', {
    method: 'POST', headers: identityHeaders(expectedIdentity), signal,
  })
export const getConversation = (id: string, expectedIdentity?: string | null) =>
  request<ConversationDetail>(`/api/conversations/${id}`, { headers: identityHeaders(expectedIdentity) })
export const renameConversation = (id: string, title: string, expectedIdentity?: string | null) =>
  request<Conversation>(`/api/conversations/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', ...identityHeaders(expectedIdentity) },
    body: JSON.stringify({ title }),
  })
export const pinConversation = (id: string, is_pinned: boolean, expectedIdentity?: string | null) =>
  request<Conversation>(`/api/conversations/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', ...identityHeaders(expectedIdentity) },
    body: JSON.stringify({ is_pinned }),
  })
export const deleteConversation = (id: string, expectedIdentity?: string | null) =>
  request<void>(`/api/conversations/${id}`, {
    method: 'DELETE', headers: identityHeaders(expectedIdentity),
  })

export interface ToolStartEvent {
  id: string
  name: string
  args: Record<string, unknown>
}

export interface ToolEndEvent {
  id: string
  status: 'success' | 'error'
  output: string
}

interface StreamHandlers {
  onToken: (token: string) => void
  /** Drop the text streamed so far: it preceded a tool call, not the answer. */
  onRetract: () => void
  onToolStart: (event: ToolStartEvent) => void
  onToolEnd: (event: ToolEndEvent) => void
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

export interface EmbeddingModelInfo {
  id: string
  name: string
  provider: string
  dimensions?: number
  available?: boolean | null
  capabilities?: string[]
  description?: string
}

export interface ModelList {
  models: ModelInfo[]
  default: string
  embedding_models: string[]
  default_embedding_model: string
  embedding_model_configs?: EmbeddingModelInfo[]
}

export interface AuthInfo {
  user: { id: string; email: string; display_name: string } | null
  github: { connected: boolean; login: string | null; can_disconnect: boolean } | null
}

export const fetchAuth = () => request<AuthInfo>('/api/auth/me')
export const signOut = () => request<void>('/api/auth/logout', { method: 'POST' })
export const connectGitHub = (expectedIdentity: string) =>
  request<{ url: string }>('/api/auth/github/link', {
    method: 'POST', headers: identityHeaders(expectedIdentity),
  })
export const disconnectGitHub = (expectedIdentity: string) =>
  request<void>('/api/auth/github', {
    method: 'DELETE', headers: identityHeaders(expectedIdentity),
  })

export interface McpServerInfo {
  /** Sent back in `mcp_servers` to let the agent use this server's tools. */
  id: string
  label: string
  description: string
  /** False while the server is unreachable; the server retries it later. */
  available: boolean
  tools: string[]
}

export async function fetchMcpServers(signal?: AbortSignal): Promise<McpServerInfo[]> {
  const res = await fetch('/api/mcp-servers', { signal })
  if (!res.ok) throw new Error(`Request failed: ${res.status}`)
  return (await res.json()).servers
}

export interface ChatOptions {
  /** `undefined` lets the server use its default model. */
  model?: string
  embeddingModel?: string
  /** Ids of the MCP servers the agent may use; `undefined` means all of them. */
  mcpServers?: string[]
  conversationId?: string
  retry?: boolean
  expectedIdentity?: string | null
}

function errorMessage(code: unknown, fallback: string): string {
  return code === 'CONTEXT_BUDGET_EXCEEDED'
    ? 'This message and required context exceed the model’s context budget. Please shorten your message or reduce the enabled tools.'
    : fallback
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
  { model, embeddingModel, mcpServers, conversationId, retry, expectedIdentity }: ChatOptions,
  { onToken, onRetract, onToolStart, onToolEnd, signal }: StreamHandlers,
): Promise<void> {
  const res = await fetch(conversationId ? `/api/conversations/${conversationId}/messages` : '/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...identityHeaders(expectedIdentity) },
    body: JSON.stringify(conversationId
      ? { content: retry ? null : messages[messages.length - 1]?.content, retry, model, embedding_model: embeddingModel, mcp_servers: mcpServers }
      : { messages, model, embedding_model: embeddingModel, mcp_servers: mcpServers }),
    signal,
  })
  if (!res.ok || !res.body) {
    const detail = await res.json().then((b) => b?.detail, () => undefined)
    if (detail?.code === 'AUTH_STATE_CHANGED') signalIdentityChange()
    throw new Error(errorMessage(
      detail?.code,
      typeof detail === 'string' ? detail : detail?.message ?? `Request failed: ${res.status}`,
    ))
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
      else if (event === 'tool_start') onToolStart(data)
      else if (event === 'tool_end') onToolEnd(data)
      else if (event === 'error') throw new Error(errorMessage(data.code, data.message))
      else if (event === 'done') return
    }
  }
  throw new Error('The response stream ended unexpectedly')
}
