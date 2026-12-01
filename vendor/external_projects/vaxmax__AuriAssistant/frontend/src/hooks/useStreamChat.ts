import { useState, useCallback, useRef, useEffect } from 'react'
import { api } from '../api'
import type { StreamDelta } from './types'

interface UseStreamChatOptions {
  onInfo?: (conversationId: number) => void
  onToken?: (token: string) => void
  onDone?: (latencyMs: number) => void
  onError?: (error: string) => void
}

export function useStreamChat(opts: UseStreamChatOptions = {}) {
  const [isStreaming, setIsStreaming] = useState(false)
  const wsRef = useRef<WebSocket | null>(null)
  const abortRef = useRef(false)
  const optsRef = useRef(opts)
  optsRef.current = opts

  const send = useCallback((payload: Record<string, unknown>) => {
    return new Promise<void>((resolve, reject) => {
      if (wsRef.current) {
        wsRef.current.close()
        wsRef.current = null
      }

      abortRef.current = false
      setIsStreaming(true)

      const ws = new WebSocket(api.chat.wsUrl())
      wsRef.current = ws

      ws.onopen = () => {
        ws.send(JSON.stringify(payload))
        resolve()
      }

      ws.onmessage = (e) => {
        if (abortRef.current) return
        try {
          const delta: StreamDelta = JSON.parse(e.data)
          const { onInfo, onToken, onDone, onError } = optsRef.current
          switch (delta.type) {
            case 'info':
              if (delta.conversation_id != null) onInfo?.(delta.conversation_id)
              break
            case 'token':
              if (delta.content) onToken?.(delta.content)
              break
            case 'done':
              setIsStreaming(false)
              onDone?.(delta.latency_ms ?? 0)
              ws.close()
              break
            case 'error':
              setIsStreaming(false)
              onError?.(delta.content ?? 'Unknown error')
              ws.close()
              break
          }
        } catch {
          // ignore parse errors
        }
      }

      ws.onerror = () => {
        if (!abortRef.current) {
          optsRef.current.onError?.('Connection error')
        }
        setIsStreaming(false)
        wsRef.current = null
        reject(new Error('WebSocket error'))
      }

      ws.onclose = () => {
        if (wsRef.current === ws) {
          setIsStreaming(false)
          wsRef.current = null
        }
      }
    })
  }, [])

  const abort = useCallback(() => {
    abortRef.current = true
    if (wsRef.current) {
      wsRef.current.close()
      wsRef.current = null
    }
    setIsStreaming(false)
  }, [])

  useEffect(() => {
    return () => {
      if (wsRef.current) {
        wsRef.current.close()
        wsRef.current = null
      }
    }
  }, [])

  return { send, abort, isStreaming }
}