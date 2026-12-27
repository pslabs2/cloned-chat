import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

test('privacy route renders without starting the chat application', async (t) => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  t.after(() => server.close())
  const { Root } = await server.ssrLoadModule('/src/Root.tsx')
  for (const pathname of ['/privacy', '/privacy/']) {
    const markup = renderToStaticMarkup(createElement(Root, { pathname }))
    assert.match(markup, /<h1>Privacy Policy<\/h1>/)
    assert.match(markup, /Guest conversations are shared/)
    assert.match(markup, /GitHub access and refresh tokens are encrypted/)
    assert.match(markup, /Copilot requests use your GitHub authorization/)
    assert.match(markup, /href="mailto:subedipukar@gmail.com"/)
    assert.doesNotMatch(markup, /class="layout"|>New chat</)
  }
})

test('chat sidebar includes both account controls and the privacy link', async (t) => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  t.after(() => server.close())
  const previousWindow = globalThis.window
  Object.defineProperty(globalThis, 'window', {
    configurable: true,
    value: {
      location: { search: '' },
      localStorage: { getItem: () => null },
      matchMedia: () => ({ matches: false }),
    },
  })
  t.after(() => {
    if (previousWindow === undefined) Reflect.deleteProperty(globalThis, 'window')
    else Object.defineProperty(globalThis, 'window', { configurable: true, value: previousWindow })
  })
  const { default: App } = await server.ssrLoadModule('/src/App.tsx')
  const markup = renderToStaticMarkup(createElement(App))
  assert.match(markup, /href="\/privacy"[^>]*>Privacy Policy<\/a>/)
  assert.match(markup, /aria-label="Account"/)
})

test('renders the Pukar Labs identity, welcome, and About build fields', async (t) => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  t.after(() => server.close())
  const { Brand } = await server.ssrLoadModule('/src/components/Brand.tsx')
  const { MessageList } = await server.ssrLoadModule('/src/components/MessageList.tsx')
  const { VersionInfo } = await server.ssrLoadModule('/src/components/VersionInfo.tsx')

  const brand = renderToStaticMarkup(createElement(Brand))
  assert.match(brand, /Pukar Labs/)
  assert.match(brand, /lucide-flask-conical/)

  const empty = renderToStaticMarkup(createElement(MessageList, {
    messages: [], isStreaming: false, onRetry: () => {},
  }))
  assert.match(empty, /What can we build today\?/)
  assert.match(empty, /Experiment\. Build\. Explore\./)

  const about = renderToStaticMarkup(createElement(VersionInfo))
  for (const label of ['Frontend version', 'Frontend commit', 'Backend version', 'Backend commit']) {
    assert.match(about, new RegExp(label))
  }
  assert.match(about, /Loading…/)
})

test('renders assistant Markdown safely while streaming and in saved conversations', async (t) => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  t.after(() => server.close())
  const { MessageList } = await server.ssrLoadModule('/src/components/MessageList.tsx')
  const content = '**bold**\n\n- item\n\n| A | B |\n| - | - |\n| 1 | 2 |\n\n```js\nconst x = 1\n```\n\n<script>alert(1)</script>\n\n![remote](https://example.com/image.png)\n\n[bad](javascript:alert(1))'
  for (const isStreaming of [true, false]) {
    const markup = renderToStaticMarkup(createElement(MessageList, {
      messages: [
        { id: 'user', role: 'user', content: '**plain**' },
        { id: 'assistant', role: 'assistant', content, status: isStreaming ? 'streaming' : 'completed' },
      ],
      isStreaming,
      onRetry: () => {},
    }))
    assert.match(markup, /\*\*plain\*\*/)
    assert.match(markup, /<strong>bold<\/strong>/)
    assert.match(markup, /<li>item<\/li>/)
    assert.match(markup, /<table>/)
    assert.match(markup, /<pre><code class="language-js">const x = 1/)
    assert.doesNotMatch(markup, /<script>|<img|href="javascript:/i)
    assert.match(markup, /remote/)
    assert.equal(markup.includes('class="cursor"'), isStreaming)
  }
})

