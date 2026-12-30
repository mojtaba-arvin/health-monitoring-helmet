import { useRouterState } from '@tanstack/react-router'
import { messages, type MessageKey } from './messages'

export const LANGS = ['fa', 'en', 'ar'] as const
export type Lang = (typeof LANGS)[number]

/** One text in all three languages, always in the order of LANGS. */
export type Tri = readonly [fa: string, en: string, ar: string]

export const LANG_NAMES: Record<Lang, string> = {
  fa: 'فارسی',
  en: 'English',
  ar: 'العربية',
}

export function parseLang(value: unknown): Lang {
  return LANGS.find((lang) => lang === value) ?? 'fa'
}

const DIGITS: Record<Lang, string> = {
  fa: '۰۱۲۳۴۵۶۷۸۹',
  en: '0123456789',
  ar: '٠١٢٣٤٥٦٧٨٩',
}

/** Swaps digits only, so server and browser always produce the same text. */
function localDigits(text: string, lang: Lang) {
  return text.replace(/\d/g, (d) => DIGITS[lang][Number(d)])
}

const pad = (value: number) => String(value).padStart(2, '0')

export type Params = Record<string, string | number>

export function createI18n(lang: Lang) {
  const index = LANGS.indexOf(lang)
  const num = (value: number, decimals = 0) => {
    const text = value.toFixed(decimals)
    return localDigits(lang === 'en' ? text : text.replace('.', '٫'), lang)
  }
  return {
    lang,
    dir: lang === 'en' ? ('ltr' as const) : ('rtl' as const),
    num,
    /** Reads the current language from a three-language value. */
    pick: (text: Tri) => text[index],
    t: (key: MessageKey, params?: Params) => {
      let text: string = messages[key][index]
      for (const [name, value] of Object.entries(params ?? {})) {
        text = text.replaceAll(
          `{${name}}`,
          typeof value === 'number' ? num(value) : value,
        )
      }
      return text
    },
    /** 10:42:07 */
    clock: (seconds: number) => {
      const s = Math.floor(seconds) % 86400
      return localDigits(
        `${pad(Math.floor(s / 3600))}:${pad(Math.floor(s / 60) % 60)}:${pad(s % 60)}`,
        lang,
      )
    },
    /** 02:17 */
    duration: (seconds: number) => {
      const s = Math.max(0, Math.floor(seconds))
      return localDigits(`${pad(Math.floor(s / 60))}:${pad(s % 60)}`, lang)
    },
  }
}

export type I18n = ReturnType<typeof createI18n>

/** The language lives in the address (?lang=ar), so every link can be shared. */
export function useI18n(): I18n {
  const lang = useRouterState({
    select: (state) =>
      parseLang((state.location.search as { lang?: unknown }).lang),
  })
  return createI18n(lang)
}
