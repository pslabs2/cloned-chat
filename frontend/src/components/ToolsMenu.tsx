import { useState } from 'react'
import { Wrench } from 'lucide-react'
import type { McpServerInfo } from '../lib/api'
import { Popover } from './ui'

interface Props {
  servers: McpServerInfo[]
  /** Ids of the servers enabled for this conversation. */
  enabled: string[]
  onToggle: (id: string) => void
  /** Called when the menu opens, to refresh the servers' status. */
  onOpen: () => void
}

/** A button opening a popover to choose which MCP servers the agent may use. */
export function ToolsMenu({ servers, enabled, onToggle, onOpen }: Props) {
  const [open, setOpen] = useState(false)

  if (servers.length === 0) return null

  const active = servers.filter((s) => s.available && enabled.includes(s.id)).length
  const label = `Tools: ${active} of ${servers.length} MCP servers enabled`

  return (
    <div className="tools-menu">
      <Popover
        label={label}
        triggerClassName="tools"
        trigger={<>
          <Wrench aria-hidden size={18} />
        <span className="tools-count" aria-hidden>
          {active}
        </span>
        </>}
        open={open}
        onOpenChange={setOpen}
        onOpen={onOpen}
      >
          <div className="tools-popover-title">MCP servers</div>
          <p className="tools-popover-hint">Changes apply from your next message.</p>
          <ul>
            {servers.map((s) => (
              <li key={s.id} data-available={s.available}>
                <label>
                  <input
                    type="checkbox"
                    checked={enabled.includes(s.id)}
                    disabled={!s.available}
                    onChange={() => onToggle(s.id)}
                  />
                  <span className="tools-server">
                    <span className="tools-server-label">{s.label}</span>
                    <span className="tools-server-description">{s.description}</span>
                    <span className="tools-server-status">
                      {s.available
                        ? `${s.tools.length} ${s.tools.length === 1 ? 'tool' : 'tools'}`
                        : 'Unavailable'}
                    </span>
                  </span>
                </label>
              </li>
            ))}
          </ul>
      </Popover>
    </div>
  )
}