test('composer selectors render current integration count and model trigger', async (t) => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  t.after(() => server.close())
  const { ToolsMenu } = await server.ssrLoadModule('/src/components/ToolsMenu.tsx')
  const { ModelPicker } = await server.ssrLoadModule('/src/components/ModelPicker.tsx')
  const tools = renderToStaticMarkup(createElement(ToolsMenu, {
    servers: [
      { id: 'kubernetes', label: 'Kubernetes', description: 'Cluster', available: true, tools: ['pods'] },
      { id: 'context7', label: 'Context7', description: 'Docs', available: false, tools: [] },
    ],
    enabled: ['context7'],
    onToggle: () => {},
    onOpen: () => {},
  }))
  assert.match(tools, /Tools: 1 of 2 MCP servers enabled/)
  assert.match(tools, /aria-label="Tools: 1 of 2 MCP servers enabled"/)
  assert.doesNotMatch(tools, /title="Tools: 1 of 2 MCP servers enabled"/)
  const models = renderToStaticMarkup(createElement(ModelPicker, {
    models: [{ id: 'ollama:example', provider: 'ollama', name: 'Example' }],
    selected: 'ollama:example',
    onSelect: () => {},
  }))
  assert.match(models, /aria-label="Choose model"/)
  assert.doesNotMatch(models, /class="ui-tooltip|title="Choose model"/)
})

test('embedding selector uses its accessible exact label and Layers icon', async (t) => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  t.after(() => server.close())
  const { EmbeddingModelPicker } = await server.ssrLoadModule('/src/components/EmbeddingModelPicker.tsx')
  const picker = renderToStaticMarkup(createElement(EmbeddingModelPicker, {
    models: [{
      id: 'custom:embed',
      name: 'Friendly embedding',
      provider: 'ollama',
      description: 'Find relevant history',
      available: null,
      capabilities: ['conversation-retrieval'],
    }],
    selected: 'custom:embed',
    onSelect: () => {},
    loading: false,
    error: null,
    unavailableModel: null,
    supportsDisabled: true,
  }))
  assert.match(picker, /aria-label="Embedding model"/)
  assert.match(picker, /lucide-layers/)
  assert.match(picker, />Embedding model</)
  assert.doesNotMatch(picker, /class="ui-tooltip|title="Embedding model"/)
})

test('composer places embedding selection after model and reports both selections', async (t) => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  t.after(() => server.close())
  const { Composer } = await server.ssrLoadModule('/src/components/Composer.tsx')
  const markup = renderToStaticMarkup(createElement(Composer, {
    onSend: () => {},
    onStop: () => {},
    isStreaming: false,
    tools: createElement('span', null, 'Tools'),
    model: createElement('span', null, 'Model'),
    embeddingModel: createElement('span', null, 'Embedding model'),
    modelLabel: 'Response model',
    embeddingModelLabel: 'Friendly embedding · ollama',
  }))
  assert.ok(markup.indexOf('Tools') < markup.indexOf('Model'))
  assert.ok(markup.indexOf('Model') < markup.indexOf('Embedding model'))
  assert.match(markup, /Language model:.*Response model/)
  assert.match(markup, /Embedding model:.*Friendly embedding · ollama/)
})

test('sidebar renders branded navigation, pinned history, active titles and contextual actions', async (t) => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  t.after(() => server.close())
  const { ConversationSidebar } = await server.ssrLoadModule('/src/components/ConversationSidebar.tsx')
  const props = {
    conversations: [
      { id: 'one', title: 'Pinned project', is_pinned: true, updated_at: '2020-01-01', created_at: '2020-01-01' },
      { id: 'two', title: 'A very long conversation title', updated_at: '2020-01-01', created_at: '2020-01-01' },
    ],
    activeId: 'two', open: true, locked: false, loading: false, error: null,
    onOpenChange() {}, onRetry() {}, onNew() {}, onSelect() {},
    async onRename() {}, async onDelete() {}, async onPin() {},
    children: createElement('details', null, createElement('summary', null, 'Settings')),
  }
  const markup = renderToStaticMarkup(createElement(ConversationSidebar, props))
  assert.match(markup, /Pukar Labs/)
  assert.match(markup, /New chat/)
  assert.match(markup, /Search conversations/)
  assert.match(markup, /aria-label="Pinned"/)
  assert.match(markup, /aria-label="Older"/)
  assert.match(markup, /aria-current="page"/)
  assert.match(markup, /aria-label="A very long conversation title"/)
  assert.doesNotMatch(markup, /title="A very long conversation title"|class="ui-tooltip/)
  assert.match(markup, /aria-label="Actions for A very long conversation title"/)
  assert.ok(markup.indexOf('Settings') > markup.indexOf('aria-label="Conversations"'))
  for (const [overrides, expected] of [
    [{ conversations: [] }, /No conversations yet/],
    [{ loading: true, conversations: [] }, /Loading conversations/],
    [{ error: 'Offline', conversations: [] }, /Could not load conversation history: Offline/],
  ] as const) {
    assert.match(renderToStaticMarkup(createElement(ConversationSidebar, { ...props, ...overrides })), expected)
  }
})
