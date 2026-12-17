import { isValidElement, memo, useState, type ReactNode } from 'react'
import { Check, Copy } from 'lucide-react'
import ReactMarkdown, { type Components } from 'react-markdown'
import rehypeHighlight from 'rehype-highlight'
import remarkGfm from 'remark-gfm'
import { IconButton, Tooltip } from './ui'

function textContent(node: ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node)
  if (Array.isArray(node)) return node.map(textContent).join('')
  if (isValidElement<{ children?: ReactNode }>(node)) return textContent(node.props.children)
  return ''
}

function CodeBlock({ children }: { children?: ReactNode }) {
  const [copyState, setCopyState] = useState<'idle' | 'copied' | 'error'>('idle')
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(textContent(children).replace(/\n$/, ''))
      setCopyState('copied')
    } catch {
      setCopyState('error')
    }
  }
  return <div className="code-block">
    <div className="code-toolbar">
      <span>Code</span>
      <Tooltip content={copyState === 'copied' ? 'Copied' : 'Copy code'}>
        <IconButton label="Copy code" onClick={() => void copy()}>
          {copyState === 'copied' ? <Check size={16} aria-hidden /> : <Copy size={16} aria-hidden />}
        </IconButton>
      </Tooltip>
    </div>
    <pre>{children}</pre>
    {copyState === 'error' && <p role="alert">Could not copy code. Select and copy it manually.</p>}
  </div>
}

const components: Components = {
  pre: ({ children }) => <CodeBlock>{children}</CodeBlock>,
  table: ({ children }) => <div className="table-scroll"><table>{children}</table></div>,
  img: () => null,
  a: ({ children, href, node: _node, ...props }) => <a {...props} href={href} target={href?.startsWith('#') ? undefined : '_blank'} rel="noopener noreferrer">{children}</a>,
}

export const Markdown = memo(function Markdown({ content }: { content: string }) {
  return <div className="markdown">
    <ReactMarkdown
      skipHtml
      remarkPlugins={[remarkGfm]}
      rehypePlugins={[rehypeHighlight]}
      components={components}
    >{content}</ReactMarkdown>
  </div>
})
