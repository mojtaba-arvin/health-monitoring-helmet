import { useState } from 'react'
import { createFileRoute } from '@tanstack/react-router'
import { SiteHeader } from '@/components/site-header'
import { ControlRoom, type ControlTab } from '@/demo/control-room'
import { SITES, isSiteId, type Hazard, type SiteId } from '@/demo/fixtures'
import { Guide } from '@/demo/guide'
import type { Phase } from '@/demo/model'
import { OfficerApp, RescueApp, WorkerHelmet } from '@/demo/phones'
import { SimProvider, useSim } from '@/demo/sim'
import { createI18n, parseLang, useI18n } from '@/lib/i18n'
import { cn } from '@/lib/utils'

type DemoSearch = { site?: SiteId; hazard?: Hazard; net?: 'off' }

export const Route = createFileRoute('/demo')({
  validateSearch: (search: Record<string, unknown>): DemoSearch => {
    const site = isSiteId(search.site) ? search.site : undefined
    const hazard = SITES[site ?? 'refinery'].hazards.find(
      (item) => item.hazard === search.hazard,
    )?.hazard
    return {
      ...(site && { site }),
      ...(hazard && { hazard }),
      ...(search.net === 'off' && { net: 'off' as const }),
    }
  },
  head: ({ match }) => {
    const { t } = createI18n(
      parseLang((match.search as { lang?: unknown }).lang),
    )
    return { meta: [{ title: `${t('demo.title')} | ${t('brand')}` }] }
  },
  component: DemoPage,
})

function DemoPage() {
  const { site, hazard, net } = Route.useSearch()
  return (
    <SimProvider siteId={site} hazard={hazard} online={net !== 'off'}>
      <Demo />
    </SimProvider>
  )
}

const ROLES = ['control', 'rescue', 'officer', 'worker'] as const
type Role = (typeof ROLES)[number]

/** Whose turn it is in each phase; the view follows the incident. */
const TURN: Record<Phase, Role> = {
  calm: 'control',
  alert: 'control',
  dispatched: 'rescue',
  enroute: 'rescue',
  onsite: 'rescue',
  closed: 'control',
}

function Demo() {
  const { t } = useI18n()
  const { phase } = useSim()
  const [role, setRole] = useState<Role>('control')
  const [tab, setTab] = useState<ControlTab>('live')
  const [lastPhase, setLastPhase] = useState(phase)

  if (lastPhase !== phase) {
    setLastPhase(phase)
    setRole(TURN[phase])
    if (phase === 'alert') setTab('live')
  }

  // Wide screens always show the control room, with one app beside it.
  const beside = role === 'control' ? 'rescue' : role
  const active = phase !== 'calm' && phase !== 'closed'

  const tabs = (
    <div
      role="group"
      aria-label={t('role.pick')}
      className="flex gap-1 rounded-lg bg-muted p-1"
    >
      {ROLES.map((item) => (
        <button
          key={item}
          type="button"
          onClick={() => setRole(item)}
          aria-pressed={item === role}
          className={cn(
            'focus-ring flex min-h-11 flex-1 items-center justify-center gap-1.5 rounded-md px-1.5 text-[0.8125rem] leading-tight font-medium',
            item === 'control' && 'lg:hidden',
            item === role && 'bg-card shadow-xs',
            item === beside && 'lg:bg-card lg:shadow-xs',
          )}
        >
          {active && item === TURN[phase] && (
            <span className="size-2 shrink-0 rounded-full border border-on-amber bg-amber" />
          )}
          {t(item === 'officer' ? 'role.officerShort' : `role.${item}`)}
        </button>
      ))}
    </div>
  )

  return (
    <div className="pb-48 lg:pb-12">
      <SiteHeader />
      <main className="mx-auto max-w-[100rem] px-3 sm:px-6">
        <h1 className="sr-only">{t('demo.title')}</h1>
        <div className="z-20 max-lg:fixed max-lg:inset-x-0 max-lg:bottom-0 lg:mb-5">
          <Guide
            onReport={() => {
              setRole('control')
              setTab('report')
            }}
          />
        </div>
        <div className="mb-4 lg:hidden">{tabs}</div>
        <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_23rem]">
          <div className={cn('min-w-0', role !== 'control' && 'max-lg:hidden')}>
            <ControlRoom tab={tab} onTab={setTab} />
          </div>
          <div className={cn('min-w-0', role === 'control' && 'max-lg:hidden')}>
            <div className="mb-4 max-lg:hidden">{tabs}</div>
            {beside === 'rescue' && <RescueApp />}
            {beside === 'officer' && <OfficerApp />}
            {beside === 'worker' && <WorkerHelmet />}
          </div>
        </div>
      </main>
    </div>
  )
}
