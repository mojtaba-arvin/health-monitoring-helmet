import { useState } from 'react'
import { Link } from '@tanstack/react-router'
import { Menu, Moon, Sun, X } from 'lucide-react'
import { LANGS, langSearch, type Copy, type Lang } from '@/i18n'
import { Logo } from './Logo'
import { GitHubMark } from './GitHubMark'
import { REPO_URL } from '@/lib/links'

export function SiteHeader({ copy, lang }: { copy: Copy; lang: Lang }) {
  const [open, setOpen] = useState(false)
  const { nav } = copy
  const links = [
    ['#demo', nav.demo],
    ['#sensors', nav.sensors],
    ['#local', nav.local],
    ['#value', nav.value],
  ] as const

  return (
    <header className="site-header">
      <div className="wrap header-row">
        <a className="brand" href="#top">
          <Logo size={42} />
          <span>{copy.brand}</span>
        </a>

        <nav className={`main-nav ${open ? 'is-open' : ''}`} id="main-nav" aria-label={nav.label}>
          {links.map(([href, label]) => (
            <a key={href} href={href} onClick={() => setOpen(false)}>
              {label}
            </a>
          ))}
          <a className="nav-repo" href={REPO_URL} target="_blank" rel="noreferrer">
            <GitHubMark />
            {nav.openSource}
          </a>
        </nav>

        <div className="header-tools">
          <div className="lang" role="group" aria-label={nav.language}>
            {LANGS.map((item) => (
              <Link
                key={item.code}
                to="/"
                search={langSearch(item.code)}
                resetScroll={false}
                activeOptions={{ exact: true }}
                lang={item.code}
                hrefLang={item.code}
                aria-label={item.name}
                aria-current={item.code === lang ? 'true' : undefined}
              >
                {item.short}
              </Link>
            ))}
          </div>
          <button type="button" className="round-button" onClick={toggleTheme} aria-label={nav.theme}>
            <Moon size={18} className="only-day" />
            <Sun size={18} className="only-night" />
          </button>
          <a className="button header-cta" href="#contact">
            {nav.cta}
          </a>
          <button
            type="button"
            className="round-button menu-button"
            aria-label={nav.menu}
            aria-expanded={open}
            aria-controls="main-nav"
            onClick={() => setOpen((v) => !v)}
          >
            {open ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>
      </div>
    </header>
  )
}

function toggleTheme() {
  const dark = document.documentElement.classList.toggle('dark')
  try {
    localStorage.setItem('theme', dark ? 'dark' : 'light')
  } catch {
    // Private browsing can block storage; the choice still applies to this visit.
  }
}
