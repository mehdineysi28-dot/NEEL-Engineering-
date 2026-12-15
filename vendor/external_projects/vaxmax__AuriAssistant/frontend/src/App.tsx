import { useState, useEffect, useCallback, useRef, useMemo } from 'react'
import { Menu, Loader2 } from 'lucide-react'
import { api } from './api'
import { useStreamChat } from './hooks/useStreamChat'
import { useAudioRecorder, useMessageTTS } from './hooks/useAudio'
import { useLanguage } from './hooks/useLanguage'
import { stripMarkdown, parseThinkBlocks, estimateContextSize, tokenizeEstimate } from './utils/markdown'
import type { Conversation, Message, LLMModel, VoiceInfo } from './types'
import { Sidebar } from './components/Sidebar'
import { MessageList } from './components/MessageList'
import { ChatInput } from './components/ChatInput'

const AUTO_TTS_KEY = 'auri_auto_tts'
const CONTEXT_WARN_THRESHOLD = 0.8

export default function App() {
  const { t } = useLanguage()
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [activeConvId, setActiveConvId] = useState<number | null>(null)
  const [messages, setMessages] = useState<Message[]>([])
  const [streamingContent, setStreamingContent] = useState<string | null>(null)
  const [llmModels, setLlmModels] = useState<LLMModel[]>([])
  const [voices, setVoices] = useState<VoiceInfo[]>([])
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [loadingConvs, setLoadingConvs] = useState(true)
  const [loadingMsgs, setLoadingMsgs] = useState(false)
  const [modelLoading, setModelLoading] = useState(false)
  const [compacting, setCompacting] = useState(false)
  const [autoTts, setAutoTts] = useState(() => {
    const saved = localStorage.getItem(AUTO_TTS_KEY)
    return saved === null ? true : saved === 'true'
  })

  const streamConvIdRef = useRef<number | null>(null)
  const autoTtsRef = useRef(autoTts)
  autoTtsRef.current = autoTts

  const [streamingThinking, setStreamingThinking] = useState<string | null>(null)
  const [isThinkingPhase, setIsThinkingPhase] = useState(false)
  const [liveThinkSecs, setLiveThinkSecs] = useState<number | null>(null)
  const [thinkDurations, setThinkDurations] = useState<Record<number, number>>({})
  const fullStreamRef = useRef<string>('')
  const thinkTimingRef = useRef<{ start: number | null; ended: boolean; duration: number | null }>({
    start: null, ended: false, duration: null,
  })

  const { speak: ttsSpeak, stop: ttsStop, playingId } = useMessageTTS()

  const contextInfo = useMemo(() => {
    if (!activeConvId) return null
    const conv = conversations.find((c) => c.id === activeConvId)
    if (!conv) return null

    const ctxSize = estimateContextSize(conv.llm_model_id ?? '')
    const usedTokens = messages.reduce((sum, m) => {
      if (m.tokens_in > 0) return sum + m.tokens_in + m.tokens_out
      return sum + tokenizeEstimate(m.content)
    }, 0)
    const pct = Math.min(usedTokens / ctxSize, 1)
    const nearLimit = pct >= CONTEXT_WARN_THRESHOLD

    return { ctxSize, usedTokens, pct, nearLimit }
  }, [activeConvId, conversations, messages])

  const { send, abort, isStreaming } = useStreamChat({
    onInfo: (convId) => {
      streamConvIdRef.current = convId
      if (!activeConvId) setActiveConvId(convId)
    },
    onToken: (token) => {
      fullStreamRef.current += token
      const parsed = parseThinkBlocks(fullStreamRef.current)

      if (parsed.isThinking && thinkTimingRef.current.start === null) {
        thinkTimingRef.current.start = Date.now()
      } else if (!parsed.isThinking && !thinkTimingRef.current.ended && thinkTimingRef.current.start !== null) {
        thinkTimingRef.current.ended = true
        thinkTimingRef.current.duration = Math.round((Date.now() - thinkTimingRef.current.start) / 1000)
        setLiveThinkSecs(thinkTimingRef.current.duration)
      }

      setIsThinkingPhase(parsed.isThinking)
      setStreamingThinking(parsed.thinking || null)
      setStreamingContent(parsed.content || null)
    },
    onDone: (_latencyMs) => {
      setStreamingContent(null)
      setStreamingThinking(null)
      setIsThinkingPhase(false)
      setLiveThinkSecs(null)
      const capturedDuration = thinkTimingRef.current.duration
      thinkTimingRef.current = { start: null, ended: false, duration: null }
      fullStreamRef.current = ''

      const convId = streamConvIdRef.current ?? activeConvId
      streamConvIdRef.current = null
      if (convId) {
        loadMessages(convId).then((msgs) => {
          if (capturedDuration !== null && msgs?.length) {
            const lastAssistant = [...msgs].reverse().find((m: Message) => m.role === 'assistant')
            if (lastAssistant) {
              setThinkDurations((prev) => ({ ...prev, [lastAssistant.id]: capturedDuration }))
            }
          }
          if (autoTtsRef.current && msgs) {
            const assistantMsgs = msgs.filter((m: Message) => m.role === 'assistant')
            const lastMsg = assistantMsgs[assistantMsgs.length - 1]
            if (lastMsg) {
              const conv = conversations.find((c) => c.id === convId)
              const plainText = stripMarkdown(parseThinkBlocks(lastMsg.content).content)
              if (plainText) {
                ttsSpeak(lastMsg.id, plainText, conv?.tts_voice || 'ef_dora', conv?.language || 'es')
              }
            }
          }
        })
        loadConversations()
      }
    },
    onError: (error) => {
      console.error('Stream error:', error)
      setStreamingContent(null)
      setStreamingThinking(null)
      setIsThinkingPhase(false)
      setLiveThinkSecs(null)
      thinkTimingRef.current = { start: null, ended: false, duration: null }
      fullStreamRef.current = ''
      streamConvIdRef.current = null
    },
  })

  const { isRecording, isTranscribing, startRecording, stopRecording, cancelRecording } = useAudioRecorder(
    conversations.find((c) => c.id === activeConvId)?.language
  )

  const loadConversations = useCallback(async () => {
    try {
      const res = await api.conversations.list(100)
      setConversations(res.conversations)
    } catch (err) {
      console.error('Failed to load conversations:', err)
    } finally {
      setLoadingConvs(false)
    }
  }, [])

  const loadMessages = useCallback(async (convId: number): Promise<Message[]> => {
    setLoadingMsgs(true)
    try {
      const res = await api.messages.list(convId)
      setMessages(res.messages)
      return res.messages
    } catch (err) {
      console.error('Failed to load messages:', err)
      return []
    } finally {
      setLoadingMsgs(false)
    }
  }, [])

  const preloadModel = useCallback(async (modelId: string) => {
    if (!modelId) return
    setModelLoading(true)
    try {
      await api.models.loadModel(modelId)
    } catch (err) {
      console.error('Model preload failed:', err)
    } finally {
      setModelLoading(false)
    }
  }, [])

  useEffect(() => {
    loadConversations()
    api.models.llm().then((r) => {
      setLlmModels(r.models)
    }).catch(console.error)
    api.models.tts().then((r) => setVoices(r.voices)).catch(console.error)
  }, [loadConversations])

  const handleSelectConversation = (id: number) => {
    ttsStop()
    setActiveConvId(id)
    loadMessages(id).then(() => {
      const conv = conversations.find((c) => c.id === id)
      if (conv?.llm_model_id) {
        preloadModel(conv.llm_model_id)
      }
    })
  }

  const handleNewConversation = async () => {
    ttsStop()
    try {
      const convTitle = t('sidebar.new')
      const conv = await api.conversations.create({ title: convTitle })
      setConversations((prev) => [conv, ...prev])
      setActiveConvId(conv.id)
      setMessages([])
      if (conv.llm_model_id) {
        preloadModel(conv.llm_model_id)
      }
    } catch (err) {
      console.error('Failed to create conversation:', err)
    }
  }

  const handleDeleteConversation = async (id: number) => {
    try {
      await api.conversations.delete(id)
      setConversations((prev) => prev.filter((c) => c.id !== id))
      if (activeConvId === id) {
        setActiveConvId(null)
        setMessages([])
        ttsStop()
      }
    } catch (err) {
      console.error('Failed to delete conversation:', err)
    }
  }

  const handleSendMessage = async (text: string) => {
    ttsStop()
    fullStreamRef.current = ''
    thinkTimingRef.current = { start: null, ended: false, duration: null }
    const conv = conversations.find((c) => c.id === activeConvId)
    const tempUserMsg: Message = {
      id: parseInt(crypto.randomUUID().slice(0, 8), 16) || Date.now(),
      conversation_id: activeConvId ?? 0,
      role: 'user',
      content: text,
      tokens_in: 0,
      tokens_out: 0,
      latency_ms: 0,
      created_at: new Date().toISOString(),
    }
    setMessages((prev) => [...prev, tempUserMsg])

    try {
      await send({
        message: text,
        conversation_id: activeConvId ?? null,
        language: conv?.language,
        llm_model_id: conv?.llm_model_id || null,
        system_prompt: conv?.system_prompt || null,
        temperature: conv?.temperature,
        top_p: conv?.top_p,
        max_tokens: conv?.max_tokens,
      })
    } catch (err) {
      console.error('Send failed:', err)
      setMessages((prev) => prev.filter((m) => m.id !== tempUserMsg.id))
    }
  }

  const handleDeleteMessage = async (messageId: number) => {
    if (!activeConvId) return
    setMessages((prev) => prev.filter((m) => m.id !== messageId))
    try {
      await api.messages.delete(activeConvId, messageId)
      loadConversations()
    } catch (err) {
      console.error('Failed to delete message:', err)
      loadMessages(activeConvId)
    }
  }

  const handleCompact = async () => {
    if (!activeConvId || compacting) return
    setCompacting(true)
    try {
      await api.conversations.compact(activeConvId)
      await loadMessages(activeConvId)
      loadConversations()
    } catch (err) {
      console.error('Compact failed:', err)
    } finally {
      setCompacting(false)
    }
  }

  const handleSettingsChange = async (id: number, settings: Parameters<typeof api.conversations.update>[1]) => {
    try {
      const updated = await api.conversations.update(id, settings)
      setConversations((prev) => prev.map((c) => (c.id === id ? updated : c)))
    } catch (err) {
      console.error('Failed to update settings:', err)
      throw err
    }
  }

  const toggleAutoTts = () => {
    setAutoTts((prev) => {
      const next = !prev
      localStorage.setItem(AUTO_TTS_KEY, String(next))
      return next
    })
  }

  const activeConv = conversations.find((c) => c.id === activeConvId)

  const chatDisabled = !activeConvId || contextInfo?.nearLimit || isStreaming

  return (
    <div className="flex h-full w-full">
      <Sidebar
        conversations={conversations}
        activeId={activeConvId}
        onSelect={handleSelectConversation}
        onNew={handleNewConversation}
        onDelete={handleDeleteConversation}
        onSettingsChange={handleSettingsChange}
        llmModels={llmModels}
        voices={voices}
        collapsed={sidebarCollapsed}
        onToggleCollapse={() => setSidebarCollapsed(!sidebarCollapsed)}
        loading={loadingConvs}
        autoTts={autoTts}
        onToggleAutoTts={toggleAutoTts}
      />

      <div className="flex-1 flex flex-col min-w-0">
        <Header
          conv={activeConv}
          modelLoading={modelLoading}
          loadingMsgs={loadingMsgs}
          contextInfo={contextInfo}
          sidebarCollapsed={sidebarCollapsed}
          onToggleSidebar={() => setSidebarCollapsed(!sidebarCollapsed)}
        />

        {contextInfo?.nearLimit && activeConvId && (
          <div className="px-4 py-2 bg-amber-900/30 border-b border-amber-700/50 flex items-center justify-between gap-2">
            <span className="text-sm text-amber-300">
              {t('context.nearLimit', { pct: Math.round(contextInfo.pct * 100) })}
            </span>
            <button
              onClick={handleCompact}
              disabled={compacting}
              className="px-3 py-1 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-sm font-medium transition-colors disabled:opacity-50 shrink-0"
            >
              {compacting ? t('context.compacting') : t('context.compact')}
            </button>
          </div>
        )}

        <MessageList
          messages={messages}
          streamingContent={streamingContent}
          streamingThinking={streamingThinking}
          isThinkingPhase={isThinkingPhase}
          liveThinkSecs={liveThinkSecs}
          thinkDurations={thinkDurations}
          modelLoading={modelLoading}
          ttsVoice={activeConv?.tts_voice || 'ef_dora'}
          ttsLanguage={activeConv?.language || 'es'}
          playingMessageId={playingId}
          onSpeak={ttsSpeak}
          onStopTts={ttsStop}
          onDeleteMessage={handleDeleteMessage}
        />

        <ChatInput
          onSend={handleSendMessage}
          onStop={abort}
          isStreaming={isStreaming}
          isRecording={isRecording}
          isTranscribing={isTranscribing}
          onStartRecording={startRecording}
          onStopRecording={stopRecording}
          onCancelRecording={cancelRecording}
          disabled={chatDisabled}
          contextNearLimit={contextInfo?.nearLimit ?? false}
        />
      </div>
    </div>
  )
}

