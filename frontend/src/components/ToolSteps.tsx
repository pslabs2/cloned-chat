import { useState } from 'react'
import { Check, Square, X } from 'lucide-react'
import type { ToolCall, ToolStatus } from '../lib/api'

const STATUS_LABEL: Record<ToolStatus, string> = {
  running: 'Running',
  success: 'Done',
  error: 'Failed',
  stopped: 'Stopped',
}

function ToolStep({ tool }: { tool: ToolCall }) {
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
      </div>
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
