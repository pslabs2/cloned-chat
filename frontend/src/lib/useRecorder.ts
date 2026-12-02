import { useCallback, useEffect, useRef, useState } from 'react'

export type RecorderState = 'idle' | 'recording' | 'transcribing'

/** Records microphone audio and hands the finished clip to `onAudio`. */
export function useRecorder(onAudio: (audio: Blob) => Promise<void>) {
  const [state, setState] = useState<RecorderState>('idle')
  const recorderRef = useRef<MediaRecorder | null>(null)

  const start = useCallback(async () => {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    const recorder = new MediaRecorder(stream)
    const chunks: Blob[] = []
    recorder.ondataavailable = (e) => e.data.size > 0 && chunks.push(e.data)
    recorder.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop())
      recorderRef.current = null
      if (chunks.length === 0) return setState('idle')
      setState('transcribing')
      try {
        await onAudio(new Blob(chunks, { type: recorder.mimeType }))
      } finally {
        setState('idle')
      }
    }
    recorderRef.current = recorder
    recorder.start()
    setState('recording')
  }, [onAudio])

  const stop = useCallback(() => recorderRef.current?.stop(), [])

  // Release the microphone if the component unmounts mid-recording.
  useEffect(() => () => recorderRef.current?.stream.getTracks().forEach((t) => t.stop()), [])

  const supported = typeof MediaRecorder !== 'undefined' && !!navigator.mediaDevices?.getUserMedia
  return { state, start, stop, supported }
}
