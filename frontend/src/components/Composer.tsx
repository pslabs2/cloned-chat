import {
  useCallback,
  useState,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
} from 'react'
import { LoaderCircle, Mic, Send, Square } from 'lucide-react'
import { useTranscribe } from '../lib/useTranscribe'
import { IconButton, Textarea, Tooltip } from './ui'

interface Props {
  onSend: (text: string) => void
  onStop: () => void
  isStreaming: boolean
  disabled?: boolean
  /** Extra controls shown before the mic, e.g. the tools menu. */
  actions?: ReactNode
}

export function Composer({ onSend, onStop, isStreaming, disabled = false, actions }: Props) {
  const [value, setValue] = useState('')
  const appendTranscript = useCallback(
    (text: string) => setValue((prev) => (prev.trim() ? `${prev.trimEnd()} ${text}` : text)),
    [],
  )
  const mic = useTranscribe(appendTranscript)
  const connecting = mic.status === 'connecting'
  const recording = mic.status === 'recording'
  const finishing = mic.status === 'finishing'
  const micActive = connecting || recording
  const micLabel = micActive ? 'Stop recording' : finishing ? 'Transcribing…' : 'Transcribe voice'

  const submit = (e?: FormEvent) => {
    e?.preventDefault()
    if (!value.trim() || isStreaming || disabled) return
    onSend(value)
    setValue('')
  }

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
  }

  return (
    <>
      {mic.error && <div className="error">{mic.error}</div>}
      <form className="composer" onSubmit={submit}>
        <Textarea
          className="composer-input"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder={
            connecting
              ? 'Connecting…'
              : recording
                ? 'Listening…'
                : finishing
                  ? 'Transcribing…'
                  : 'Message the assistant…'
          }
          rows={1}
          aria-label="Message"
          autoFocus
          disabled={disabled}
        />
        {actions}
        {mic.supported && (
          <Tooltip content={micLabel}>
            <IconButton
              type="button"
              className={`mic${recording ? ' recording' : ''}`}
              onClick={micActive ? mic.stop : mic.start}
              disabled={finishing || disabled}
              label={micLabel}
              aria-pressed={micActive}
            >
              {connecting || finishing
                ? <LoaderCircle className="spinner-icon" aria-hidden size={18} />
                : <Mic aria-hidden size={18} />}
            </IconButton>
          </Tooltip>
        )}
        {isStreaming ? (
          <Tooltip content="Stop generating">
            <IconButton type="button" label="Stop generating" onClick={onStop} variant="primary">
              <Square aria-hidden size={16} fill="currentColor" />
            </IconButton>
          </Tooltip>
        ) : (
          <Tooltip content="Send message">
            <IconButton type="submit" label="Send" disabled={!value.trim() || disabled} variant="primary">
              <Send aria-hidden size={17} />
            </IconButton>
          </Tooltip>
        )}
      </form>
    </>
  )
}
