import {
  useCallback,
  useState,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
} from 'react'
import { useTranscribe } from '../lib/useTranscribe'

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
        <textarea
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
          <button
            type="button"
            className={`mic${recording ? ' recording' : ''}`}
            onClick={micActive ? mic.stop : mic.start}
            disabled={finishing || disabled}
            aria-label={micLabel}
            aria-pressed={micActive}
            title={micLabel}
          >
            {connecting || finishing ? <span className="spinner" aria-hidden /> : <MicIcon />}
          </button>
        )}
        {isStreaming ? (
          <button type="button" onClick={onStop} aria-label="Stop generating">
            ■
          </button>
        ) : (
          <button type="submit" disabled={!value.trim() || disabled} aria-label="Send">
            ↑
          </button>
        )}
      </form>
    </>
  )
}

function MicIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="18"
      height="18"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <rect x="9" y="2" width="6" height="12" rx="3" />
      <path d="M5 10a7 7 0 0 0 14 0M12 17v5" />
    </svg>
  )
}
