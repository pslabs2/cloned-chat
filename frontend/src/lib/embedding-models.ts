import type { EmbeddingModelInfo } from './api'

export const DISABLED_EMBEDDING_MODEL = 'none'

interface EmbeddingPreference {
  selected: string | undefined
  unavailable: string | null
}

export function resolveEmbeddingPreference(
  stored: string | null,
  available: string[],
  fallback: string,
): EmbeddingPreference {
  if (stored === DISABLED_EMBEDDING_MODEL && available.includes(DISABLED_EMBEDDING_MODEL)) {
    return { selected: stored, unavailable: null }
  }
  if (stored && available.includes(stored)) return { selected: stored, unavailable: null }
  return {
    selected: available.includes(fallback) ? fallback : available[0],
    unavailable: stored,
  }
}

export interface EmbeddingOption {
  id: string
  label: string
  provider?: string
  description?: string
  availability?: boolean | null
}

export function getEmbeddingOptions(
  models: EmbeddingModelInfo[],
  supportsDisabled: boolean,
): EmbeddingOption[] {
  const options: EmbeddingOption[] = models.map((model) => ({
    id: model.id,
    label: model.name,
    provider: model.provider,
    description: model.description,
    availability: model.available,
  }))
  if (supportsDisabled) {
    options.push({
      id: DISABLED_EMBEDDING_MODEL,
      label: 'Disabled',
      provider: undefined,
      description: 'Turns off conversation retrieval for this request.',
      availability: undefined,
    })
  }
  return options
}

export function getEmbeddingStatus(
  models: EmbeddingModelInfo[],
  selected: string | undefined,
  loading: boolean,
  error: string | null,
): string {
  if (loading) return 'Loading…'
  if (error) return 'Unavailable'
  if (selected === DISABLED_EMBEDDING_MODEL) return 'Disabled (retrieval off)'
  if (!models.length) return 'No embedding models configured'
  const model = models.find((item) => item.id === selected)
  if (!model) return 'Unavailable'
  const details = [model.name, model.provider]
  if (model.available === false) details.push('unavailable')
  else if (model.available == null) details.push('availability unknown')
  if (model.capabilities?.includes('conversation-retrieval')) {
    details.push('supports conversation retrieval')
  }
  return details.join(' · ')
}
