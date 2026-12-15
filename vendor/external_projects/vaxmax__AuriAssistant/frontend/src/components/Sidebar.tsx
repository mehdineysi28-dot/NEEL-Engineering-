import { useState, useEffect } from 'react'
import {
  MessageSquare,
  Plus,
  Trash2,
  Settings,
  X,
  Check,
  ChevronLeft,
  ChevronRight,
  Volume2,
  VolumeX,
  Globe,
} from 'lucide-react'
import type { Conversation, ConversationUpdate, LLMModel, VoiceInfo } from '../types'
import { useTTS } from '../hooks/useAudio'
import { useLanguage } from '../hooks/useLanguage'
import { LANGUAGES } from '../i18n'
import type { Lang } from '../i18n'

interface SidebarProps {
  conversations: Conversation[]
  activeId: number | null
  onSelect: (id: number) => void
  onNew: () => void
  onDelete: (id: number) => void
  onSettingsChange: (id: number, settings: ConversationUpdate) => Promise<void>
  llmModels: LLMModel[]
  voices: VoiceInfo[]
  collapsed: boolean
  onToggleCollapse: () => void
  loading: boolean
  autoTts: boolean
  onToggleAutoTts: () => void
}

export function Sidebar({
  conversations,
  activeId,
  onSelect,
  onNew,
  onDelete,
  onSettingsChange,
  llmModels,
  voices,
  collapsed,
  onToggleCollapse,
  loading,
  autoTts,
  onToggleAutoTts,
}: SidebarProps) {
  const { t } = useLanguage()
  const [settingsOpen, setSettingsOpen] = useState<number | null>(null)
  const [confirmDelete, setConfirmDelete] = useState<number | null>(null)

  const settingsConv = conversations.find((c) => c.id === settingsOpen)

  if (collapsed) {
    return (
      <div className="flex flex-col h-full bg-bg-secondary border-r border-border w-14 shrink-0">
        <div className="flex flex-col items-center p-2 border-b border-border gap-1">
          <button
            onClick={onNew}
            className="p-2.5 rounded-lg bg-accent hover:bg-accent-hover text-white transition-colors"
            title={t('sidebar.new')}
          >
            <Plus size={18} />
          </button>
          <button
            onClick={onToggleCollapse}
            className="p-2.5 rounded-lg text-text-muted hover:bg-bg-hover hover:text-text-primary transition-colors"
            title={t('sidebar.expand')}
          >
            <ChevronRight size={18} />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto py-2">
          <CollapsedConversationList
            conversations={conversations}
            activeId={activeId}
            onSelect={onSelect}
          />
        </div>

        <div className="flex flex-col items-center p-2 border-t border-border gap-1">
          <LanguageIconButton />
          <button
            onClick={onToggleAutoTts}
            className={`p-2.5 rounded-lg transition-colors ${
              autoTts
                ? 'bg-accent/10 text-accent hover:bg-accent/20'
                : 'text-text-muted hover:bg-bg-hover hover:text-text-primary'
            }`}
            title={autoTts ? t('sidebar.autoVoice') : t('sidebar.manualVoice')}
          >
            {autoTts ? <Volume2 size={18} /> : <VolumeX size={18} />}
          </button>
        </div>

        {settingsConv && (
          <SettingsPanel
            key={settingsConv.id}
            conversation={settingsConv}
            llmModels={llmModels}
            voices={voices}
            onClose={() => setSettingsOpen(null)}
            onSave={async (settings) => {
              await onSettingsChange(settingsConv.id, settings)
            }}
          />
        )}
      </div>
    )
  }

  return (
    <div className="flex flex-col h-full bg-bg-secondary border-r border-border w-72 shrink-0 transition-all duration-300">
      <div className="p-3 border-b border-border">
        <button
          onClick={onNew}
          className="w-full flex items-center gap-2 px-3 py-2.5 rounded-lg bg-accent hover:bg-accent-hover text-white font-medium transition-colors"
        >
          <Plus size={18} />
          {t('sidebar.new')}
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        {conversations.map((conv) => (
          <div
            key={conv.id}
            className={`group flex items-center gap-2 px-3 py-2.5 rounded-lg cursor-pointer transition-colors ${
              conv.id === activeId
                ? 'bg-bg-active text-text-primary'
                : 'text-text-secondary hover:bg-bg-hover hover:text-text-primary'
            }`}
            onClick={() => onSelect(conv.id)}
          >
            <MessageSquare size={16} className="shrink-0" />
            <span className="flex-1 truncate text-sm">{conv.title}</span>
            <div className="hidden group-hover:flex items-center gap-1 shrink-0">
              <button
                onClick={(e) => {
                  e.stopPropagation()
                  setSettingsOpen(conv.id)
                }}
                className="p-1 rounded hover:bg-bg-hover text-text-muted hover:text-text-primary transition-colors"
                title={t('sidebar.settings')}
              >
                <Settings size={14} />
              </button>
              {confirmDelete === conv.id ? (
                <>
                  <button
                    onClick={(e) => {
                      e.stopPropagation()
                      onDelete(conv.id)
                      setConfirmDelete(null)
                    }}
                    className="p-1 rounded hover:bg-danger/20 text-danger transition-colors text-xs"
                  >
                    <Check size={14} />
                  </button>
                  <button
                    onClick={(e) => {
                      e.stopPropagation()
                      setConfirmDelete(null)
                    }}
                    className="p-1 rounded hover:bg-bg-hover text-text-muted transition-colors"
                  >
                    <X size={14} />
                  </button>
                </>
              ) : (
                <button
                  onClick={(e) => {
                    e.stopPropagation()
                    setConfirmDelete(conv.id)
                  }}
                  className="p-1 rounded hover:bg-danger/20 text-text-muted hover:text-danger transition-colors"
                  title={t('sidebar.delete')}
                >
                  <Trash2 size={14} />
                </button>
              )}
            </div>
          </div>
        ))}
        {loading && conversations.length === 0 && (
          <div className="text-text-muted text-sm text-center py-8">
            {t('sidebar.loading')}
          </div>
        )}
        {!loading && conversations.length === 0 && (
          <div className="text-text-muted text-sm text-center py-8">
            {t('sidebar.empty')}
          </div>
        )}
      </div>

      <div className="p-3 border-t border-border space-y-2">
        <LanguageToggle />
        <button
          onClick={onToggleAutoTts}
          className={`w-full flex items-center gap-2 px-3 py-2 rounded-lg text-sm transition-colors ${
            autoTts
              ? 'bg-accent/10 text-accent hover:bg-accent/20'
              : 'text-text-muted hover:bg-bg-hover hover:text-text-primary'
          }`}
        >
          {autoTts ? <Volume2 size={16} /> : <VolumeX size={16} />}
          {autoTts ? t('sidebar.autoVoice') : t('sidebar.manualVoice')}
        </button>
        <button
          onClick={onToggleCollapse}
          className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg text-text-muted hover:bg-bg-hover hover:text-text-primary transition-colors text-sm"
        >
          <ChevronLeft size={16} />
          {t('sidebar.collapse')}
        </button>
      </div>

      {settingsConv && (
        <SettingsPanel
          key={settingsConv.id}
          conversation={settingsConv}
          llmModels={llmModels}
          voices={voices}
          onClose={() => setSettingsOpen(null)}
          onSave={async (settings) => {
            await onSettingsChange(settingsConv.id, settings)
          }}
        />
      )}
    </div>
  )
}

