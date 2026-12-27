import { useCallback, useEffect, useRef, useState } from 'react'
import { fetchModels, type EmbeddingModelInfo, type ModelInfo } from './api'
import { DISABLED_EMBEDDING_MODEL, resolveEmbeddingPreference } from './embedding-models'
import { resolveModelSelection } from './model-selection'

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
  const modelsRef = useRef<ModelInfo[]>([])
  const refreshGeneration = useRef(0)
  const [selected, setSelected] = useState<string | undefined>()
  const [embeddingModels, setEmbeddingModels] = useState<EmbeddingModelInfo[]>([])
  const embeddingModelRef = useRef<string | undefined>(undefined)
  const [embeddingModel, setEmbeddingModel] = useState<string | undefined>()
  const [embeddingLoading, setEmbeddingLoading] = useState(true)
  const [modelsError, setModelsError] = useState<string | null>(null)
  const [unavailableEmbeddingModel, setUnavailableEmbeddingModel] = useState<string | null>(null)
  const [supportsDisabledEmbedding, setSupportsDisabledEmbedding] = useState(false)

  const refresh = useCallback(async (signal?: AbortSignal) => {
    const generation = ++refreshGeneration.current
    const isCurrent = () => generation === refreshGeneration.current && !signal?.aborted
    try {
      const response = await fetchModels(signal)
      if (!isCurrent()) return
      const {
        models,
        default: fallback,
        embedding_models = [],
        embedding_model_configs: configuredModels,
        default_embedding_model,
      } = response
      modelsRef.current = models
      setModels(models)
      setSelected((current) =>
        resolveModelSelection(models, readStored(STORAGE_KEY), current, fallback),
      )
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
        embeddingModelRef.current,
      )
      embeddingModelRef.current = preference.selected
      setEmbeddingModel(preference.selected)
      setUnavailableEmbeddingModel(preference.unavailable)
      setModelsError(null)
    } catch (error: unknown) {
      if (!isCurrent()) return
      const remaining = modelsRef.current.filter((model) => model.provider !== 'github_copilot')
      modelsRef.current = remaining
      setModels(remaining)
      setSelected((current) => current?.startsWith('github_copilot:')
        ? remaining[0]?.id
        : current)
      setModelsError(error instanceof Error ? error.message : 'Could not load models')
      throw error
    } finally {
      if (isCurrent()) setEmbeddingLoading(false)
    }
  }, [])

  const clearCopilotModels = useCallback(() => {
    refreshGeneration.current += 1
    const remaining = modelsRef.current.filter((model) => model.provider !== 'github_copilot')
    modelsRef.current = remaining
    setModels(remaining)
    setSelected((current) => current?.startsWith('github_copilot:')
      ? remaining[0]?.id
      : current)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void refresh(controller.signal).catch(() => {})
    return () => controller.abort()
  }, [refresh])

  const select = useCallback((id: string) => {
    setSelected(id)
    try {
      localStorage.setItem(STORAGE_KEY, id)
    } catch {
      // Storage may be unavailable (e.g. private mode); the choice just won't persist.
    }
  }, [])

  const selectEmbedding = useCallback((id: string) => {
    embeddingModelRef.current = id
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
    refresh,
    clearCopilotModels,
  }
}
