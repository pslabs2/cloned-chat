import type { ChatOptions } from './api'

export function shouldSubmitOnEnter(
  event: { key: string; shiftKey: boolean; isComposing: boolean; keyCode: number },
  composing: boolean,
) {
  return event.key === 'Enter' && !event.shiftKey && !event.isComposing && !composing && event.keyCode !== 229
}

export function snapshotChatOptions(
  model: string | undefined,
  mcpServers: string[] | undefined,
  embeddingModel: string | undefined,
): ChatOptions {
  return { model, embeddingModel, mcpServers: mcpServers?.slice() }
}