function CollapsedConversationList({
  conversations,
  activeId,
  onSelect,
}: {
  conversations: Conversation[]
  activeId: number | null
  onSelect: (id: number) => void
}) {
  return (
    <>
      {conversations.map((conv) => (
        <button
          key={conv.id}
          onClick={() => onSelect(conv.id)}
          className={`w-full flex items-center justify-center p-2.5 rounded-lg transition-colors ${
            conv.id === activeId
              ? 'bg-bg-active text-text-primary'
              : 'text-text-secondary hover:bg-bg-hover hover:text-text-primary'
          }`}
          title={conv.title}
        >
          <MessageSquare size={16} />
        </button>
      ))}
    </>
  )
}

function LanguageToggle() {
  const { lang, setLang } = useLanguage()

  return (
    <div className="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-sm text-text-secondary">
      <Globe size={16} />
      <select
        value={lang}
        onChange={(e) => setLang(e.target.value as Lang)}
        className="flex-1 bg-bg-secondary text-text-primary outline-none cursor-pointer appearance-none"
      >
        {LANGUAGES.map((l) => (
          <option key={l.code} value={l.code}>{l.label}</option>
        ))}
      </select>
    </div>
  )
}

function LanguageIconButton() {
  const { lang, setLang } = useLanguage()

  return (
    <div className="relative w-full flex justify-center">
      <select
        value={lang}
        onChange={(e) => setLang(e.target.value as Lang)}
        className="w-full p-2.5 rounded-lg text-xs font-bold bg-transparent text-text-muted hover:bg-bg-hover hover:text-text-primary transition-colors cursor-pointer appearance-none text-center outline-none"
      >
        {LANGUAGES.map((l) => (
          <option key={l.code} value={l.code}>{l.code.toUpperCase()}</option>
        ))}
      </select>
    </div>
  )
}

