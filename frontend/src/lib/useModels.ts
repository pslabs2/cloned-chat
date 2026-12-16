import { useCallback, useEffect, useState } from 'react'
import { fetchModels, type EmbeddingModelInfo, type ModelInfo } from './api'
import { DISABLED_EMBEDDING_MODEL, resolveEmbeddingPreference } from './embedding-models'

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
  const [embeddingModels, setEmbeddingModels] = useState<EmbeddingModelInfo[]>([])
  const [embeddingModel, setEmbeddingModel] = useState<string | undefined>()
  const [embeddingLoading, setEmbeddingLoading] = useState(true)
  const [modelsError, setModelsError] = useState<string | null>(null)
  const [unavailableEmbeddingModel, setUnavailableEmbeddingModel] = useState<string | null>(null)
  const [supportsDisabledEmbedding, setSupportsDisabledEmbedding] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    fetchModels(controller.signal)
      .then((response) => {
        const {
          models,
          default: fallback,
          embedding_models = [],
          embedding_model_configs: configuredModels,
          default_embedding_model,
        } = response
        setModels(models)
        // A remembered model may no longer be offered; fall back to the server default.
        const stored = readStored(STORAGE_KEY)
        setSelected(models.some((m) => m.id === stored) ? stored! : fallback)
        const embeddingOptions = configuredModels ?? embedding_models.map((id) => ({
          id, name: id, provider: 'unknown', available: null,
        }))
        const supportsDisabled = configuredModels !== undefined
        const availableEmbeddingIds = embeddingOptions
          .filter(({ available }) => available !== false)
          .map(({ id }) => id)
        if (supportsDisabled) availableEmbeddingIds.push(DISABLED_EMBEDDING_MODEL)
        setEmbeddingModels(embeddingOptions)
        setSupportsDisabledEmbedding(supportsDisabled)
        const preference = resolveEmbeddingPreference(
          readStored(EMBEDDING_STORAGE_KEY),
          availableEmbeddingIds,
          default_embedding_model,
        )
        setEmbeddingModel(preference.selected)
        setUnavailableEmbeddingModel(preference.unavailable)
        setEmbeddingLoading(false)
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return
        setModelsError(error instanceof Error ? error.message : 'Could not load models')
        setEmbeddingLoading(false)
      })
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
    setUnavailableEmbeddingModel(null)
    try {
      localStorage.setItem(EMBEDDING_STORAGE_KEY, id)
    } catch {
      // Storage may be unavailable.
    }
  }, [])

  return {
    models,
    selected,
    select,
    embeddingModels,
    embeddingModel,
    selectEmbedding,
    embeddingLoading,
    modelsError,
    unavailableEmbeddingModel,
    supportsDisabledEmbedding,
  }
}
