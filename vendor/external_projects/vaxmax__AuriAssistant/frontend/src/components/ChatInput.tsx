import { useState, useRef, useEffect } from 'react'
import { Send, Mic, Square, Loader2, AlertTriangle } from 'lucide-react'
import { useLanguage } from '../hooks/useLanguage'

interface ChatInputProps {
  onSend: (message: string) => void
  onStop: () => void
  isStreaming: boolean
  isRecording: boolean
  isTranscribing: boolean
  onStartRecording: () => void
  onStopRecording: () => Promise<string | null>
  onCancelRecording: () => void
  disabled: boolean
  contextNearLimit: boolean
}

export function ChatInput({
  onSend,
  onStop,
  isStreaming,
  isRecording,
  isTranscribing,
  onStartRecording,
  onStopRecording,
  onCancelRecording,
  disabled,
  contextNearLimit,
}: ChatInputProps) {
  const { t } = useLanguage()
  const [input, setInput] = useState('')
  const textareaRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    if (!isStreaming && textareaRef.current) {
      textareaRef.current.focus()
    }
  }, [isStreaming])

  useEffect(() => {
    const el = textareaRef.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = Math.min(el.scrollHeight, 200) + 'px'
  }, [input])

  const handleSubmit = () => {
    const trimmed = input.trim()
    if (!trimmed || isStreaming || disabled) return
    onSend(trimmed)
    setInput('')
  }

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSubmit()
    }
  }

  const handleMicPointerDown = (e: React.PointerEvent) => {
    if (isStreaming || isTranscribing) return
    e.preventDefault()
    e.currentTarget.setPointerCapture(e.pointerId)
    onStartRecording()
  }

  const handleMicPointerUp = async () => {
    if (!isRecording || isTranscribing) return
    const text = await onStopRecording()
    if (text) {
      onSend(text)
    }
  }

  const handleMicPointerCancel = () => {
    onCancelRecording()
  }

  const placeholder = contextNearLimit
    ? t('chat.placeholderFullContext')
    : isStreaming
      ? t('chat.placeholderStreaming')
      : isTranscribing
        ? t('chat.placeholderTranscribing')
        : t('chat.placeholder')

  const micTitle = isRecording
    ? t('chat.micRelease')
    : isTranscribing
      ? t('chat.transcribing')
      : t('chat.micHold')

  return (
    <div className="border-t border-border bg-bg-secondary">
      <div className="max-w-3xl mx-auto px-4 py-3">
        <div className="flex items-end gap-2 bg-bg-tertiary rounded-2xl border border-border px-3 py-2">
          <textarea
            ref={textareaRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={placeholder}
            disabled={isStreaming || disabled || isTranscribing}
            rows={1}
            className="flex-1 bg-transparent text-text-primary placeholder:text-text-muted resize-none outline-none text-sm leading-relaxed max-h-[200px] py-1 disabled:opacity-50"
          />

          <div className="flex items-center gap-1 shrink-0 pb-0.5">
            <button
              onPointerDown={handleMicPointerDown}
              onPointerUp={handleMicPointerUp}
              onPointerCancel={handleMicPointerCancel}
              onLostPointerCapture={handleMicPointerCancel}
              className={`p-2 rounded-lg transition-colors select-none touch-none ${
                isRecording
                  ? 'bg-red-500/20 text-red-400 animate-pulse'
                  : isTranscribing
                    ? 'bg-accent/20 text-accent animate-pulse'
                    : 'text-text-muted hover:text-text-primary hover:bg-bg-hover'
              }`}
              disabled={isStreaming || isTranscribing || contextNearLimit}
              title={micTitle}
            >
              {isTranscribing ? <Loader2 size={18} className="animate-spin" /> : <Mic size={18} />}
            </button>

            {isStreaming ? (
              <button
                onClick={onStop}
                className="p-2 rounded-lg bg-danger/20 text-danger hover:bg-danger/30 transition-colors"
                title={t('chat.stop')}
              >
                <Square size={18} />
              </button>
            ) : (
              <button
                onClick={handleSubmit}
                disabled={!input.trim() || disabled}
                className={`p-2 rounded-lg transition-colors ${
                  input.trim() && !disabled
                    ? 'bg-accent hover:bg-accent-hover text-white'
                    : 'bg-bg-hover text-text-muted cursor-not-allowed'
                }`}
                title={t('chat.send')}
              >
                <Send size={18} />
              </button>
            )}
          </div>
        </div>

        <p className="text-[11px] text-text-muted text-center mt-2">
          {contextNearLimit ? (
            <span className="text-amber-400 flex items-center justify-center gap-1">
              <AlertTriangle size={12} />
              {t('context.footerWarning')}
            </span>
          ) : isRecording ? (
            t('chat.recording')
          ) : (
            t('chat.footerHint')
          )}
        </p>
      </div>
    </div>
  )
}
