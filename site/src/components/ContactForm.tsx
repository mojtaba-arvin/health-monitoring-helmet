import type { FormEvent } from 'react'
import type { Copy, Lang } from '@/i18n'

const INDUSTRY_VALUES = ['refinery', 'mine', 'high-voltage', 'work-at-height', 'other'] as const

export function ContactForm({ copy, lang }: { copy: Copy['contact']; lang: Lang }) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    const lines = [
      `Language: ${lang}`,
      `${copy.name}: ${String(values.get('name') ?? '')}`,
      `${copy.organization}: ${String(values.get('organization') ?? '')}`,
      `${copy.contact}: ${String(values.get('contact') ?? '')}`,
      `${copy.industry}: ${String(values.get('industry') ?? '')}`,
      `${copy.message}: ${String(values.get('message') ?? '')}`,
    ]
    const subject = encodeURIComponent('SalamatBaan meeting request')
    const body = encodeURIComponent(lines.join('\\n'))
    window.location.href = `mailto:info@salamat.cv?subject=${subject}&body=${body}`
  }

  return (
    <form className="form-card" name="meeting-request" onSubmit={submit}>
      <label className="field"><span>{copy.name}</span><input name="name" autoComplete="name" required maxLength={100} /></label>
      <label className="field"><span>{copy.organization}</span><input name="organization" autoComplete="organization" required maxLength={150} /></label>
      <label className="field wide"><span>{copy.contact}</span><input name="contact" dir="auto" required maxLength={254} /></label>
      <div className="field wide" role="radiogroup" aria-labelledby="industry-label">
        <span id="industry-label">{copy.industry}</span>
        <div className="choices">{copy.industries.map((label, i) => <label key={label}><input type="radio" name="industry" value={INDUSTRY_VALUES[i] ?? 'other'} defaultChecked={i === 0} /><span>{label}</span></label>)}</div>
      </div>
      <label className="field wide"><span>{copy.message}</span><textarea name="message" rows={3} maxLength={2000} /></label>
      <button type="submit" className="button dark wide">{copy.submit}</button>
    </form>
  )
}
