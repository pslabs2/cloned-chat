import { useCallback, useEffect, useState } from 'react'
import { fetchModels, type ModelInfo } from './api'

const STORAGE_KEY = 'chat.model'

function readStored(): string | null {
  try {
    return localStorage.getItem(STORAGE_KEY)
  } catch {
    return null
  }
}

/** The server's selectable models and the user's choice, remembered across visits. */
export function useModels() {
  const [models, setModels] = useState<ModelInfo[]>([])
  const [selected, setSelected] = useState<string | undefined>()

  useEffect(() => {
    const controller = new AbortController()
    fetchModels(controller.signal)
      .then(({ models, default: fallback }) => {
        setModels(models)
        // A remembered model may no longer be offered; fall back to the server default.
        const stored = readStored()
        setSelected(models.some((m) => m.id === stored) ? stored! : fallback)
      })
      // Leave `selected` unset so chat requests use the server's default model.
      .catch(() => {})
    return () => controller.abort()
  }, [])

  const select = useCallback((id: string) => {
    setSelected(id)
    try {
      localStorage.setItem(STORAGE_KEY, id)
    } catch {
      // Storage may be unavailable (e.g. private mode); the choice just won't persist.
    }
  }, [])

  return { models, selected, select }
}
