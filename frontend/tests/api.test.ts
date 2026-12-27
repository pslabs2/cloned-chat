import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import {
  connectGitHub, deleteConversation, disconnectGitHub, fetchApiVersion, fetchModels, getConversation, listConversations,
  pinConversation, renameConversation, streamChat,
} from '../src/lib/api.ts'

const originalFetch = globalThis.fetch
afterEach(() => { globalThis.fetch = originalFetch })

test('history reads send the displayed account identity', async () => {
  const calls: { url: string; identity: string | null }[] = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), identity: new Headers(init?.headers).get('X-Expected-Identity') })
    return Response.json([])
  }
  await listConversations('account-a')
  await getConversation('c1', 'account-a')
  assert.deepEqual(calls, [
    { url: '/api/conversations', identity: 'account-a' },
    { url: '/api/conversations/c1', identity: 'account-a' },
  ])
})

test('GitHub link and disconnect send the displayed account identity', async () => {
  const calls: { url: string; method: string | undefined; identity: string | null }[] = []
  globalThis.fetch = async (url, init) => {
    calls.push({
      url: String(url), method: init?.method,
      identity: new Headers(init?.headers).get('X-Expected-Identity'),
    })
    return init?.method === 'POST'
      ? Response.json({ url: 'https://github.com/login/oauth/authorize?state=test' })
      : new Response(null, { status: 204 })
  }
  assert.equal((await connectGitHub('user-a')).url, 'https://github.com/login/oauth/authorize?state=test')
  await disconnectGitHub('user-a')
  assert.deepEqual(calls, [
    { url: '/api/auth/github/link', method: 'POST', identity: 'user-a' },
    { url: '/api/auth/github', method: 'DELETE', identity: 'user-a' },
  ])
})

test('conversation list, rename, pin, unpin and delete preserve the existing endpoint contracts', async () => {
  const calls: { url: string; method: string; body: unknown }[] = []
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), method: init?.method ?? 'GET', body: init?.body ? JSON.parse(String(init.body)) : null })
    return init?.method === 'DELETE' ? new Response(null, { status: 204 }) : Response.json([])
  }
  await listConversations()
  await renameConversation('c1', 'A new title')
  await pinConversation('c1', true)
  await pinConversation('c1', false)
  await deleteConversation('c1')
  assert.deepEqual(calls, [
    { url: '/api/conversations', method: 'GET', body: null },
    { url: '/api/conversations/c1', method: 'PATCH', body: { title: 'A new title' } },
    { url: '/api/conversations/c1', method: 'PATCH', body: { is_pinned: true } },
    { url: '/api/conversations/c1', method: 'PATCH', body: { is_pinned: false } },
    { url: '/api/conversations/c1', method: 'DELETE', body: null },
  ])
})

test('conversation mutation failures surface the server message', async () => {
  globalThis.fetch = async () => Response.json({ detail: 'Conversation has a response in progress' }, { status: 409 })
  await assert.rejects(deleteConversation('c1'), /response in progress/)
  await assert.rejects(pinConversation('c1', true), /response in progress/)
})

function mockStream(chunks: string[]) {
  const encoder = new TextEncoder()
  globalThis.fetch = async () => new Response(new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk))
      controller.close()
    },
  }))
}

test('fetches backend version and commit for About', async () => {
  globalThis.fetch = async (url) => {
    assert.equal(url, '/api/version')
    return Response.json({ version: '0.1.0', commit: 'abcdef1234567' })
  }
  assert.deepEqual(await fetchApiVersion(), { version: '0.1.0', commit: 'abcdef1234567' })
})

test('reports an unavailable backend version instead of displaying stale build information', async () => {
  globalThis.fetch = async () => new Response(null, { status: 503 })
  await assert.rejects(fetchApiVersion(), /503/)
})

test('fetches embedding model metadata dynamically from the backend', async () => {
  const response = {
    models: [],
    default: 'echo',
    embedding_models: ['custom:embed-v2'],
    embedding_model_configs: [{
      id: 'custom:embed-v2',
      name: 'Custom Embed v2',
      provider: 'ollama',
      description: 'Custom model description',
      dimensions: 768,
      available: null,
      capabilities: ['conversation-retrieval'],
    }],
    default_embedding_model: 'custom:embed-v2',
  }
  globalThis.fetch = async (url) => {
    assert.equal(url, '/api/models')
    return Response.json(response)
  }
  assert.deepEqual(await fetchModels(), response)
})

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
  let headers: HeadersInit | undefined
  globalThis.fetch = async (_url, init) => {
    body = JSON.parse(String(init?.body))
    headers = init?.headers
    return new Response('event: done\ndata: {}\n\n')
  }
  await streamChat([{ role: 'user', content: 'hi' }], {
    conversationId: '1', embeddingModel: 'qwen3-embedding:0.6b', expectedIdentity: 'user-id',
  }, {
    onToken: () => {}, onRetract: () => {}, onToolStart: () => {}, onToolEnd: () => {},
  })
  assert.equal(body.embedding_model, 'qwen3-embedding:0.6b')
  assert.equal(new Headers(headers).get('X-Expected-Identity'), 'user-id')
})

test('sends the chosen model and explicitly selected integrations', async () => {
  let body: Record<string, unknown> = {}
  globalThis.fetch = async (_url, init) => {
    body = JSON.parse(String(init?.body))
    return new Response('event: done\ndata: {}\n\n')
  }
  await streamChat([{ role: 'user', content: 'hi' }], {
    conversationId: '1', model: 'ollama:example', mcpServers: [],
  }, {
    onToken: () => {}, onRetract: () => {}, onToolStart: () => {}, onToolEnd: () => {},
  })
  assert.equal(body.model, 'ollama:example')
  assert.deepEqual(body.mcp_servers, [])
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
