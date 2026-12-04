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

export async function fetchApiVersion(signal?: AbortSignal): Promise<ApiVersion> {
  const res = await fetch('/api/version', { signal })
  if (!res.ok) throw new Error(`Request failed: ${res.status}`)
  return res.json()
}

/** POSTs the conversation and consumes the server-sent event stream. */
export async function streamChat(
  messages: Pick<Message, 'role' | 'content'>[],
  { onToken, onRetract, signal }: StreamHandlers,
): Promise<void> {
  const res = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ messages }),
    signal,
  })
  if (!res.ok || !res.body) throw new Error(`Request failed: ${res.status}`)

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

/** Uploads recorded audio and returns Whisper's transcript. */
export async function transcribeAudio(audio: Blob, signal?: AbortSignal): Promise<string> {
  const ext = audio.type.includes('mp4') ? 'mp4' : audio.type.includes('ogg') ? 'ogg' : 'webm'
  const body = new FormData()
  body.append('file', audio, `recording.${ext}`)
  const res = await fetch('/api/transcribe', { method: 'POST', body, signal })
  if (!res.ok) {
    const detail = await res.json().then((d) => d?.detail, () => null)
    throw new Error(typeof detail === 'string' ? detail : `Transcription failed: ${res.status}`)
  }
  return ((await res.json()) as { text: string }).text
}
