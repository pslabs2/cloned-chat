import { useCallback, useEffect, useRef, useState } from 'react'
import { transcribeAudio } from './api'

export type TranscribeStatus = 'idle' | 'recording' | 'transcribing'

/** Records from the microphone and transcribes the recording with the backend's Whisper. */
export function useTranscribe(onText: (text: string) => void) {
  const [status, setStatus] = useState<TranscribeStatus>('idle')
  const [error, setError] = useState<string | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const abortRef = useRef<AbortController | null>(null)
  const startingRef = useRef(false)

  const supported =
    typeof window !== 'undefined' &&
    typeof MediaRecorder !== 'undefined' &&
    !!navigator.mediaDevices?.getUserMedia

  const start = useCallback(async () => {
    if (recorderRef.current || startingRef.current) return
    startingRef.current = true
    setError(null)
    let stream: MediaStream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch {
      setError('Microphone access was denied.')
      return
    } finally {
      startingRef.current = false
    }

    const recorder = new MediaRecorder(stream)
    const chunks: Blob[] = []
    recorder.ondataavailable = (e) => e.data.size > 0 && chunks.push(e.data)
    recorder.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop())
      recorderRef.current = null
      const audio = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' })
      if (audio.size === 0) {
        setStatus('idle')
        return
      }
      setStatus('transcribing')
      const controller = new AbortController()
      abortRef.current = controller
      try {
        const text = await transcribeAudio(audio, controller.signal)
        if (text) onText(text)
      } catch (err) {
        if ((err as Error).name !== 'AbortError') setError((err as Error).message)
      } finally {
        abortRef.current = null
        setStatus('idle')
      }
    }
    recorderRef.current = recorder
    recorder.start()
    setStatus('recording')
  }, [onText])

  const stop = useCallback(() => {
    if (recorderRef.current?.state === 'recording') recorderRef.current.stop()
  }, [])

  // Release the microphone and cancel pending uploads on unmount.
  useEffect(
    () => () => {
      const recorder = recorderRef.current
      if (recorder) {
        recorder.onstop = null
        if (recorder.state !== 'inactive') recorder.stop()
        recorder.stream.getTracks().forEach((t) => t.stop())
      }
      abortRef.current?.abort()
    },
    [],
  )

  return { status, error, supported, start, stop }
}