function SettingsPanel({
  conversation,
  llmModels,
  voices,
  onClose,
  onSave,
}: {
  conversation: Conversation
  llmModels: LLMModel[]
  voices: VoiceInfo[]
  onClose: () => void
  onSave: (settings: ConversationUpdate) => Promise<void>
}) {
  const { t } = useLanguage()
  const [title, setTitle] = useState(conversation.title)
  const [systemPrompt, setSystemPrompt] = useState(conversation.system_prompt ?? '')
  const [llmModelId, setLlmModelId] = useState(conversation.llm_model_id ?? '')
  const [ttsVoice, setTtsVoice] = useState(conversation.tts_voice ?? '')
  const [temperature, setTemperature] = useState(conversation.temperature)
  const [topP, setTopP] = useState(conversation.top_p)
  const [maxTokens, setMaxTokens] = useState(conversation.max_tokens)
  const [language, setLanguage] = useState(conversation.language)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const { speak, stop: stopTts } = useTTS()

  useEffect(() => {
    setTitle(conversation.title)
    setSystemPrompt(conversation.system_prompt ?? '')
    setLlmModelId(conversation.llm_model_id ?? '')
    setTtsVoice(conversation.tts_voice ?? '')
    setTemperature(conversation.temperature)
    setTopP(conversation.top_p)
    setMaxTokens(conversation.max_tokens)
    setLanguage(conversation.language)
  }, [conversation])

  const LANG_TO_VOICE_PREFIX: Record<string, string> = {
    es: 'e', en: 'a', fr: 'f', pt: 'p', it: 'i',
  }

  useEffect(() => {
    const prefix = LANG_TO_VOICE_PREFIX[language]
    if (prefix) {
      const voicePrefix = ttsVoice.split('_')[0]
      const voiceLangChar = voicePrefix[0]
      if (voiceLangChar !== prefix) {
        const match = voices.find((v) => v.id.split('_')[0][0] === prefix)
        if (match) setTtsVoice(match.id)
      }
    }
  }, [language, voices, ttsVoice])

  const handleSave = async () => {
    setSaving(true)
    setError(null)
    try {
      await onSave({
        title,
        system_prompt: systemPrompt,
        llm_model_id: llmModelId,
        tts_voice: ttsVoice,
        temperature,
        top_p: topP,
        max_tokens: maxTokens,
        language,
      })
    } catch (err) {
      setError(t('settings.saveError'))
    } finally {
      setSaving(false)
    }
  }

  const handlePreviewVoice = () => {
    stopTts()
    speak(t('settings.testVoiceText'), ttsVoice, language)
  }

  const languageLabelMap: Record<string, string> = {
    a: t('voiceLang.a'),
    b: t('voiceLang.b'),
    e: t('voiceLang.e'),
    f: t('voiceLang.f'),
    p: t('voiceLang.p'),
    i: t('voiceLang.i'),
    j: t('voiceLang.j'),
    z: t('voiceLang.z'),
    h: t('voiceLang.h'),
  }

  const genderMap: Record<string, string> = { f: ' \u2640', m: ' \u2642' }

  const groupedVoices = voices.reduce<Record<string, VoiceInfo[]>>((acc, v) => {
    const prefix = v.id.split('_')[0]
    const lang = prefix[0]
    if (!acc[lang]) acc[lang] = []
    acc[lang].push(v)
    return acc
  }, {})

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm animate-fade-in" role="dialog" aria-modal="true">
      <div className="bg-bg-secondary border border-border rounded-2xl w-full max-w-lg max-h-[85vh] overflow-y-auto shadow-2xl animate-fade-in">
        <div className="sticky top-0 bg-bg-secondary flex items-center justify-between p-4 border-b border-border z-10">
          <h2 className="text-lg font-semibold">{t('settings.title')}</h2>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg hover:bg-bg-hover text-text-muted hover:text-text-primary transition-colors"
            aria-label={t('settings.cancel')}
          >
            <X size={20} />
          </button>
        </div>

        {error && (
          <div className="mx-4 mt-3 px-3 py-2 rounded-lg bg-danger/10 text-danger text-sm">
            {error}
          </div>
        )}

        <div className="p-4 space-y-5">
          <Field label={t('settings.fieldTitle')}>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="field-input"
            />
          </Field>

          <Field label={t('settings.fieldLanguage')}>
            <select
              value={language}
              onChange={(e) => setLanguage(e.target.value)}
              className="field-input"
            >
              <option value="es">{t('lang.es')}</option>
              <option value="en">{t('lang.en')}</option>
              <option value="fr">{t('lang.fr')}</option>
              <option value="pt">{t('lang.pt')}</option>
              <option value="it">{t('lang.it')}</option>
            </select>
          </Field>

          <Field label={t('settings.fieldLlmModel')}>
            <select
              value={llmModelId}
              onChange={(e) => setLlmModelId(e.target.value)}
              className="field-input"
            >
              <option value="">{t('settings.defaultOption')}</option>
              {llmModels.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.id} {m.loaded ? t('voice.loaded') : ''}
                </option>
              ))}
            </select>
          </Field>

          <Field label={t('settings.fieldTtsVoice')}>
            <div className="flex gap-2">
              <select
                value={ttsVoice}
                onChange={(e) => setTtsVoice(e.target.value)}
                className="field-input flex-1"
              >
                <option value="">{t('settings.defaultVoice')}</option>
                {Object.entries(groupedVoices).map(([lang, group]) => (
                  <optgroup key={lang} label={languageLabelMap[lang] || lang}>
                    {group.map((v) => {
                      const prefix = v.id.split('_')[0]
                      const genderSuffix = genderMap[prefix[1]] || ''
                      const voiceName = v.id.split('_').slice(1).join(' ')
                      return (
                        <option key={v.id} value={v.id}>
                          {voiceName.charAt(0).toUpperCase() + voiceName.slice(1)}{genderSuffix}
                        </option>
                      )
                    })}
                  </optgroup>
                ))}
              </select>
              {ttsVoice && (
                <button
                  onClick={handlePreviewVoice}
                  className="px-3 py-2 rounded-lg bg-bg-tertiary hover:bg-bg-hover text-text-muted hover:text-text-primary transition-colors shrink-0"
                  title={t('settings.testVoice')}
                >
                  <Volume2 size={16} />
                </button>
              )}
            </div>
          </Field>

          <Field label={t('settings.fieldSystemPrompt')}>
            <textarea
              value={systemPrompt}
              onChange={(e) => setSystemPrompt(e.target.value)}
              rows={4}
              className="field-input resize-none"
              placeholder={t('settings.placeholderSystemPrompt')}
            />
          </Field>

          <Field label={`${t('settings.fieldTemperature')}: ${temperature}`}>
            <input
              type="range"
              min="0"
              max="2"
              step="0.1"
              value={temperature}
              onChange={(e) => setTemperature(parseFloat(e.target.value))}
              className="w-full accent-accent"
            />
          </Field>

          <Field label={`${t('settings.fieldTopP')}: ${topP}`}>
            <input
              type="range"
              min="0"
              max="1"
              step="0.05"
              value={topP}
              onChange={(e) => setTopP(parseFloat(e.target.value))}
              className="w-full accent-accent"
            />
          </Field>

          <Field label={t('settings.fieldMaxTokens')}>
            <input
              type="number"
              value={maxTokens}
              onChange={(e) => setMaxTokens(parseInt(e.target.value) || 2048)}
              min={1}
              max={32768}
              step={256}
              className="field-input"
            />
          </Field>
        </div>

        <div className="sticky bottom-0 bg-bg-secondary flex gap-3 p-4 border-t border-border">
          <button
            onClick={onClose}
            className="flex-1 px-4 py-2.5 rounded-lg bg-bg-tertiary hover:bg-bg-hover text-text-secondary transition-colors"
          >
            {t('settings.cancel')}
          </button>
          <button
            onClick={handleSave}
            disabled={saving}
            className="flex-1 px-4 py-2.5 rounded-lg bg-accent hover:bg-accent-hover text-white font-medium transition-colors disabled:opacity-50"
          >
            {saving ? t('settings.saving') : t('settings.save')}
          </button>
        </div>
      </div>
    </div>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1.5">
      <label className="block text-sm font-medium text-text-secondary">{label}</label>
      {children}
    </div>
  )
}