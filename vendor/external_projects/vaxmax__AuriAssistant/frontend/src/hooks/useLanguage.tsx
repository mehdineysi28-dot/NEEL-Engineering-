import { createContext, useContext, useState, useCallback, useEffect, type ReactNode } from 'react'
import type { Lang } from '../i18n'
import { t } from '../i18n'

const UI_LANG_KEY = 'auri_ui_lang'

function detectBrowserLang(): Lang {
  const saved = localStorage.getItem(UI_LANG_KEY)
  if (saved === 'es' || saved === 'en') return saved
  const nav = navigator.language.toLowerCase()
  if (nav.startsWith('es')) return 'es'
  return 'en'
}

interface LanguageContextType {
  lang: Lang
  setLang: (l: Lang) => void
  t: (key: string, params?: Record<string, string | number>) => string
}

const LanguageContext = createContext<LanguageContextType>({
  lang: 'es',
  setLang: () => {},
  t: (key: string) => key,
})

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(detectBrowserLang)

  const setLang = useCallback((l: Lang) => {
    localStorage.setItem(UI_LANG_KEY, l)
    setLangState(l)
  }, [])

  useEffect(() => {
    document.documentElement.lang = lang
  }, [lang])

  const translate = useCallback(
    (key: string, params?: Record<string, string | number>) => t(key, lang, params),
    [lang],
  )

  return (
    <LanguageContext.Provider value={{ lang, setLang, t: translate }}>
      {children}
    </LanguageContext.Provider>
  )
}

export function useLanguage() {
  return useContext(LanguageContext)
}
