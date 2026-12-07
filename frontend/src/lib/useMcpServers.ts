import { useCallback, useEffect, useMemo, useState } from 'react'
import { fetchMcpServers, type McpServerInfo } from './api'

/**
 * The server's MCP servers and which of them this conversation lets the agent use.
 * All are enabled by default; `reset` restores that for a new conversation.
 */
export function useMcpServers() {
  const [servers, setServers] = useState<McpServerInfo[] | null>(null)
  // Tracking the disabled ones keeps servers that appear later enabled by default.
  const [disabled, setDisabled] = useState<ReadonlySet<string>>(new Set())

  useEffect(() => {
    const controller = new AbortController()
    let retry: ReturnType<typeof setTimeout> | undefined
    const load = () => {
      fetchMcpServers(controller.signal)
        .then(setServers)
        .catch(() => {
          if (!controller.signal.aborted) retry = setTimeout(load, 30_000)
        })
    }
    load()
    return () => {
      controller.abort()
      clearTimeout(retry)
    }
  }, [])

  /** Re-fetch the list, e.g. to pick up servers that became reachable. */
  const refresh = useCallback(() => {
    fetchMcpServers()
      .then(setServers)
      .catch(() => {})
  }, [])

  const toggle = useCallback(
    (id: string) =>
      setDisabled((prev) => {
        const next = new Set(prev)
        if (!next.delete(id)) next.add(id)
        return next
      }),
    [],
  )

  const reset = useCallback(() => setDisabled(new Set()), [])

  const enabled = useMemo(
    () => servers?.filter((s) => !disabled.has(s.id)).map((s) => s.id),
    [servers, disabled],
  )

  return { servers: servers ?? [], enabled, toggle, reset, refresh }
}
