import { HardHat, Monitor, Server, Smartphone, WifiOff } from 'lucide-react'
import type { Copy, Lang } from '@/i18n'
import { cdnImage } from '@/lib/images'
import { EMAIL, REPO_URL } from '@/lib/links'
import { ContactForm } from './ContactForm'
import { GitHubMark } from './GitHubMark'
import { Logo } from './Logo'

export function Hero({ copy }: { copy: Copy['hero'] }) {
  return (
    <section className="hero" aria-labelledby="hero-title">
      <div className="hero-media">
        {(['day', 'night'] as const).map((time) => (
          <img
            key={time}
            className={`hero-photo only-${time}`}
            src={cdnImage(`/img/hero-${time}.jpg`, 1500)}
            srcSet={[900, 1500, 2200]
              .map((w) => `${cdnImage(`/img/hero-${time}.jpg`, w)} ${w}w`)
              .join(', ')}
            sizes="(min-width: 860px) 88vw, 130vw"
            alt={copy.imageAlt}
            loading="lazy"
          />
        ))}
        <div className="hero-tag">
          <b>{copy.tagTitle}</b>
          <span>{copy.tagText}</span>
        </div>
      </div>
      <div className="wrap hero-copy">
        <h1 id="hero-title">{copy.title}</h1>
        <p className="hero-lead">{copy.lead}</p>
        <p className="hero-offline">{copy.offline}</p>
        <div className="hero-actions">
          <a className="button big" href="#contact">
            {copy.cta}
          </a>
          <a className="text-link" href="#demo">
            {copy.secondary}
          </a>
        </div>
      </div>
    </section>
  )
}

export function Sensors({ copy }: { copy: Copy['sensors'] }) {
  return (
    <section id="sensors" className="wrap sensors" aria-labelledby="sensors-title">
      <div className="sensors-aside">
        <h2 id="sensors-title">{copy.title}</h2>
        <p>{copy.lead}</p>
        <img
          src={cdnImage('/img/helmet-module.jpg', 1100)}
          srcSet={[700, 1100, 1800]
            .map((w) => `${cdnImage('/img/helmet-module.jpg', w)} ${w}w`)
            .join(', ')}
          sizes="(min-width: 960px) 560px, 100vw"
          width={1800}
          height={1350}
          alt={copy.imageAlt}
          loading="lazy"
        />
      </div>
      <dl className="questions">
        {copy.items.map((item) => (
          <div key={item.q}>
            <dt>{item.q}</dt>
            <dd>
              {item.a}
              <span>{item.tech}</span>
            </dd>
          </div>
        ))}
      </dl>
    </section>
  )
}

export function LocalServer({ copy }: { copy: Copy['local'] }) {
  return (
    <section id="local" className="local" aria-labelledby="local-title">
      <div className="wrap">
        <div className="local-intro">
          <h2 id="local-title">{copy.title}</h2>
          <p>{copy.lead}</p>
        </div>

        <div className="net">
          <div className="net-inside">
            <p className="net-label">{copy.inside}</p>
            <div className="node">
              <HardHat size={30} strokeWidth={1.6} />
              <b>{copy.helmets}</b>
            </div>
            <Flow />
            <div className="node is-server">
              <Server size={34} strokeWidth={1.6} />
              <b>{copy.server}</b>
              <small>{copy.serverText}</small>
            </div>
            <Flow />
            <div className="node-pair">
              <div className="node">
                <Monitor size={28} strokeWidth={1.6} />
                <b>{copy.control}</b>
              </div>
              <div className="node">
                <Smartphone size={28} strokeWidth={1.6} />
                <b>{copy.phone}</b>
              </div>
            </div>
          </div>
          <div className="net-cut" aria-hidden="true" />
          <div className="node is-outside">
            <WifiOff size={28} strokeWidth={1.6} />
            <b>{copy.internet}</b>
            <small>{copy.internetText}</small>
          </div>
        </div>

        <dl className="tech">
          {copy.tech.map((item) => (
            <div key={item.name}>
              <dt>{item.name}</dt>
              <dd>{item.text}</dd>
            </div>
          ))}
        </dl>
      </div>
    </section>
  )
}

function Flow() {
  return (
    <span className="flow" aria-hidden="true">
      <i />
      <i />
    </span>
  )
}

export function Value({ copy }: { copy: Copy['value'] }) {
  return (
    <section id="value" className="wrap value" aria-labelledby="value-title">
      <h2 id="value-title">{copy.title}</h2>
      <ul className="value-list">
        {copy.items.map((item) => (
          <li key={item.title}>
            <h3>{item.title}</h3>
            <p>{item.text}</p>
          </li>
        ))}
      </ul>
      <div className="industries">
        <span>{copy.industriesLabel}</span>
        <ul>
          {copy.industries.map((name) => (
            <li key={name}>{name}</li>
          ))}
        </ul>
      </div>
    </section>
  )
}

export function Contact({ copy, lang }: { copy: Copy['contact']; lang: Lang }) {
  return (
    <section id="contact" className="contact" aria-labelledby="contact-title">
      <div className="wrap contact-grid">
        <div>
          <h2 id="contact-title">{copy.title}</h2>
          <p>{copy.lead}</p>
          <p className="contact-mail">
            {copy.emailLabel}{' '}
            <a href={`mailto:${EMAIL}`} dir="ltr">
              {EMAIL}
            </a>
          </p>
        </div>
        <ContactForm copy={copy} lang={lang} />
      </div>
    </section>
  )
}

export function SiteFooter({ copy }: { copy: Copy }) {
  const { footer } = copy
  return (
    <footer className="site-footer">
      <div className="wrap footer-grid">
        <div className="footer-brand">
          <Logo size={56} />
          <div>
            <b>{copy.brand}</b>
            <p>{footer.line}</p>
          </div>
        </div>
        <div className="footer-company">
          <b>{footer.company}</b>
          <p>{footer.registration}</p>
        </div>
        <div className="footer-links">
          <a href={REPO_URL} target="_blank" rel="noreferrer">
            <GitHubMark />
            {copy.nav.openSource}
          </a>
          <a href={`mailto:${EMAIL}`} dir="ltr">
            {EMAIL}
          </a>
        </div>
        <p className="footer-note">{footer.disclaimer}</p>
      </div>
    </footer>
  )
}
