export type StreamDelta =
  | { type: 'info'; conversation_id: number | null }
  | { type: 'token'; content: string | null }
  | { type: 'done'; latency_ms: number | null; conversation_id?: number }
  | { type: 'error'; content: string | null }