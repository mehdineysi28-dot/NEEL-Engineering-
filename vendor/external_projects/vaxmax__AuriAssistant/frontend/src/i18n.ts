export type Lang = 'es' | 'en'

export const LANGUAGES: { code: Lang; label: string }[] = [
  { code: 'es', label: 'Español' },
  { code: 'en', label: 'English' },
]

interface DictEntry {
  es: string
  en: string
}

const dict: Record<string, DictEntry> = {
  'app.title': { es: 'AuriAssistant', en: 'AuriAssistant' },
  'app.subtitle': {
    es: 'Tu asistente de voz local. Escribe un mensaje o usa el micrófono para comenzar.',
    en: 'Your local voice assistant. Type a message or use the microphone to start.',
  },
  'app.suggestion.explain': { es: 'Explícame un concepto técnico', en: 'Explain a technical concept' },
  'app.suggestion.help': { es: 'Ayúdame con un problema', en: 'Help me with a problem' },
  'app.suggestion.summarize': { es: 'Resume un texto', en: 'Summarize a text' },
  'app.suggestion.code': { es: 'Genera código', en: 'Generate code' },

  'header.modelLoading': { es: 'cargando modelo', en: 'loading model' },
  'header.loading': { es: 'Cargando...', en: 'Loading...' },

  'sidebar.new': { es: 'Nueva conversación', en: 'New conversation' },
  'sidebar.settings': { es: 'Configuración', en: 'Settings' },
  'sidebar.delete': { es: 'Eliminar', en: 'Delete' },
  'sidebar.loading': { es: 'Cargando...', en: 'Loading...' },
  'sidebar.empty': { es: 'No hay conversaciones', en: 'No conversations' },
  'sidebar.autoVoice': { es: 'Voz automática', en: 'Auto voice' },
  'sidebar.manualVoice': { es: 'Voz manual', en: 'Manual voice' },
  'sidebar.collapse': { es: 'Colapsar', en: 'Collapse' },
  'sidebar.expand': { es: 'Expandir', en: 'Expand' },
  'sidebar.language': { es: 'Idioma', en: 'Language' },
  'sidebar.newChat': { es: 'Nueva', en: 'New' },

  'settings.title': { es: 'Configuración', en: 'Settings' },
  'settings.fieldTitle': { es: 'Título', en: 'Title' },
  'settings.fieldLanguage': { es: 'Idioma', en: 'Language' },
  'settings.fieldLlmModel': { es: 'Modelo LLM', en: 'LLM Model' },
  'settings.fieldTtsVoice': { es: 'Voz TTS', en: 'TTS Voice' },
  'settings.fieldSystemPrompt': { es: 'Prompt del sistema', en: 'System prompt' },
  'settings.fieldTemperature': { es: 'Temperatura', en: 'Temperature' },
  'settings.fieldTopP': { es: 'Top P', en: 'Top P' },
  'settings.fieldMaxTokens': { es: 'Máx. tokens', en: 'Max tokens' },
  'settings.defaultOption': { es: 'Predeterminado', en: 'Default' },
  'settings.defaultVoice': { es: 'Predeterminada', en: 'Default' },
  'settings.cancel': { es: 'Cancelar', en: 'Cancel' },
  'settings.save': { es: 'Guardar', en: 'Save' },
  'settings.saving': { es: 'Guardando...', en: 'Saving...' },
  'settings.saveError': { es: 'Error al guardar. Inténtalo de nuevo.', en: 'Error saving. Please try again.' },
  'settings.testVoice': { es: 'Probar voz', en: 'Test voice' },
  'settings.testVoiceText': { es: 'Hola, esta es una prueba de voz.', en: 'Hello, this is a voice test.' },
  'settings.placeholderSystemPrompt': {
    es: 'Eres un asistente útil y amigable...',
    en: 'You are a helpful and friendly assistant...',
  },

  'chat.placeholder': { es: 'Escribe un mensaje...', en: 'Type a message...' },
  'chat.placeholderStreaming': { es: 'Generando respuesta...', en: 'Generating response...' },
  'chat.placeholderTranscribing': { es: 'Transcribiendo...', en: 'Transcribing...' },
  'chat.placeholderFullContext': {
    es: 'Contexto lleno — compacta la conversación para continuar',
    en: 'Context full — compact the conversation to continue',
  },
  'chat.micRelease': { es: 'Suelta para enviar', en: 'Release to send' },
  'chat.micHold': { es: 'Mantén pulsado para hablar', en: 'Hold to talk' },
  'chat.stop': { es: 'Detener', en: 'Stop' },
  'chat.send': { es: 'Enviar', en: 'Send' },
  'chat.recording': { es: '🎤 Grabando... suelta para enviar', en: '🎤 Recording... release to send' },
  'chat.footerHint': {
    es: 'AuriAssistant ejecuta localmente. Mantén pulsado 🎤 para hablar.',
    en: 'AuriAssistant runs locally. Hold 🎤 to talk.',
  },
  'chat.transcribing': { es: 'Transcribiendo...', en: 'Transcribing...' },

  'context.nearLimit': {
    es: 'Contexto casi lleno ({pct}%). Compacta para continuar.',
    en: 'Context almost full ({pct}%). Compact to continue.',
  },
  'context.compact': { es: 'Compactar', en: 'Compact' },
  'context.compacting': { es: 'Compactando...', en: 'Compacting...' },
  'context.footerWarning': {
    es: 'Contexto casi lleno — compacta para seguir',
    en: 'Context almost full — compact to continue',
  },

  'msg.you': { es: 'Tú', en: 'You' },
  'msg.listen': { es: 'Escuchar', en: 'Listen' },
  'msg.stop': { es: 'Detener', en: 'Stop' },
  'msg.copy': { es: 'Copiar', en: 'Copy' },
  'msg.delete': { es: 'Eliminar mensaje', en: 'Delete message' },
  'msg.loadingModel': { es: 'Cargando modelo...', en: 'Loading model...' },
  'msg.thinking': { es: 'Pensando...', en: 'Thinking...' },
  'msg.thoughtFor': { es: 'Pensó {s}s', en: 'Thought for {s}s' },
  'msg.reasoning': { es: 'Razonamiento', en: 'Reasoning' },

  'voice.loaded': { es: '(cargado)', en: '(loaded)' },

  'lang.es': { es: 'Español', en: 'Spanish' },
  'lang.en': { es: 'English', en: 'English' },
  'lang.fr': { es: 'Français', en: 'French' },
  'lang.pt': { es: 'Português', en: 'Portuguese' },
  'lang.it': { es: 'Italiano', en: 'Italian' },

  'voiceLang.a': { es: 'Inglés (Americano)', en: 'English (American)' },
  'voiceLang.b': { es: 'Inglés (Británico)', en: 'English (British)' },
  'voiceLang.e': { es: 'Español', en: 'Spanish' },
  'voiceLang.f': { es: 'Francés', en: 'French' },
  'voiceLang.p': { es: 'Portugués', en: 'Portuguese' },
  'voiceLang.i': { es: 'Italiano', en: 'Italian' },
  'voiceLang.j': { es: 'Japonés', en: 'Japanese' },
  'voiceLang.z': { es: 'Chino', en: 'Chinese' },
  'voiceLang.h': { es: 'Hindi', en: 'Hindi' },
}

const currentDict: Record<Lang, Record<string, string>> = { es: {}, en: {} }
for (const [key, entry] of Object.entries(dict)) {
  for (const lang of ['es', 'en'] as Lang[]) {
    currentDict[lang][key] = entry[lang]
  }
}

export function t(key: string, lang: Lang, params?: Record<string, string | number>): string {
  let text = currentDict[lang]?.[key] ?? currentDict['en']?.[key] ?? key
  if (params) {
    for (const [k, v] of Object.entries(params)) {
      text = text.replace(`{${k}}`, String(v))
    }
  }
  return text
}
