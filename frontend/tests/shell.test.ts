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
  const models = renderToStaticMarkup(createElement(ModelPicker, {
    models: [{ id: 'ollama:example', provider: 'ollama', name: 'Example' }],
    selected: 'ollama:example',
    onSelect: () => {},
  }))
  assert.match(models, /aria-label="Choose model"/)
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
  assert.match(picker, /class="ui-tooltip composer-selector-tooltip"/)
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
