import { describe, expect, it } from 'vitest'
import { digits, dirOf, getCopy, LANGS } from './index'

describe('localization', () => {
  it('provides Persian, Arabic and English copy', () => {
    expect(LANGS.map((lang) => lang.code)).toEqual(['fa', 'ar', 'en'])
    expect(getCopy('fa').brand).toBe('سلامت‌بان')
    expect(getCopy('ar').brand).toBe('سلامت‌بان')
    expect(getCopy('en').brand).toBe('SalamatBaan')
  })
  it('localizes direction and digits', () => {
    expect(dirOf('fa')).toBe('rtl')
    expect(dirOf('ar')).toBe('rtl')
    expect(dirOf('en')).toBe('ltr')
    expect(digits(123, 'fa')).toBe('۱۲۳')
    expect(digits(123, 'ar')).toBe('١٢٣')
    expect(digits(123, 'en')).toBe('123')
  })
})
