import { useId, useState } from 'react'
import { BrainCircuit, Check, ChevronDown } from 'lucide-react'
import type { ModelInfo } from '../lib/api'
import { Popover } from './ui'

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
}

export function ModelPicker({ models, selected, onSelect }: Props) {
  const [open, setOpen] = useState(false)
  const groupName = useId()
  const providers = [...new Set(models.map((model) => model.provider))]

  return (
    <div className="composer-selector model-selector">
      <Popover
        label="Choose model"
        triggerClassName="composer-selector-trigger"
        trigger={<><BrainCircuit size={17} aria-hidden /><span>Model</span><ChevronDown size={15} aria-hidden /></>}
        open={open}
        onOpenChange={setOpen}
      >
        <div className="selector-title">Choose model</div>
        <p className="selector-hint">Changes apply to your next message.</p>
        {models.length === 0 && <p className="selector-hint">No models to show.</p>}
        {providers.map((provider) => (
          <fieldset className="model-group" key={provider}>
            <legend>{PROVIDER_LABELS[provider] ?? provider}</legend>
            {models.filter((model) => model.provider === provider).map((model) => (
              <label className="model-option" key={model.id}>
                <input type="radio" name={groupName} value={model.id} checked={selected === model.id}
                  onChange={() => onSelect(model.id)} />
                <span>{model.name}</span>
                {selected === model.id && <Check size={16} aria-hidden />}
              </label>
            ))}
          </fieldset>
        ))}
      </Popover>
    </div>
  )
}
