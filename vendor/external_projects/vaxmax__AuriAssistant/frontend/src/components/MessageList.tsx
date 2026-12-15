import { useRef, useEffect, useCallback, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { Volume2, Square, Copy, Check, Trash2, Loader2, ChevronDown, Brain } from 'lucide-react'
import { stripMarkdown, parseThinkBlocks } from '../utils/markdown'
import { useLanguage } from '../hooks/useLanguage'
import type { Message } from '../types'

interface MessageListProps {
  messages: Message[]
  streamingContent: string | null
  streamingThinking: string | null
  isThinkingPhase: boolean
  liveThinkSecs: number | null
  thinkDurations: Record<number, number>
  modelLoading?: boolean
  ttsVoice: string
  ttsLanguage: string
  playingMessageId: number | null
  onSpeak: (messageId: number, text: string, voice: string, language: string) => void
  onStopTts: () => void
  onDeleteMessage: (messageId: number) => void
}

export function MessageList({
  messages,
  streamingContent,
  streamingThinking,
  isThinkingPhase,
  liveThinkSecs,
  thinkDurations,
  modelLoading,
  ttsVoice,
  ttsLanguage,
  playingMessageId,
  onSpeak,
  onStopTts,
  onDeleteMessage,
}: MessageListProps) {
  const bottomRef = useRef<HTMLDivElement>(null)
  const scrollTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const isStreaming = !!(streamingContent || streamingThinking || isThinkingPhase)

  useEffect(() => {
    if (scrollTimerRef.current) clearTimeout(scrollTimerRef.current)
    scrollTimerRef.current = setTimeout(() => {
      bottomRef.current?.scrollIntoView({ behavior: isStreaming ? 'auto' : 'smooth' })
    }, isStreaming ? 50 : 0)
    return () => {
      if (scrollTimerRef.current) clearTimeout(scrollTimerRef.current)
    }
  }, [messages, streamingContent, streamingThinking, isStreaming])

  return (
    <div className="flex-1 overflow-y-auto px-4 py-6">
      <div className="max-w-3xl mx-auto space-y-6">
        {messages.length === 0 && !isStreaming && !modelLoading && (
          <WelcomeScreen />
        )}
        {modelLoading && (
          <div className="flex items-center gap-3 animate-fade-in">
            <div className="w-8 h-8 rounded-full bg-accent/20 flex items-center justify-center shrink-0 mt-0.5">
              <span className="text-accent text-xs font-bold">A</span>
            </div>
            <div className="flex items-center gap-2 text-text-muted text-sm">
              <div className="w-4 h-4 border-2 border-accent border-t-transparent rounded-full animate-spin" />
              <LoadingLabel />
            </div>
          </div>
        )}
        {messages.map((msg) => (
          <MessageBubble
            key={msg.id}
            message={msg}
            ttsVoice={ttsVoice}
            ttsLanguage={ttsLanguage}
            isPlaying={playingMessageId === msg.id}
            onSpeak={onSpeak}
            onStopTts={onStopTts}
            onDelete={onDeleteMessage}
            thinkDurationS={thinkDurations[msg.id]}
          />
        ))}
        {isStreaming && (
          <div className="flex gap-3 animate-fade-in">
            <div className="w-8 h-8 rounded-full bg-accent/20 flex items-center justify-center shrink-0 mt-0.5">
              <span className="text-accent text-xs font-bold">A</span>
            </div>
            <div className="flex-1 min-w-0">
              {streamingThinking && (
                <ThinkingBlock
                  thinking={streamingThinking}
                  isLive={isThinkingPhase}
                  durationS={liveThinkSecs}
                />
              )}
              {streamingContent && (
                <div className="prose-container text-text-primary">
                  <ReactMarkdown remarkPlugins={[remarkGfm]}>
                    {streamingContent}
                  </ReactMarkdown>
                </div>
              )}
              <TypingIndicator />
            </div>
          </div>
        )}
      </div>
      <div ref={bottomRef} />
    </div>
  )
}

function ThinkingBlock({
  thinking,
  isLive,
  durationS,
}: {
  thinking: string
  isLive?: boolean
  durationS?: number | null
}) {
  const [expanded, setExpanded] = useState(false)
  const { t } = useLanguage()
  const contentRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (isLive && expanded && contentRef.current) {
      contentRef.current.scrollTop = contentRef.current.scrollHeight
    }
  }, [thinking, isLive, expanded])

  return (
    <div className="mb-3">
      <button
        onClick={() => setExpanded((e) => !e)}
        className="flex items-center gap-1.5 text-xs text-text-muted hover:text-text-secondary transition-colors"
      >
        {isLive ? (
          <>
            <Loader2 size={11} className="animate-spin text-accent" />
            <span className="text-accent font-medium">{t('msg.thinking')}</span>
          </>
        ) : (
          <>
            <Brain size={11} />
            <span>
              {durationS != null ? t('msg.thoughtFor', { s: durationS }) : t('msg.reasoning')}
            </span>
            <ChevronDown
              size={11}
              className={`transition-transform duration-200 ${expanded ? 'rotate-180' : ''}`}
            />
          </>
        )}
      </button>
      {expanded && (
        <div
          ref={contentRef}
          className="mt-2 pl-3 border-l-2 border-border text-xs text-text-muted leading-relaxed whitespace-pre-wrap max-h-48 overflow-y-auto font-mono"
        >
          {thinking}
        </div>
      )}
    </div>
  )
}

function LoadingLabel() {
  const { t } = useLanguage()
  return <>{t('msg.loadingModel')}</>
}

