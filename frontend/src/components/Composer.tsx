import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
} from 'react'
import { ArrowUp, Code2, Lightbulb, LoaderCircle, Mic, Network, Square } from 'lucide-react'
import { shouldSubmitOnEnter } from '../lib/composer'
import { useTranscribe } from '../lib/useTranscribe'
import { IconButton, Textarea, Tooltip } from './ui'

interface Props {
  onSend: (text: string) => void
  onStop: () => void
  isStreaming: boolean
  disabled?: boolean
  tools: ReactNode
  model: ReactNode
  embeddingModel: ReactNode
  modelLabel?: string
  embeddingModelLabel?: string
  showSuggestions?: boolean
  clusterConfigured?: boolean
}

export function Composer({
  onSend,
  onStop,
  isStreaming,
  disabled = false,
  tools,
  model,
  embeddingModel,
  modelLabel,
  embeddingModelLabel,
  showSuggestions = false,
  clusterConfigured = false,
}: Props) {
  const [value, setValue] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)
  const composingRef = useRef(false)
  const resize = useCallback(() => {
    const textarea = textareaRef.current
    if (!textarea) return
    textarea.style.height = 'auto'
    textarea.style.height = `${Math.min(textarea.scrollHeight, 200)}px`
  }, [])
  useLayoutEffect(resize, [resize, value])
  useEffect(() => {
    window.addEventListener('resize', resize)
    const textarea = textareaRef.current
    let width = textarea?.getBoundingClientRect().width
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(([entry]) => {
      if (entry.contentRect.width !== width) {
        width = entry.contentRect.width
        resize()
      }
    })
    if (textarea) observer?.observe(textarea)
    return () => {
      window.removeEventListener('resize', resize)
      observer?.disconnect()
    }
  }, [resize])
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
    if (shouldSubmitOnEnter(e.nativeEvent, composingRef.current)) {
      e.preventDefault()
      submit()
    }
  }

  return (
    <>
      {mic.error && <div className="error">{mic.error}</div>}
      <form className="composer" onSubmit={submit}>
        <Textarea
          ref={textareaRef}
          className="composer-input"
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={onKeyDown}
          onCompositionStart={() => { composingRef.current = true }}
          onCompositionEnd={() => { composingRef.current = false }}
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
        <div className="composer-toolbar">
          <div className="composer-controls">{tools}{model}{embeddingModel}</div>
          <div className="composer-controls">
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
                  <ArrowUp aria-hidden size={19} />
                </IconButton>
              </Tooltip>
            )}
          </div>
        </div>
      </form>
      <div className="composer-status">
        <span>Language model: {modelLabel ?? 'Server default'}</span>
        <span>Embedding model: {embeddingModelLabel ?? 'Loading…'}</span>
      </div>
      {showSuggestions && <div className="suggestions" aria-label="Suggested prompts">
        <button type="button" disabled={disabled} onClick={() => { setValue('Help me write code for '); textareaRef.current?.focus() }}>
          <Code2 size={16} aria-hidden /> Write code
        </button>
        {clusterConfigured && <button type="button" disabled={disabled} onClick={() => {
          setValue('Inspect my Kubernetes cluster and summarize its health.')
          textareaRef.current?.focus()
        }}><Network size={16} aria-hidden /> Inspect cluster</button>}
        <button type="button" disabled={disabled} onClick={() => { setValue('Help me explore an idea: '); textareaRef.current?.focus() }}>
          <Lightbulb size={16} aria-hidden /> Explore an idea
        </button>
      </div>}
    </>
  )
}
