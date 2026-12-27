import { useId, useState, type ReactNode } from 'react'
import { Check } from 'lucide-react'
import { Popover } from './ui'

export interface SingleSelectOption {
  id: string
  label: string
  provider?: string
  group?: string
  description?: string
  availability?: boolean | null
}

interface Props {
  label: string
  trigger: ReactNode
  options: SingleSelectOption[]
  selected: string | undefined
  onSelect: (id: string) => void
  loading?: boolean
  error?: string | null
  emptyMessage?: string
  notice?: string | null
  onOpen?: () => void
}

export function SingleSelectPopover({
  label,
  trigger,
  options,
  selected,
  onSelect,
  loading = false,
  error,
  emptyMessage = 'No options to show.',
  notice,
  onOpen,
}: Props) {
  const [open, setOpen] = useState(false)
  const groupName = useId()
  const groups = [...new Set(options.map((option) => option.group ?? ''))]

  return (
    <Popover
      label={label}
      showTriggerTooltip={false}
      triggerClassName="composer-selector-trigger"
      trigger={trigger}
      open={open}
      onOpenChange={setOpen}
      onOpen={onOpen}
    >
      <div className="selector-title">{label}</div>
      <p className="selector-hint">Changes apply to your next message.</p>
      {notice && <p className="selector-notice" role="status">{notice}</p>}
      {loading && <p className="selector-hint" role="status">Loading options…</p>}
      {!loading && error && <p className="selector-error" role="alert">{error}</p>}
      {!loading && !error && options.length === 0 && (
        <p className="selector-hint">{emptyMessage}</p>
      )}
      {!loading && !error && groups.map((group) => (
        <fieldset className="model-group" key={group || 'options'}>
          {group && <legend>{group}</legend>}
          {options.filter((option) => (option.group ?? '') === group).map((option) => (
            <label className="model-option" key={option.id} data-available={option.availability}>
              <input
                type="radio"
                name={groupName}
                value={option.id}
                checked={selected === option.id}
                disabled={option.availability === false}
                onChange={() => onSelect(option.id)}
              />
              <span className="select-option-copy">
                <span className="select-option-label">{option.label}</span>
                {(option.provider || option.description || option.availability === false || option.availability === null) && (
                  <span className="select-option-description">
                    {[option.provider, option.description,
                      option.availability === false ? 'Unavailable' :
                        option.availability === null ? 'Availability unknown' : null]
                      .filter(Boolean)
                      .join(' · ')}
                  </span>
                )}
              </span>
              {selected === option.id && <Check size={16} aria-hidden />}
            </label>
          ))}
        </fieldset>
      ))}
    </Popover>
  )
}
