import { useCallback, useEffect, useState } from 'react'
import { fetchModels, type ModelInfo } from './api'

const STORAGE_KEY = 'chat.model'
const EMBEDDING_STORAGE_KEY = 'chat.embeddingModel'

function readStored(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

/** The server's selectable models and the user's choice, remembered across visits. */
export function useModels() {
  const [models, setModels] = useState<ModelInfo[]>([])
  const [selected, setSelected] = useState<string | undefined>()
  const [embeddingModels, setEmbeddingModels] = useState<string[]>([])
  const [embeddingModel, setEmbeddingModel] = useState<string | undefined>()

  useEffect(() => {
    const controller = new AbortController()
    fetchModels(controller.signal)
      .then(({ models, default: fallback, embedding_models = [], default_embedding_model }) => {
        setModels(models)
        // A remembered model may no longer be offered; fall back to the server default.
        const stored = readStored(STORAGE_KEY)
        setSelected(models.some((m) => m.id === stored) ? stored! : fallback)
        const storedEmbedding = readStored(EMBEDDING_STORAGE_KEY)
        setEmbeddingModels(embedding_models)
        setEmbeddingModel(embedding_models.includes(storedEmbedding ?? '') ? storedEmbedding! : default_embedding_model)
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

  const selectEmbedding = useCallback((id: string) => {
    setEmbeddingModel(id)
    try {
      localStorage.setItem(EMBEDDING_STORAGE_KEY, id)
    } catch {
      // Storage may be unavailable.
    }
  }, [])

  return { models, selected, select, embeddingModels, embeddingModel, selectEmbedding }
}
