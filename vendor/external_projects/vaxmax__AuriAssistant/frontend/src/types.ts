export interface Conversation {
  id: number
  title: string
  language: string
  llm_model_id: string | null
  stt_model_id: string | null
  tts_model_id: string | null
  tts_voice: string | null
  system_prompt: string | null
  temperature: number
  top_p: number
  max_tokens: number
  created_at: string
  updated_at: string
  message_count?: number
}

export interface ConversationCreate {
  title?: string
  language?: string
  llm_model_id?: string
  stt_model_id?: string
  tts_model_id?: string
  tts_voice?: string
  system_prompt?: string
  temperature?: number
  top_p?: number
  max_tokens?: number
}

export interface ConversationUpdate {
  title?: string | null
  language?: string | null
  llm_model_id?: string | null
  stt_model_id?: string | null
  tts_model_id?: string | null
  tts_voice?: string | null
  system_prompt?: string | null
  temperature?: number | null
  top_p?: number | null
  max_tokens?: number | null
}

export interface Message {
  id: number
  conversation_id: number
  role: 'user' | 'assistant' | 'system' | 'tool'
  content: string
  tokens_in: number
  tokens_out: number
  latency_ms: number
  created_at: string
}

export interface ChatRequest {
  message: string
  conversation_id?: number | null
  language?: string | null
  llm_model_id?: string | null
  system_prompt?: string | null
  temperature?: number | null
  top_p?: number | null
  max_tokens?: number | null
}

export interface ChatResponse {
  conversation_id: number
  message: {
    role: string
    content: string
    tokens_in: number
    tokens_out: number
    latency_ms: number
  }
}

export interface LLMModel {
  id: string
  loaded: boolean
}

export interface VoiceInfo {
  id: string
  name: string
}