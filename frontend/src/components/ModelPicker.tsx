import type { ModelInfo } from '../lib/api'
import { Dropdown } from './ui'

const PROVIDER_LABELS: Record<string, string> = {
  anthropic: 'Anthropic',
  echo: 'Echo',
  google_genai: 'Gemini',
  ollama: 'Ollama',
  openai: 'OpenAI',
}

interface Props {
  models: ModelInfo[]
  selected: string | undefined
  onSelect: (id: string) => void
  disabled?: boolean
}

export function ModelPicker({ models, selected, onSelect, disabled }: Props) {
  if (models.length === 0) return null
  return (
    <Dropdown
      className="model-picker"
      value={selected}
      onChange={(e) => onSelect(e.target.value)}
      disabled={disabled}
      aria-label="Model"
    >
      {models.map((m) => (
        <option key={m.id} value={m.id}>
          {m.provider === 'echo'
            ? PROVIDER_LABELS.echo
            : `${PROVIDER_LABELS[m.provider] ?? m.provider} · ${m.name}`}
        </option>
      ))}
    </Dropdown>
  )
}
