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