function Header({
  conv,
  modelLoading,
  loadingMsgs,
  contextInfo,
  sidebarCollapsed,
  onToggleSidebar,
}: {
  conv: Conversation | undefined
  modelLoading: boolean
  loadingMsgs: boolean
  contextInfo: { ctxSize: number; usedTokens: number; pct: number; nearLimit: boolean } | null
  sidebarCollapsed: boolean
  onToggleSidebar: () => void
}) {
  const { t } = useLanguage()

  const modelShort = conv?.llm_model_id?.split('-Q')[0].replace('Instruct', '').trimEnd() || t('app.title')

  return (
    <div className="flex items-center gap-3 px-4 py-3 border-b border-border bg-bg-secondary">
      {sidebarCollapsed && (
        <button
          onClick={onToggleSidebar}
          className="p-2 rounded-lg hover:bg-bg-hover text-text-muted hover:text-text-primary transition-colors"
          title={t('sidebar.expand')}
        >
          <Menu size={20} />
        </button>
      )}
      <div className="flex-1 min-w-0">
        <h1 className="text-sm font-medium text-text-primary truncate">
          {conv ? conv.title : t('app.title')}
        </h1>
        {conv && (
          <div className="flex items-center gap-2 text-[11px] text-text-muted">
            <span>{modelShort}</span>
            {conv.tts_voice && <span>· {conv.tts_voice}</span>}
            {modelLoading && (
              <span className="flex items-center gap-1 text-accent">
                <Loader2 size={10} className="animate-spin" />
                {t('header.modelLoading')}
              </span>
            )}
          </div>
        )}
      </div>
      {loadingMsgs && (
        <div className="text-xs text-text-muted animate-pulse">{t('header.loading')}</div>
      )}
      {contextInfo && (
        <ContextBar used={contextInfo.usedTokens} max={contextInfo.ctxSize} pct={contextInfo.pct} />
      )}
    </div>
  )
}

function ContextBar({ used, max, pct }: { used: number; max: number; pct: number }) {
  const pctStr = Math.round(pct * 100)
  const barColor = pct >= 0.9 ? 'bg-danger' : pct >= 0.7 ? 'bg-amber-500' : 'bg-accent'

  return (
    <div className="flex items-center gap-2 shrink-0">
      <div className="w-24 h-1.5 rounded-full bg-bg-tertiary overflow-hidden">
        <div
          className={`h-full rounded-full transition-all ${barColor}`}
          style={{ width: `${Math.min(pctStr, 100)}%` }}
        />
      </div>
      <span className="text-[10px] text-text-muted tabular-nums whitespace-nowrap">
        {used.toLocaleString()} / {max.toLocaleString()} tokens
      </span>
    </div>
  )
}
