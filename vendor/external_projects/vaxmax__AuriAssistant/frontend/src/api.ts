import type {
  Conversation,
  ConversationCreate,
  ConversationUpdate,
  Message,
  ChatRequest,
  ChatResponse,
  LLMModel,
  VoiceInfo,
} from './types'

const API_BASE = '/api'

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const { headers: customHeaders, ...restOptions } = options ?? {}
  const res = await fetch(`${API_BASE}${path}`, {
    ...restOptions,
    headers: { 'Content-Type': 'application/json', ...customHeaders },
  })
  if (!res.ok) {
    const body = await res.text()
    throw new Error(`API ${res.status}: ${body}`)
  }
  if (res.status === 204) return undefined as T
  return res.json()
}

export const api = {
  conversations: {
    list(limit = 50, offset = 0): Promise<{ conversations: Conversation[]; total: number }> {
      return request(`/conversations?limit=${limit}&offset=${offset}`)
    },
    get(id: number): Promise<Conversation> {
      return request(`/conversations/${id}`)
    },
    create(data: ConversationCreate): Promise<Conversation> {
      return request(`/conversations`, { method: 'POST', body: JSON.stringify(data) })
    },
    update(id: number, data: ConversationUpdate): Promise<Conversation> {
      return request(`/conversations/${id}`, { method: 'PATCH', body: JSON.stringify(data) })
    },
    delete(id: number): Promise<void> {
      return request(`/conversations/${id}`, { method: 'DELETE' })
    },
    compact(id: number): Promise<Message> {
      return request(`/conversations/${id}/compact`, { method: 'POST' })
    },
  },

  messages: {
    list(conversationId: number, limit = 200, offset = 0): Promise<{ messages: Message[]; total: number }> {
      return request(`/conversations/${conversationId}/messages?limit=${limit}&offset=${offset}`)
    },
    delete(conversationId: number, messageId: number): Promise<void> {
      return request(`/conversations/${conversationId}/messages/${messageId}`, { method: 'DELETE' })
    },
  },

  chat: {
    completions(data: ChatRequest): Promise<ChatResponse> {
      return request(`/chat/completions`, { method: 'POST', body: JSON.stringify(data) })
    },
    wsUrl(): string {
      const proto = location.protocol === 'https:' ? 'wss:' : 'ws:'
      return `${proto}//${location.host}/api/chat/ws`
    },
  },

  audio: {
    async transcribe(file: File, language?: string): Promise<{ text: string; language: string | null; latency_ms: number }> {
      const form = new FormData()
      form.append('file', file)
      if (language) form.append('language', language)
      const res = await fetch(`${API_BASE}/audio/transcribe`, { method: 'POST', body: form })
      if (!res.ok) throw new Error(`STT ${res.status}`)
      return res.json()
    },
    async synthesize(text: string, voice = 'ef_dora', language = 'es', speed = 1.0): Promise<Blob> {
      const res = await fetch(`${API_BASE}/audio/synthesize`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, voice, language, speed }),
      })
      if (!res.ok) throw new Error(`TTS ${res.status}`)
      return res.blob()
    },
    synthesizeStream(text: string, voice = 'ef_dora', language = 'es', speed = 1.0): Promise<Response> {
      return fetch(`${API_BASE}/audio/synthesize/stream`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, voice, language, speed }),
      })
    },
    voices(): Promise<VoiceInfo[]> {
      return request(`/audio/voices`)
    },
  },

  models: {
    llm(): Promise<{ models: LLMModel[] }> {
      return request(`/models/llm`)
    },
    loadModel(modelId: string): Promise<{ model_id: string; loaded: boolean }> {
      return request(`/models/llm/load`, { method: 'POST', body: JSON.stringify({ model_id: modelId }) })
    },
    unloadModel(): Promise<{ unloaded: boolean }> {
      return request(`/models/llm/unload`, { method: 'POST' })
    },
    llmHealth(): Promise<{ status: string }> {
      return request(`/models/llm/health`)
    },
    stt(): Promise<{ available: boolean; default: string }> {
      return request(`/models/stt`)
    },
    sttHealth(): Promise<{ status: string }> {
      return request(`/audio/stt/health`)
    },
    tts(): Promise<{ available: boolean; default_voice: string; voices: VoiceInfo[] }> {
      return request(`/models/tts`)
    },
    ttsHealth(): Promise<{ status: string }> {
      return request(`/audio/tts/health`)
    },
  },
}