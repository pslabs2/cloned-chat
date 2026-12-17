import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'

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

test('Markdown renders useful formatting while rejecting raw HTML, unsafe URLs and remote images', async (t) => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  t.after(() => server.close())
  const { Markdown } = await server.ssrLoadModule('/src/components/Markdown.tsx')
  const markup = renderToStaticMarkup(createElement(Markdown, { content: [
    '# Heading', '', '| A | B |', '| - | - |', '| one | two |',
    '', '> quote', '', '- item', '', '[bad](javascript:alert(1))',
    '', '<script>alert("xss")</script>', '', '![tracking](https://example.com/pixel)',
    '', '```js', 'const result = 42', '```',
  ].join('\n') }))
  assert.match(markup, /<h1>Heading<\/h1>/)
  assert.match(markup, /<table>/)
  assert.match(markup, /<blockquote>/)
  assert.match(markup, /<li>item<\/li>/)
  assert.match(markup, /class="hljs-keyword">const/)
  assert.match(markup, /aria-label="Copy code"/)
  assert.doesNotMatch(markup, /<script|javascript:|<img|example\.com\/pixel/)
})

test('Markdown preserves footnote navigation and accessible attributes', async (t) => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  t.after(() => server.close())
  const { Markdown } = await server.ssrLoadModule('/src/components/Markdown.tsx')
  const markup = renderToStaticMarkup(createElement(Markdown, {
    content: 'A note[^1] and [external](https://example.com).\n\n[^1]: Footnote text.',
  }))
  const reference = markup.match(/<a [^>]*href="#user-content-fn-1"[^>]*>/)?.[0]
  const backlink = markup.match(/<a [^>]*href="#user-content-fnref-1"[^>]*>/)?.[0]
  assert.ok(reference)
  assert.ok(backlink)
  assert.match(reference, /id="user-content-fnref-1"/)
  assert.match(reference, /data-footnote-ref="true"/)
  assert.match(reference, /aria-describedby="footnote-label"/)
  assert.match(backlink, /data-footnote-backref=""/)
  assert.match(backlink, /aria-label="Back to reference 1"/)
  assert.doesNotMatch(reference + backlink, /target="_blank"/)
  assert.match(markup, /href="https:\/\/example\.com" target="_blank" rel="noopener noreferrer"/)
})

test('suggestions are welcome-only and cluster suggestion requires configured integration', async (t) => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  t.after(() => server.close())
  const { Composer } = await server.ssrLoadModule('/src/components/Composer.tsx')
  const props = { onSend() {}, onStop() {}, isStreaming: false, tools: null, model: null, embeddingModel: null }
  const welcome = renderToStaticMarkup(createElement(Composer, { ...props, showSuggestions: true }))
  assert.match(welcome, /Write code/)
  assert.match(welcome, /Explore an idea/)
  assert.doesNotMatch(welcome, /Inspect cluster/)
  assert.match(renderToStaticMarkup(createElement(Composer, { ...props, showSuggestions: true, clusterConfigured: true })), /Inspect cluster/)
  assert.doesNotMatch(renderToStaticMarkup(createElement(Composer, { ...props, clusterConfigured: true })), /Inspect cluster/)
  assert.match(renderToStaticMarkup(createElement(Composer, { ...props, showSuggestions: true, disabled: true })), /<button type="button" disabled="">/)
})

test('activity shows actual status without rendering sensitive arguments or output', async (t) => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  t.after(() => server.close())
  const { ToolSteps } = await server.ssrLoadModule('/src/components/ToolSteps.tsx')
  const markup = renderToStaticMarkup(createElement(ToolSteps, {
    tools: [{ id: 'tool', name: 'pods_list', args: { token: 'secret-argument' }, output: 'secret-output', status: 'error' }],
    streaming: false,
  }))
  assert.match(markup, /pods_list/)
  assert.match(markup, /aria-label="Failed"/)
  assert.doesNotMatch(markup, /secret-argument|secret-output/)
})

test('retry appears only on the latest failed assistant response', async (t) => {
  const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
  t.after(() => server.close())
  const { MessageList } = await server.ssrLoadModule('/src/components/MessageList.tsx')
  const messages = [
    { id: 'failed', role: 'assistant', content: '', status: 'failed' },
    { id: 'complete', role: 'assistant', content: 'Done', status: 'completed' },
  ]
  const render = (items: typeof messages) => renderToStaticMarkup(createElement(MessageList, {
    messages: items, isStreaming: false, onRetry() {},
  }))
  assert.doesNotMatch(render(messages), /aria-label="Retry failed response"/)
  assert.match(render(messages.slice(0, 1)), /aria-label="Retry failed response"/)
  assert.match(render(messages), /aria-label="Copy response"/)
  assert.match(renderToStaticMarkup(createElement(MessageList, {
    messages: [], isStreaming: true, onRetry() {},
  })), /Starting conversation/)
})
