import { useCallback, useEffect, useRef, useState } from 'react'
import {
  isLiveTranscriptionSupported,
  startLiveTranscription,
  type LiveTranscription,
} from './transcribe'

/**
 * `connecting`: the session is starting and nothing is recorded yet.
 * `finishing`: recording stopped and the last phrases are being transcribed.
 */
export type TranscribeStatus = 'idle' | 'connecting' | 'recording' | 'finishing'

/** Streams the microphone to the backend and calls `onText` with each phrase as it's spoken. */
export function useTranscribe(onText: (text: string) => void) {
  const [status, setStatus] = useState<TranscribeStatus>('idle')
  const [error, setError] = useState<string | null>(null)
  const sessionRef = useRef<LiveTranscription | null>(null)
  const onTextRef = useRef(onText)
  const supported = isLiveTranscriptionSupported()

  useEffect(() => {
    onTextRef.current = onText
  })

  // Release the microphone and close the connection on unmount.
  useEffect(() => () => sessionRef.current?.cancel(), [])

  const start = useCallback(() => {
    if (sessionRef.current) return
    setError(null)
    setStatus('connecting')
    sessionRef.current = startLiveTranscription({
      onRecording: () => setStatus('recording'),
      onTranscript: (text) => onTextRef.current(text),
      onEnd: (endError) => {
        sessionRef.current = null
        setStatus('idle')
        setError(endError)
      },
    })
  }, [])

  const stop = useCallback(() => {
    if (!sessionRef.current) return
    sessionRef.current.stop()
    // Stopping while connecting ends the session at once (onEnd already cleared the ref).
    if (sessionRef.current) setStatus('finishing')
  }, [])

  return { status, error, supported, start, stop }
}
