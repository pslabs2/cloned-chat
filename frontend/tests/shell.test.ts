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
