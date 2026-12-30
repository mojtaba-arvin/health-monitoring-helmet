import { createFileRoute, Link } from '@tanstack/react-router'
import { ArrowRight, Mail } from 'lucide-react'
import { LogoMark } from '@/components/logo'
import { SiteHeader } from '@/components/site-header'
import { Button } from '@/components/ui/button'
import { SITES, type Hazard, type SiteId } from '@/demo/fixtures'
import { HAZARD_ICONS } from '@/demo/guide'
import { SimProvider } from '@/demo/sim'
import { MapLegend, SiteMap } from '@/demo/site-map'
import { useI18n } from '@/lib/i18n'
import type { MessageKey } from '@/lib/messages'

export const Route = createFileRoute('/')({
  component: Home,
})

const photo = '/img/hero.jpg'

const INCIDENTS: { site: SiteId; hazard: Hazard; text: MessageKey }[] = [
  { site: 'refinery', hazard: 'gas', text: 'pick.gas' },
  { site: 'mine', hazard: 'fall', text: 'pick.fall' },
  { site: 'substation', hazard: 'electric', text: 'pick.electric' },
  { site: 'refinery', hazard: 'heat', text: 'pick.heat' },
]

const ROLES = ['worker', 'control', 'rescue', 'officer'] as const

function Home() {
  return (
    <>
      <Hero />
      <main>
        <CalmScreen />
        <PickIncident />
        <Roles />
        <Advantages />
      </main>
      <Contact />
    </>
  )
}

function Hero() {
  const { t, lang } = useI18n()
  return (
    <div className="relative overflow-hidden lg:min-h-[min(46rem,92svh)]">
      {/* The worker always looks towards the text, so the photo flips in RTL. */}
      <img
        src={photo}
        width={1344}
        height={756}
        fetchPriority="high"
        alt={t('hero.imageAlt')}
        className="absolute inset-0 size-full object-cover object-[30%_top] max-lg:top-18 max-lg:h-[52svh] max-lg:object-[78%_top] rtl:-scale-x-100 dark:brightness-[0.62]"
      />
      <div className="absolute inset-0 bg-linear-to-r from-background from-15% via-background/60 via-45% to-transparent to-65% max-lg:hidden rtl:bg-linear-to-l" />
      <div className="absolute inset-x-0 bottom-0 h-32 bg-linear-to-t from-background to-transparent max-lg:hidden" />
      <SiteHeader cta />
      <div className="relative mx-auto max-w-content px-4 pt-[50svh] pb-12 sm:px-6 lg:pt-20 lg:pb-28">
        <div className="max-lg:-mx-4 max-lg:bg-background max-lg:px-4 max-lg:pt-8 sm:max-lg:-mx-6 sm:max-lg:px-6 lg:max-w-md xl:max-w-xl">
          <h1 className="rise text-4xl leading-[1.25] font-extrabold text-balance sm:text-5xl sm:leading-[1.2] xl:text-6xl xl:leading-[1.2]">
            {t('hero.title')}
          </h1>
          <p className="rise mt-6 max-w-md text-lg leading-8 [animation-delay:0.12s]">
            {t('hero.body')}
          </p>
          <Button
            asChild
            className="rise mt-8 h-14 bg-amber px-7 text-lg font-bold text-on-amber [animation-delay:0.24s] hover:bg-amber-line has-[>svg]:px-7"
          >
            <Link to="/demo" search={{ lang }}>
              {t('hero.cta')}
              <ArrowRight className="size-5 rtl:rotate-180" />
            </Link>
          </Button>
        </div>
      </div>
    </div>
  )
}

function CalmScreen() {
  const { t, pick, lang } = useI18n()
  return (
    <section className="mx-auto grid max-w-content items-center gap-x-14 gap-y-8 px-4 py-16 sm:px-6 lg:grid-cols-[1.65fr_1fr] lg:py-24">
      <SimProvider>
        <Link
          to="/demo"
          search={{ lang }}
          aria-label={t('hero.cta')}
          className="focus-ring block overflow-hidden rounded-xl border bg-card max-lg:order-last"
        >
          <p className="flex flex-wrap items-baseline justify-between gap-2 border-b px-5 py-4">
            <span className="text-xl font-bold">
              {t('status.calm', { n: SITES.refinery.workers.length })}
            </span>
            <span className="text-sm text-muted-foreground">
              {pick(SITES.refinery.name)}
            </span>
          </p>
          <SiteMap />
          <div className="border-t px-5 py-3">
            <MapLegend />
          </div>
        </Link>
      </SimProvider>
      <div>
        <h2 className="text-3xl leading-snug font-bold text-balance sm:text-4xl sm:leading-snug">
          {t('calm.title')}
        </h2>
        <p className="mt-5 text-lg leading-8 text-muted-foreground">
          {t('calm.body')}
        </p>
      </div>
    </section>
  )
}

