import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import { streamChat } from '../src/lib/api.ts'

const originalFetch = globalThis.fetch
afterEach(() => { globalThis.fetch = originalFetch })

function mockStream(chunks: string[]) {
  const encoder = new TextEncoder()
  globalThis.fetch = async () => new Response(new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  }))
}

test('reads multiple chunks until the done event', async () => {
  mockStream([
    'event: message\ndata: {"id":"1"}\n\n',
    'event: token\ndata: {"content":"hel',
    'lo"}\n\n',
    'event: done\ndata: {}\n\n',
  ])
  const tokens: string[] = []
  await streamChat([{ role: 'user', content: 'hi' }], { conversationId: '1' }, {
    onToken: (token) => tokens.push(token),
    onRetract: () => {},
    onToolStart: () => {},
    onToolEnd: () => {},
  })
  assert.deepEqual(tokens, ['hello'])
})

test('rejects a stream that ends without done', async () => {
  mockStream(['event: token\ndata: {"content":"partial"}\n\n'])
  await assert.rejects(
    streamChat([{ role: 'user', content: 'hi' }], {}, {
      onToken: () => {},
      onRetract: () => {},
      onToolStart: () => {},
      onToolEnd: () => {},
    }),
    /stream ended unexpectedly/,
  )
})

test('sends the selected embedding model on conversation requests', async () => {
  let body: Record<string, unknown> = {}
  globalThis.fetch = async (_url, init) => {
    body = JSON.parse(String(init?.body))
    return new Response('event: done\ndata: {}\n\n')
  }
  await streamChat([{ role: 'user', content: 'hi' }], {
    conversationId: '1', embeddingModel: 'qwen3-embedding:0.6b',
  }, {
    onToken: () => {}, onRetract: () => {}, onToolStart: () => {}, onToolEnd: () => {},
  })
  assert.equal(body.embedding_model, 'qwen3-embedding:0.6b')
})

test('explains context overflow from an HTTP error or a stream error', async () => {
  const handlers = { onToken: () => {}, onRetract: () => {}, onToolStart: () => {}, onToolEnd: () => {} }
  for (const response of [
    new Response(JSON.stringify({ detail: { code: 'CONTEXT_BUDGET_EXCEEDED' } }), { status: 400 }),
    new Response('event: error\ndata: {"code":"CONTEXT_BUDGET_EXCEEDED"}\n\n'),
  ]) {
    globalThis.fetch = async () => response
    await assert.rejects(streamChat([{ role: 'user', content: 'hi' }], {}, handlers), /context budget/)
  }
})
