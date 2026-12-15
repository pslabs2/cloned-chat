import { useState } from 'react'
import { Check, Square, X } from 'lucide-react'
import type { ToolCall, ToolStatus } from '../lib/api'

const STATUS_LABEL: Record<ToolStatus, string> = {
  running: 'Running',
  success: 'Done',
  error: 'Failed',
  stopped: 'Stopped',
}

function formatArgs(args: Record<string, unknown>): string {
  return Object.entries(args)
    .map(([key, value]) => `${key}=${typeof value === 'string' ? value : JSON.stringify(value)}`)
    .join(', ')
}

function ToolStep({ tool }: { tool: ToolCall }) {
  const args = formatArgs(tool.args)
  return (
    <li className="tool-step" data-status={tool.status}>
      <div className="tool-call">
        {tool.status === 'running' ? (
          <span className="spinner" role="img" aria-label={STATUS_LABEL.running} />
        ) : (
          <span className="tool-status" role="img" aria-label={STATUS_LABEL[tool.status]}>
            {tool.status === 'success'
              ? <Check aria-hidden size={14} />
              : tool.status === 'error'
                ? <X aria-hidden size={14} />
                : <Square aria-hidden size={12} fill="currentColor" />}
          </span>
        )}
        <code className="tool-name">{tool.name}</code>
        {args && <code className="tool-args" title={args}>{args}</code>}
      </div>
      {tool.output !== undefined && (
        <details className="tool-output">
          <summary>Show output</summary>
          <pre>{tool.output || '(empty)'}</pre>
        </details>
      )}
    </li>
  )
}

/** The tools an assistant message ran: expanded while it streams, collapsed afterwards. */
export function ToolSteps({ tools, streaming }: { tools: ToolCall[]; streaming: boolean }) {
  const [open, setOpen] = useState(streaming)
  const [wasStreaming, setWasStreaming] = useState(streaming)
  if (streaming !== wasStreaming) {
    setWasStreaming(streaming)
    setOpen(streaming)
  }

  const running = tools.filter((t) => t.status === 'running').length
  const summary = running
    ? `Running ${running} tool${running === 1 ? '' : 's'}…`
    : `Used ${tools.length} tool${tools.length === 1 ? '' : 's'}`

  return (
    <details
      className="tool-steps"
      open={open}
      onToggle={(e) => setOpen(e.currentTarget.open)}
    >
      <summary>{summary}</summary>
      <ol>
        {tools.map((tool) => (
          <ToolStep key={tool.id} tool={tool} />
        ))}
      </ol>
    </details>
  )
}
