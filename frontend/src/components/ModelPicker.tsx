import { BrainCircuit, ChevronDown } from 'lucide-react'
import type { ModelInfo } from '../lib/api'
import { SingleSelectPopover, type SingleSelectOption } from './SingleSelectPopover'

const PROVIDER_LABELS: Record<string, string> = {
  anthropic: 'Anthropic',
  echo: 'Echo',
  github_copilot: 'GitHub Copilot',
  google_genai: 'Gemini',
  ollama: 'Ollama',
  openai: 'OpenAI',
}

interface Props {
  models: ModelInfo[]
  selected: string | undefined
  onSelect: (id: string) => void
  loading?: boolean
  error?: string | null
  onOpen?: () => void
}

export function ModelPicker({ models, selected, onSelect, loading, error, onOpen }: Props) {
  const options: SingleSelectOption[] = models.map((model) => ({
    id: model.id,
    label: model.name,
    group: PROVIDER_LABELS[model.provider] ?? model.provider,
  }))

  return (
    <SingleSelectPopover
      label="Choose model"
      trigger={<><BrainCircuit size={17} aria-hidden /><span>Model</span><ChevronDown size={15} aria-hidden /></>}
      options={options}
      selected={selected}
      onSelect={onSelect}
      loading={loading}
      error={error}
      onOpen={onOpen}
      emptyMessage="No language models are configured."
    />
  )
}
