import { useCallback, useState, type FormEvent, type KeyboardEvent } from 'react'
import { transcribe } from '../lib/api'
import { useRecorder } from '../lib/useRecorder'

interface Props {
  onSend: (text: string) => void
  onStop: () => void
  isStreaming: boolean
}

export function Composer({ onSend, onStop, isStreaming }: Props) {
  const [value, setValue] = useState('')
  const [micError, setMicError] = useState<string | null>(null)

  const onAudio = useCallback(async (audio: Blob) => {
    try {
      const text = await transcribe(audio)
      if (text) setValue((prev) => (prev.trim() ? `${prev.trimEnd()} ${text}` : text))
    } catch (err) {
      setMicError((err as Error).message)
    }
  }, [])
  const recorder = useRecorder(onAudio)

  const toggleRecording = async () => {
    setMicError(null)
    if (recorder.state === 'recording') return recorder.stop()
    try {
      await recorder.start()
    } catch {
      setMicError('Microphone access was denied or is unavailable')
    }
  }

  const submit = (e?: FormEvent) => {
    e?.preventDefault()
    if (!value.trim() || isStreaming) return
    onSend(value)
    setValue('')
  }

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      submit()
    }
  }

  const micLabel =
    recorder.state === 'recording'
      ? 'Stop recording and transcribe'
      : recorder.state === 'transcribing'
        ? 'Transcribing…'
        : 'Transcribe speech'

  return (
    <>
      {micError && <div className="error">{micError}</div>}
      <form className="composer" onSubmit={submit}>
        <textarea
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder={recorder.state === 'transcribing' ? 'Transcribing…' : 'Message the assistant…'}
          rows={1}
          aria-label="Message"
          autoFocus
        />
        {recorder.supported && (
          <button
            type="button"
            className={`mic ${recorder.state}`}
            onClick={toggleRecording}
            disabled={recorder.state === 'transcribing'}
            aria-label={micLabel}
            aria-pressed={recorder.state === 'recording'}
            title={micLabel}
          >
            {recorder.state === 'recording' ? '■' : recorder.state === 'transcribing' ? '…' : '🎤'}
          </button>
        )}
        {isStreaming ? (
          <button type="button" onClick={onStop} aria-label="Stop generating">
            ■
          </button>
        ) : (
          <button type="submit" disabled={!value.trim()} aria-label="Send">
            ↑
          </button>
        )}
      </form>
    </>
  )
}
