import { useEffect } from 'react'
import { createFileRoute, useRouterState } from '@tanstack/react-router'
import { Demo } from '@/components/demo/Demo'
import { Contact, Hero, LocalServer, Sensors, SiteFooter, Value } from '@/components/Sections'
import { SiteHeader } from '@/components/SiteHeader'
import { dirOf, getCopy, parseLang } from '@/i18n'
import { SITE_URL } from '@/lib/links'

export const Route = createFileRoute('/')({ component: Home })

export function Home() {
  const location = useRouterState({ select: (state) => ({ pathname: state.location.pathname, search: state.location.search as Record<string, unknown> }) })
  const lang = parseLang(location.search.lang) ?? 'fa'
  const copy = getCopy(lang)

  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = dirOf(lang)
    document.title = copy.meta.title
    const description = document.querySelector<HTMLMetaElement>('meta[name="description"]')
    if (description) description.content = copy.meta.description
    const canonical = document.querySelector<HTMLLinkElement>('link[rel="canonical"]')
    if (canonical) canonical.href = lang === 'fa' ? `${SITE_URL}/` : `${SITE_URL}/?lang=${lang}`
    if (location.pathname === '/demo') requestAnimationFrame(() => document.getElementById('demo')?.scrollIntoView())
  }, [lang, copy, location.pathname])

  return (
    <div id="top">
      <a className="skip-link" href="#main">{copy.skip}</a>
      <SiteHeader copy={copy} lang={lang} />
      <main id="main"><Hero copy={copy.hero} /><Demo copy={copy.demo} lang={lang} /><Sensors copy={copy.sensors} /><LocalServer copy={copy.local} /><Value copy={copy.value} /><Contact copy={copy.contact} lang={lang} /></main>
      <SiteFooter copy={copy} />
    </div>
  )
}
