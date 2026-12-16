import { ChevronDown, Layers } from 'lucide-react'
import type { EmbeddingModelInfo } from '../lib/api'
import { getEmbeddingOptions } from '../lib/embedding-models'
import { SingleSelectPopover, type SingleSelectOption } from './SingleSelectPopover'
import { Tooltip } from './ui'

interface Props {
  models: EmbeddingModelInfo[]
  selected: string | undefined
  onSelect: (id: string) => void
  loading: boolean
  error: string | null
  unavailableModel: string | null
  supportsDisabled: boolean
}

export function EmbeddingModelPicker({
  models,
  selected,
  onSelect,
  loading,
  error,
  unavailableModel,
  supportsDisabled,
}: Props) {
  const options: SingleSelectOption[] = getEmbeddingOptions(models, supportsDisabled)

  const notice = unavailableModel
    ? `Previously selected embedding model “${unavailableModel}” is no longer available.`
    : null

  return (
    <Tooltip
      className="composer-selector-tooltip"
      content="Embedding models find relevant older messages; language models write responses."
    >
      <SingleSelectPopover
        label="Embedding model"
        trigger={<><Layers size={17} aria-hidden /><span>Embedding model</span><ChevronDown size={15} aria-hidden /></>}
        options={options}
        selected={selected}
        onSelect={onSelect}
        loading={loading}
        error={error}
        emptyMessage="No embedding models are configured."
        notice={notice}
      />
    </Tooltip>
  )
}