function WelcomeScreen() {
  const { t } = useLanguage()

  const suggestions = [
    t('app.suggestion.explain'),
    t('app.suggestion.help'),
    t('app.suggestion.summarize'),
    t('app.suggestion.code'),
  ]

  return (
    <div className="flex flex-col items-center justify-center h-full min-h-[50vh] text-center">
      <div className="w-16 h-16 rounded-2xl bg-accent/15 flex items-center justify-center mb-6">
        <span className="text-3xl">&#10022;</span>
      </div>
      <h2 className="text-2xl font-semibold text-text-primary mb-2">{t('app.title')}</h2>
      <p className="text-text-secondary max-w-md">
        {t('app.subtitle')}
      </p>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mt-8 max-w-lg w-full">
        {suggestions.map((suggestion) => (
          <div
            key={suggestion}
            className="px-4 py-3 rounded-xl bg-bg-tertiary hover:bg-bg-hover text-text-secondary hover:text-text-primary text-sm cursor-default transition-colors border border-border/50"
          >
            {suggestion}
          </div>
        ))}
      </div>
    </div>
  )
}

function MessageBubble({
  message,
  ttsVoice,
  ttsLanguage,
  isPlaying,
  onSpeak,
  onStopTts,
  onDelete,
  thinkDurationS,
}: {
  message: Message
  ttsVoice: string
  ttsLanguage: string
  isPlaying: boolean
  onSpeak: (messageId: number, text: string, voice: string, language: string) => void
  onStopTts: () => void
  onDelete: (messageId: number) => void
  thinkDurationS?: number
}) {
  const { t } = useLanguage()
  const isUser = message.role === 'user'
  const isSystem = message.role === 'system'
  const [copied, setCopied] = useState(false)
  const copiedTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)

  const { thinking, content } = parseThinkBlocks(message.content)
  const displayContent = content || message.content

  useEffect(() => {
    return () => {
      if (copiedTimerRef.current) clearTimeout(copiedTimerRef.current)
    }
  }, [])

  const handleCopy = useCallback(async () => {
    await navigator.clipboard.writeText(displayContent)
    setCopied(true)
    if (copiedTimerRef.current) clearTimeout(copiedTimerRef.current)
    copiedTimerRef.current = setTimeout(() => setCopied(false), 2000)
  }, [displayContent])

  const handleSpeak = useCallback(() => {
    if (isPlaying) {
      onStopTts()
    } else {
      onSpeak(message.id, stripMarkdown(displayContent), ttsVoice, ttsLanguage)
    }
  }, [isPlaying, message.id, displayContent, ttsVoice, ttsLanguage, onSpeak, onStopTts])

  return (
    <div className={`flex gap-3 animate-fade-in group ${isUser ? 'flex-row-reverse' : ''}`}>
      <div
        className={`w-8 h-8 rounded-full flex items-center justify-center shrink-0 mt-0.5 ${
          isSystem
            ? 'bg-amber-500/20'
            : isUser
              ? 'bg-blue-500/20'
              : 'bg-accent/20'
        }`}
      >
        <span className={`text-xs font-bold ${isSystem ? 'text-amber-400' : isUser ? 'text-blue-400' : 'text-accent'}`}>
          {isSystem ? 'S' : isUser ? t('msg.you') : 'A'}
        </span>
      </div>

      <div className={`flex-1 min-w-0 ${isUser ? 'flex flex-col items-end' : ''}`}>
        {isUser ? (
          <div className="bg-user-bubble border border-border/50 rounded-2xl rounded-tr-sm px-4 py-3 max-w-[85%]">
            <div className="text-text-primary text-sm leading-relaxed">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {message.content}
              </ReactMarkdown>
            </div>
          </div>
        ) : (
          <div className="max-w-[85%]">
            {thinking && (
              <ThinkingBlock
                thinking={thinking}
                durationS={thinkDurationS}
              />
            )}
            <div className="prose-container text-text-primary">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {displayContent}
              </ReactMarkdown>
            </div>
          </div>
        )}

        <div className={`flex items-center gap-0.5 mt-1.5 ${isUser ? 'flex-row-reverse' : ''} opacity-0 group-hover:opacity-100 transition-opacity duration-150`}>
          {!isSystem && message.content && (
            <>
              <button
                onClick={handleSpeak}
                className="p-1 rounded hover:bg-bg-hover text-text-muted hover:text-text-primary transition-colors"
                title={isPlaying ? t('msg.stop') : t('msg.listen')}
              >
                {isPlaying ? <Square size={13} /> : <Volume2 size={13} />}
              </button>
              <button
                onClick={handleCopy}
                className="p-1 rounded hover:bg-bg-hover text-text-muted hover:text-text-primary transition-colors"
                title={t('msg.copy')}
              >
                {copied ? <Check size={13} /> : <Copy size={13} />}
              </button>
            </>
          )}
          <button
            onClick={() => onDelete(message.id)}
            className="p-1 rounded hover:bg-bg-hover text-text-muted hover:text-red-400 transition-colors"
            title={t('msg.delete')}
          >
            <Trash2 size={12} />
          </button>
          {message.latency_ms > 0 && (
            <span className="text-[11px] text-text-muted ml-1">
              {message.latency_ms > 1000
                ? `${(message.latency_ms / 1000).toFixed(1)}s`
                : `${message.latency_ms}ms`}
            </span>
          )}
        </div>
      </div>
    </div>
  )
}

function TypingIndicator() {
  return (
    <div className="flex items-center gap-1 mt-2">
      <div className="typing-dot w-1.5 h-1.5 rounded-full bg-accent" />
      <div className="typing-dot w-1.5 h-1.5 rounded-full bg-accent" />
      <div className="typing-dot w-1.5 h-1.5 rounded-full bg-accent" />
    </div>
  )
}