function PickIncident() {
  const { t, pick, lang } = useI18n()
  return (
    <section className="mx-auto max-w-content px-4 py-16 sm:px-6 lg:py-20">
      <h2 className="max-w-2xl text-3xl leading-snug font-bold text-balance sm:text-4xl sm:leading-snug">
        {t('pick.title')}
      </h2>
      <ul className="mt-8 border-t border-foreground">
        {INCIDENTS.map(({ site, hazard, text }) => {
          const Icon = HAZARD_ICONS[hazard]
          return (
            <li key={text} className="border-b border-input">
              <Link
                to="/demo"
                search={{ lang, site, hazard }}
                className="focus-ring group relative grid grid-cols-[2.5rem_1fr_1.5rem] items-center gap-x-4 gap-y-1 py-6 transition-colors hover:text-on-amber md:grid-cols-[3rem_16rem_1fr_1.5rem]"
              >
                <span className="absolute inset-0 origin-bottom scale-y-0 bg-amber transition-transform duration-300 group-hover:scale-y-100 motion-reduce:transition-none" />
                <Icon
                  className="relative size-7 transition-transform group-hover:translate-x-2 rtl:group-hover:-translate-x-2"
                  strokeWidth={1.6}
                  aria-hidden="true"
                />
                <span className="relative">
                  <span className="block text-2xl font-bold">
                    {t(`hazard.${hazard}`)}
                  </span>
                  <span className="text-sm opacity-80">
                    {pick(SITES[site].name)}
                  </span>
                </span>
                <span className="relative leading-7 max-md:col-start-2 max-md:row-start-2">
                  {t(text)}
                </span>
                <ArrowRight
                  className="relative size-5 max-md:col-start-3 max-md:row-start-1 rtl:rotate-180"
                  aria-hidden="true"
                />
              </Link>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function Roles() {
  const { t } = useI18n()
  return (
    <section className="mx-auto grid max-w-content gap-x-14 gap-y-8 px-4 py-16 sm:px-6 lg:grid-cols-[1fr_1.65fr] lg:py-24">
      <h2 className="text-3xl leading-snug font-bold text-balance sm:text-4xl sm:leading-snug lg:sticky lg:top-10 lg:self-start">
        {t('roles.title')}
      </h2>
      {/* In the order news of an incident travels. */}
      <ol>
        {ROLES.map((role) => (
          <li
            key={role}
            className="relative border-s-2 border-input ps-8 pb-10 last:border-transparent last:pb-0"
          >
            <span className="absolute -start-[9px] top-2 size-4 rounded-full border-2 border-foreground bg-amber" />
            <h3 className="text-2xl font-bold">{t(`role.${role}`)}</h3>
            <p className="mt-2 max-w-xl text-lg leading-8 text-muted-foreground">
              {t(`roles.${role}`)}
            </p>
          </li>
        ))}
      </ol>
    </section>
  )
}

function Advantages() {
  const { t, lang } = useI18n()
  return (
    <section className="mx-auto grid max-w-content gap-4 px-4 pb-20 sm:px-6 lg:grid-cols-[1.65fr_1fr]">
      <div className="rounded-xl bg-[#1b1c1e] p-7 text-[#f2f2f0] sm:p-10 dark:bg-card">
        <h2 className="max-w-lg text-3xl leading-snug font-bold text-balance sm:text-4xl sm:leading-snug">
          {t('edge.offline.title')}
        </h2>
        <p className="mt-5 max-w-lg text-lg leading-8 text-[#c9cacc]">
          {t('edge.offline.body')}
        </p>
        <Link
          to="/demo"
          search={{ lang, net: 'off' }}
          className="mt-8 inline-flex min-h-11 items-center gap-2 rounded-md font-bold text-amber underline-offset-8 outline-none hover:underline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-amber"
        >
          {t('edge.offline.cta')}
          <ArrowRight className="size-5 rtl:rotate-180" aria-hidden="true" />
        </Link>
      </div>
      <div className="rounded-xl bg-amber p-7 text-on-amber sm:p-10">
        <h2 className="text-3xl leading-snug font-bold text-balance">
          {t('edge.helmet.title')}
        </h2>
        <p className="mt-5 text-lg leading-8">{t('edge.helmet.body')}</p>
      </div>
    </section>
  )
}

function Contact() {
  const { t } = useI18n()
  return (
    <footer className="border-t">
      <div className="mx-auto max-w-content px-4 py-14 sm:px-6">
        <h2 className="text-3xl font-bold">{t('contact.title')}</h2>
        <p className="mt-5 flex flex-wrap items-center gap-x-8 gap-y-2 text-lg">
          <a
            href="mailto:info@salamat.cv"
            className="focus-ring inline-flex min-h-11 items-center gap-2 rounded-md font-semibold underline decoration-amber decoration-3 underline-offset-8"
          >
            <Mail className="size-5" aria-hidden="true" />
            <bdi dir="ltr">info@salamat.cv</bdi>
          </a>
          <a
            href="https://salamat.cv"
            className="focus-ring inline-flex min-h-11 items-center rounded-md font-semibold underline decoration-amber decoration-3 underline-offset-8"
          >
            <bdi dir="ltr">salamat.cv</bdi>
          </a>
        </p>
        <div className="mt-12 flex items-start gap-4 text-sm leading-6 text-muted-foreground">
          <LogoMark className="size-9 shrink-0" />
          <p className="max-w-xl">{t('contact.note')}</p>
        </div>
      </div>
    </footer>
  )
}
