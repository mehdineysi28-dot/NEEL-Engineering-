import { useState, useCallback, useRef, useEffect } from 'react'
import { api } from '../api'

const TTS_SAMPLE_RATE = 24000

async function collectStreamPcm(res: Response, signal: AbortSignal): Promise<Float32Array> {
  const reader = res.body!.getReader()
  const chunks: Float32Array[] = []
  let totalSamples = 0
  let carry = new Uint8Array(0)

  try {
    while (true) {
      if (signal.aborted) break
      const { done, value } = await reader.read()
      if (done) break

      const merged = new Uint8Array(carry.length + value.byteLength)
      merged.set(carry)
      merged.set(value, carry.length)

      const floatCount = Math.floor(merged.length / 4)
      if (floatCount > 0) {
        const samples = new Float32Array(floatCount)
        new Uint8Array(samples.buffer).set(merged.subarray(0, floatCount * 4))
        chunks.push(samples)
        totalSamples += floatCount
        carry = merged.slice(floatCount * 4)
      } else {
        carry = merged
      }
    }

    if (carry.length > 0) {
      const padded = new Uint8Array(4)
      padded.set(carry)
      const last = new Float32Array(1)
      new Uint8Array(last.buffer).set(padded.subarray(0, 4))
      chunks.push(last)
      totalSamples += 1
    }
  } finally {
    reader.cancel()
  }

  const result = new Float32Array(totalSamples)
  let offset = 0
  for (const chunk of chunks) {
    result.set(chunk, offset)
    offset += chunk.length
  }
  return result
}

async function playPcmAudio(
  pcmData: Float32Array,
  audioCtx: AudioContext,
  signal: AbortSignal,
): Promise<void> {
  return new Promise((resolve) => {
    const buffer = audioCtx.createBuffer(1, pcmData.length, TTS_SAMPLE_RATE)
    buffer.getChannelData(0).set(pcmData)

    const source = audioCtx.createBufferSource()
    source.buffer = buffer
    source.connect(audioCtx.destination)

    if (signal.aborted) {
      source.disconnect()
      resolve()
      return
    }

    const onEnded = () => {
      source.removeEventListener('ended', onEnded)
      resolve()
    }
    source.addEventListener('ended', onEnded)

    signal.addEventListener('abort', () => {
      try { source.stop() } catch {}
      source.removeEventListener('ended', onEnded)
      resolve()
    }, { once: true })

    source.start()
  })
}

export function useAudioRecorder(language?: string) {
  const [isRecording, setIsRecording] = useState(false)
  const [isTranscribing, setIsTranscribing] = useState(false)
  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const chunksRef = useRef<Blob[]>([])

  useEffect(() => {
    return () => {
      if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
        mediaRecorderRef.current.stream.getTracks().forEach((t) => t.stop())
        mediaRecorderRef.current.stop()
      }
      mediaRecorderRef.current = null
    }
  }, [])

  const startRecording = useCallback(async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus'
        : MediaRecorder.isTypeSupported('audio/webm')
          ? 'audio/webm'
          : 'audio/ogg'
      const mediaRecorder = new MediaRecorder(stream, { mimeType })
      chunksRef.current = []

      mediaRecorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data)
      }

      mediaRecorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop())
      }

      mediaRecorderRef.current = mediaRecorder
      mediaRecorder.start()
      setIsRecording(true)
    } catch (err) {
      console.error('Microphone access denied:', err)
      throw err
    }
  }, [])

  const stopRecording = useCallback(async (): Promise<string | null> => {
    const mediaRecorder = mediaRecorderRef.current
    if (!mediaRecorder || mediaRecorder.state === 'inactive') {
      setIsRecording(false)
      return null
    }

    setIsTranscribing(true)

    const stream = mediaRecorder.stream

    return new Promise((resolve) => {
      mediaRecorder.onstop = async () => {
        const allChunks = [...chunksRef.current]
        const mimeType = mediaRecorder.mimeType || 'audio/webm'
        const blob = new Blob(allChunks, { type: mimeType })
        stream.getTracks().forEach((t) => t.stop())
        setIsRecording(false)
        chunksRef.current = []
        mediaRecorderRef.current = null

        if (blob.size < 1000) {
          setIsTranscribing(false)
          resolve(null)
          return
        }

        try {
          const ext = mimeType.includes('ogg') ? 'ogg' : 'webm'
          const file = new File([blob], `recording.${ext}`, { type: mimeType })
          const result = await api.audio.transcribe(file, language)
          setIsTranscribing(false)
          resolve(result.text || null)
        } catch (err) {
          console.error('Transcription failed:', err)
          setIsTranscribing(false)
          resolve(null)
        }
      }
      mediaRecorder.stop()
    })
  }, [language])

  const cancelRecording = useCallback(() => {
    const mediaRecorder = mediaRecorderRef.current
    if (mediaRecorder && mediaRecorder.state !== 'inactive') {
      mediaRecorder.stream.getTracks().forEach((t) => t.stop())
      mediaRecorder.stop()
    }
    mediaRecorderRef.current = null
    chunksRef.current = []
    setIsRecording(false)
    setIsTranscribing(false)
  }, [])

  return { isRecording, isTranscribing, startRecording, stopRecording, cancelRecording }
}

