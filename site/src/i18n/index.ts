import { ar } from './ar'
import { en } from './en'
import { fa, type Copy } from './fa'

export type { Copy }
export type Lang = 'fa' | 'ar' | 'en'

export const LANGS: { code: Lang; short: string; name: string }[] = [
  { code: 'fa', short: 'فا', name: 'فارسی' },
  { code: 'ar', short: 'ع', name: 'العربية' },
  { code: 'en', short: 'EN', name: 'English' },
]

const COPY: Record<Lang, Copy> = { fa, ar, en }
const DIGITS: Record<Lang, string> = {
  fa: '۰۱۲۳۴۵۶۷۸۹',
  ar: '٠١٢٣٤٥٦٧٨٩',
  en: '0123456789',
}

export const getCopy = (lang: Lang) => COPY[lang]
export const dirOf = (lang: Lang): 'rtl' | 'ltr' =>
  lang === 'en' ? 'ltr' : 'rtl'

/** Persian is the default language, so only the other two appear in the URL. */
export const parseLang = (value: unknown): 'ar' | 'en' | undefined =>
  value === 'ar' || value === 'en' ? value : undefined

export const langSearch = (lang: Lang): { lang?: 'ar' | 'en' } =>
  lang === 'fa' ? {} : { lang }

/** Localises digits by hand so the server and browser always print the same text. */
export const digits = (value: string | number, lang: Lang) =>
  String(value).replace(/\d/g, (d) => DIGITS[lang][Number(d)] ?? d)

/** The right-to-left mark keeps the sign on the left of the number everywhere. */
export const percent = (value: number, lang: Lang) =>
  digits(value, lang) + (lang === 'en' ? '%' : '\u200f٪')

export const clock = (seconds: number, lang: Lang) => {
  const s = Math.max(0, Math.round(seconds))
  return digits(
    `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`,
    lang,
  )
}
