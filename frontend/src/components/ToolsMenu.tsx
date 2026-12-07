import { useEffect, useId, useRef, useState } from 'react'
import type { McpServerInfo } from '../lib/api'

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
  const rootRef = useRef<HTMLDivElement>(null)
  const buttonRef = useRef<HTMLButtonElement>(null)
  const popoverId = useId()

  useEffect(() => {
    if (!open) return
    const onPointerDown = (e: PointerEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false)
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      setOpen(false)
      buttonRef.current?.focus()
    }
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('keydown', onKeyDown)
    return () => {
      document.removeEventListener('pointerdown', onPointerDown)
      document.removeEventListener('keydown', onKeyDown)
    }
  }, [open])

  if (servers.length === 0) return null

  const active = servers.filter((s) => s.available && enabled.includes(s.id)).length
  const label = `Tools: ${active} of ${servers.length} MCP servers enabled`

  return (
    <div className="tools-menu" ref={rootRef}>
      <button
        ref={buttonRef}
        type="button"
        className="tools"
        onClick={() => {
          if (!open) onOpen()
          setOpen(!open)
        }}
        aria-label={label}
        aria-expanded={open}
        aria-controls={popoverId}
        title={label}
      >
        <ToolsIcon />
        <span className="tools-count" aria-hidden>
          {active}
        </span>
      </button>
      {open && (
        <div className="tools-popover" id={popoverId} role="dialog" aria-label="MCP servers">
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
        </div>
      )}
    </div>
  )
}

function ToolsIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="18"
      height="18"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76z" />
    </svg>
  )
}