export function useMessageTTS() {
  const [playingId, setPlayingId] = useState<number | null>(null)
  const audioContextRef = useRef<AudioContext | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  const stop = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort()
      abortRef.current = null
    }
    if (audioContextRef.current) {
      audioContextRef.current.close()
      audioContextRef.current = null
    }
    setPlayingId(null)
  }, [])

  useEffect(() => {
    return () => { stop() }
  }, [stop])

  const speak = useCallback(
    async (messageId: number, text: string, voice = 'ef_dora', language = 'es') => {
      stop()

      const abortController = new AbortController()
      abortRef.current = abortController

      try {
        const res = await api.audio.synthesizeStream(text, voice, language)
        if (!res.ok) throw new Error(`TTS ${res.status}`)
        if (!res.body) throw new Error('No stream body')

        setPlayingId(messageId)

        const pcmData = await collectStreamPcm(res, abortController.signal)
        if (abortController.signal.aborted) return

        const audioCtx = new AudioContext({ sampleRate: TTS_SAMPLE_RATE })
        audioContextRef.current = audioCtx
        await playPcmAudio(pcmData, audioCtx, abortController.signal)
      } catch (err) {
        if (abortController.signal.aborted) return
        console.error('TTS streaming failed:', err)
        try {
          const blob = await api.audio.synthesize(text, voice, language)
          const url = URL.createObjectURL(blob)
          const audio = new Audio(url)
          setPlayingId(messageId)
          await new Promise<void>((resolvePlayback) => {
            const abortListener = () => {
              audio.pause()
              audio.src = ''
              URL.revokeObjectURL(url)
              abortController.signal.removeEventListener('abort', abortListener)
              resolvePlayback()
            }
            abortController.signal.addEventListener('abort', abortListener, { once: true })
            audio.onended = () => {
              URL.revokeObjectURL(url)
              abortController.signal.removeEventListener('abort', abortListener)
              resolvePlayback()
            }
            audio.play().catch(() => resolvePlayback())
          })
        } catch (fallbackErr) {
          console.error('TTS fallback also failed:', fallbackErr)
        }
      } finally {
        if (!abortController.signal.aborted) {
          setPlayingId(null)
          abortRef.current = null
        }
      }
    },
    [stop],
  )

  return { speak, stop, playingId }
}

export function useTTS() {
  const [playing, setPlaying] = useState<string | null>(null)
  const audioContextRef = useRef<AudioContext | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  const stop = useCallback(() => {
    if (abortRef.current) {
      abortRef.current.abort()
      abortRef.current = null
    }
    if (audioContextRef.current) {
      audioContextRef.current.close()
      audioContextRef.current = null
    }
    setPlaying(null)
  }, [])

  useEffect(() => {
    return () => { stop() }
  }, [stop])

  const speak = useCallback(
    async (text: string, voice = 'ef_dora', language = 'es') => {
      stop()

      const abortController = new AbortController()
      abortRef.current = abortController

      try {
        const res = await api.audio.synthesizeStream(text, voice, language)
        if (!res.ok) throw new Error(`TTS ${res.status}`)
        if (!res.body) throw new Error('No stream body')

        setPlaying(text.slice(0, 50))

        const pcmData = await collectStreamPcm(res, abortController.signal)
        if (abortController.signal.aborted) return

        const audioCtx = new AudioContext({ sampleRate: TTS_SAMPLE_RATE })
        audioContextRef.current = audioCtx
        await playPcmAudio(pcmData, audioCtx, abortController.signal)
      } catch (err) {
        if (abortController.signal.aborted) return
        console.error('TTS streaming failed:', err)
        try {
          const blob = await api.audio.synthesize(text, voice, language)
          const url = URL.createObjectURL(blob)
          const audio = new Audio(url)
          setPlaying(text.slice(0, 50))
          await new Promise<void>((resolvePlayback) => {
            const abortListener = () => {
              audio.pause()
              audio.src = ''
              URL.revokeObjectURL(url)
              abortController.signal.removeEventListener('abort', abortListener)
              resolvePlayback()
            }
            abortController.signal.addEventListener('abort', abortListener, { once: true })
            audio.onended = () => {
              URL.revokeObjectURL(url)
              abortController.signal.removeEventListener('abort', abortListener)
              resolvePlayback()
            }
            audio.play().catch(() => resolvePlayback())
          })
        } catch (fallbackErr) {
          console.error('TTS fallback also failed:', fallbackErr)
        }
      } finally {
        if (!abortController.signal.aborted) {
          setPlaying(null)
          abortRef.current = null
        }
      }
    },
    [stop],
  )

  return { speak, stop, playing }
}